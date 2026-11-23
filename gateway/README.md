# API gateway (Kong OSS, DB-less)

Single client entry point in front of IAM, Collections, Delinquency and Policy & Strategy. Plan, decisions and progress: [`../api-gateway-plan.md`](../api-gateway-plan.md).

```
client ──► gateway :8080 ──► identity-access-service :8000   (internal)
                         ├─► collections-service      :8100
                         ├─► delinquency-service      :8002
                         └─► policy-strategy-service  :8004
```

## Run
```bash
docker compose up -d --build          # root compose.yml starts the three services and the gateway
curl localhost:8080/healthz
```
The gateway is published on `${GATEWAY_BIND:-127.0.0.1}:${GATEWAY_PORT:-8080}`. The backends stay reachable on loopback only (`SERVICES_BIND`), for development
tools; production should publish only the gateway.

## Public API
| Public path | Auth | Upstream |
|---|---|---|
| `POST /v1/iam/auth/login` | none, 10 requests/min/IP | IAM `/api/v1/auth/login` |
| `GET /v1/{iam,collections,delinquency,policy-strategy}/health/ready` | none | each service's readiness |
| `GET /healthz` | none | the gateway itself |
| `/v1/iam/{me,users,roles,permissions,teams,scopes,access-requests,audit-logs}/**` | JWT | IAM `/api/v1/**` |
| `/v1/collections/{cases,ptps,tasks,dashboard}/**` | JWT | Collections `/api/v1/**` |
| `GET /v1/delinquency/{accounts,eligible-accounts,cures,buckets,dashboard}/**` | JWT | Delinquency `/api/v1/delinquency/**` |
| `/v1/policy-strategy/{policies,strategies,simulations,reference}/**` | JWT, 300/min per token | Policy & Strategy `/api/v1/**` |
| `POST /v1/policy-strategy/{strategies/evaluate,simulations}` | JWT, **60/min per token**, 256 KB body | Policy & Strategy (CPU-heavy, one ledger row per call) |

Anything else (`/docs`, `/openapi.json`, IAM `authorization/check`, Collections `health/ingestion`, every Delinquency `internal/**`, Policy & Strategy `/api/internal/**`, `/docs`, `health/live`) is **not routed**: the
gateway answers 404 and the request never reaches a service. Methods are allow-listed per route too.

## What the gateway does and does not do
* **Authenticates early:** HS256 signature, `exp` and issuer (`iss=bank-cms-iam`) are checked before a request is forwarded. A forged, expired or missing token never reaches a service.
* **Does not authorize.** The `Authorization` header is passed through unchanged; every service still verifies the token (including `aud`) and asks IAM what the user may do.
  No "trusted identity" headers are injected.
* Per-route rate limits (300/min per token on protected routes), 1 MB body limit, 3 s connect / 30 s read timeouts, no retries of POSTs, `X-Request-ID` generated/forwarded/echoed,
  CORS for the listed web origins only, Prometheus metrics on the internal status listener (`:8100/metrics`, not published). Admin API is disabled.

## Configuration
* Routes and plugins: `kong.template.yml`. `entrypoint.sh` renders it to `/tmp/kong.yml` at container start, substituting the shared JWT secret from `JWT_SECRET_KEY`
  (Kong cannot dereference vault references inside JWT credentials). The secret is never in the repo or the image; it must be 32+ characters without quotes/backslashes.
* Allowed web origins: edit the `cors` plugin in `kong.template.yml`.
* Validate a change: `docker run --rm -e KONG_DATABASE=off -v $PWD/gateway/kong.template.yml:/kong/kong.yml:ro kong:3.9 kong config parse /kong/kong.yml`, then `docker compose up -d gateway`.
* Kong 3.9 regexes use Rust syntax: **no look-ahead**, so the allow-list is explicit prefixes, not "everything except".

## Tests
```bash
services/collections-service/.venv/bin/pytest gateway/tests -q      # needs the running stack + seeded demo users
```
37 black-box checks: health and request-ID propagation, 401 for missing/forged/expired/wrong-issuer/`alg:none` tokens, path mapping to all three services, downstream
authorization still enforced (403s), the blocked-path list, method allow-list, traversal attempts, 413, CORS, loopback-only backends and login throttling (runs last; it can
leave sign-in throttled for about a minute).

## Limits (see the plan's hardening backlog)
Dev uses plain HTTP; the gateway holds the shared signing secret until IAM moves to asymmetric tokens; rate limits are per token (no per-user claim yet).


### 502 after rebuilding a backend container

Docker may change a service's IP when its container is recreated. Kong's DNS cache can retain the previous IP,
causing `connect() failed (111: Connection refused)` while that service's own health checks pass.
The Compose gateway uses a one-second DNS TTL, zero stale TTL, and a one-second negative-cache TTL;
it also waits for healthy backends on startup. These are adjustable via `GATEWAY_DNS_VALID_TTL`,
`GATEWAY_DNS_STALE_TTL`, and `GATEWAY_DNS_NOT_FOUND_TTL`.

Apply gateway configuration changes from the repository root:

```sh
docker compose up -d --no-deps --force-recreate gateway
curl --fail http://localhost:8080/v1/collections/health/ready
```

The readiness request above passes through Kong to Collections and should return HTTP 200.
A backend's direct health check alone does not verify gateway routing. Request retries remain disabled for POSTs.
