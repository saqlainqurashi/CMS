import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({ getAccessToken: vi.fn() }));
import { getAccessToken } from "@/lib/auth/server";
import { backendUrl } from "@/lib/gateway";
import {
  DELETE,
  GET,
  PATCH,
  POST,
} from "@/app/api/policy-strategy/[...path]/route";
import { pRequest, PolicyApiError } from "@/lib/policy-strategy/client";
import { policyStrategyConfig } from "@/features/policy-strategy/config";
import { isMaker, describeCondition } from "@/features/policy-strategy/common";
import {
  fromRows,
  parseValue,
  toRows,
  cleanOutcome,
} from "@/features/policy-strategy/rule-model";
import type { Session } from "@/lib/api/types";

const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const req = (
  url: string,
  init?: ConstructorParameters<typeof NextRequest>[1],
) => new NextRequest(`http://localhost${url}`, init);
const ok = (body: unknown, status = 200) =>
  vi
    .fn()
    .mockResolvedValue(
      new Response(status === 204 ? null : JSON.stringify(body), { status }),
    );

beforeEach(() => {
  vi.stubEnv("GATEWAY_BASE_URL", "");
  vi.stubEnv("POLICY_STRATEGY_API_BASE_URL", "http://policy.test");
  vi.mocked(getAccessToken).mockResolvedValue("user-token");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("Policy & Strategy BFF", () => {
  it("only proxies policies, strategies and simulations -- never the internal API", async () => {
    vi.stubGlobal("fetch", ok({}));
    for (const path of [
      "internal/v1/evaluate",
      "api/internal/v1/evaluate",
      "health/live",
      "docs",
      "users",
      "policies/../../iam",
      "policies/%2e%2e",
      "policies/a/b/c/d/e",
    ]) {
      const r = await GET(req(`/api/policy-strategy/${path}`), ctx(path));
      expect(r.status, path).toBe(404);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("proxies the read-only product reference, and only through GET", async () => {
    const fetchMock = ok({ available: true, categories: [] });
    vi.stubGlobal("fetch", fetchMock);
    const r = await GET(
      req("/api/policy-strategy/reference/product-categories"),
      ctx("reference/product-categories"),
    );
    expect(r.status).toBe(200);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://policy.test/api/v1/reference/product-categories",
    );
  });

  it("maps to the gateway scheme when GATEWAY_BASE_URL is set and to the service otherwise", () => {
    expect(backendUrl("policy-strategy", "policies?limit=5")).toBe(
      "http://policy.test/api/v1/policies?limit=5",
    );
    vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test:8080/");
    expect(backendUrl("policy-strategy", "policies")).toBe(
      "http://gw.test:8080/v1/policy-strategy/policies",
    );
  });

  it("reports a clear configuration error and requires the session cookie", async () => {
    vi.stubEnv("POLICY_STRATEGY_API_BASE_URL", "");
    expect(
      (await GET(req("/api/policy-strategy/policies"), ctx("policies"))).status,
    ).toBe(503);
    vi.stubEnv("POLICY_STRATEGY_API_BASE_URL", "http://policy.test");
    vi.mocked(getAccessToken).mockResolvedValue(null);
    vi.stubGlobal("fetch", ok({}));
    expect(
      (await GET(req("/api/policy-strategy/policies"), ctx("policies"))).status,
    ).toBe(401);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("rejects cross-origin writes of every kind", async () => {
    vi.stubGlobal("fetch", ok({ ok: true }));
    const body = JSON.stringify({ comment: "x" });
    for (const [fn, method, path] of [
      [POST, "POST", "policies/abc/approve"],
      [PATCH, "PATCH", "policies/abc/draft"],
      [DELETE, "DELETE", "policies/abc/draft"],
    ] as const) {
      const evil = await fn(
        req(`/api/policy-strategy/${path}`, {
          method,
          body: method === "DELETE" ? undefined : body,
          headers: { origin: "http://evil.test" },
        }),
        ctx(path),
      );
      expect(evil.status, path).toBe(403);
      const none = await fn(
        req(`/api/policy-strategy/${path}`, {
          method,
          body: method === "DELETE" ? undefined : body,
        }),
        ctx(path),
      );
      expect(none.status, path).toBe(403);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("forwards the user's token only as a bearer header, plus query and body, and passes 204 through", async () => {
    const fetchMock = ok({ items: [], total: 0, limit: 5, offset: 0 });
    vi.stubGlobal("fetch", fetchMock);
    const r = await GET(
      req("/api/policy-strategy/policies?status=SUBMITTED&limit=5"),
      ctx("policies"),
    );
    expect(r.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(
      "http://policy.test/api/v1/policies?status=SUBMITTED&limit=5",
    );
    expect(init.headers.Authorization).toBe("Bearer user-token");
    expect(await r.text()).not.toContain("user-token");
    vi.stubGlobal("fetch", ok(null, 204));
    const del = await DELETE(
      req("/api/policy-strategy/policies/abc/draft", {
        method: "DELETE",
        headers: { origin: "http://localhost" },
      }),
      ctx("policies/abc/draft"),
    );
    expect(del.status).toBe(204);
  });

  it("keeps the service's error code and details (e.g. maker-checker, validation problems) but never raw bodies", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "maker_checker_violation",
              message: "Maker-checker: you cannot approve",
              request_id: "r1",
              details: { problems: ["a"] },
              secret: "x",
            },
          }),
          { status: 403 },
        ),
      ),
    );
    const r = await POST(
      req("/api/policy-strategy/policies/abc/approve", {
        method: "POST",
        body: "{}",
        headers: { origin: "http://localhost" },
      }),
      ctx("policies/abc/approve"),
    );
    expect(r.status).toBe(403);
    expect(await r.json()).toEqual({
      message: "Maker-checker: you cannot approve",
      code: "maker_checker_violation",
      requestId: "r1",
      details: { problems: ["a"] },
    });
  });

  it("answers 503 when the service is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(
      (await GET(req("/api/policy-strategy/policies"), ctx("policies"))).status,
    ).toBe(503);
  });
});

describe("browser client", () => {
  it("surfaces service validation details as PolicyApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            message: "invalid",
            code: "rule_validation_failed",
            details: { problems: ["x"] },
          }),
          { status: 422 },
        ),
      ),
    );
    await expect(
      pRequest("policies", { method: "POST", body: {} }),
    ).rejects.toMatchObject({
      status: 422,
      code: "rule_validation_failed",
      details: { problems: ["x"] },
    });
    await expect(pRequest("policies")).rejects.toBeInstanceOf(PolicyApiError);
  });
});

const session = (permissions: string[]): Session =>
  ({
    id: "u1",
    name: "Pat",
    email: "",
    role: "POLICY_ADMINISTRATOR",
    permissions,
    regions: [],
    mock: false,
  }) as Session;

describe("permission-aware workspace", () => {
  it("shows only the screens the session may use", () => {
    const labels = (p: string[]) =>
      policyStrategyConfig(session(p)).nav[0].items.map((i) => i.label);
    expect(
      labels([
        "policy.read",
        "policy.create",
        "policy.simulate",
        "policy.submit",
        "policy.view_audit",
      ]),
    ).toEqual([
      "Dashboard",
      "Policies",
      "Strategies",
      "Strategy simulator",
      "Audit & history",
    ]);
    expect(
      labels([
        "policy.read",
        "policy.approve",
        "policy.reject",
        "policy.activate",
        "policy.view_audit",
      ]),
    ).toEqual(["Dashboard", "Policies", "Approvals", "Audit & history"]);
    expect(labels(["case.read_assigned"])).toEqual([]);
  });

  it("treats creator, last editor and submitter as the maker", () => {
    const v = { created_by: "a", last_modified_by: "b", submitted_by: "c" };
    for (const id of ["a", "b", "c"]) expect(isMaker(v, id)).toBe(true);
    expect(isMaker(v, "d")).toBe(false);
  });
});

describe("rule model", () => {
  it("round-trips builder rows to the service's JSON and never produces floats for money", () => {
    const rows = [
      { field: "dpd", op: "between", value: "31, 60" },
      { field: "overdue_amount", op: "gte", value: "500.50" },
      { field: "hardship_indicator", op: "eq", value: "true" },
    ];
    const cond = fromRows(rows);
    expect(cond).toEqual({
      all: [
        { field: "dpd", op: "between", value: [31, 60] },
        { field: "overdue_amount", op: "gte", value: "500.50" },
        { field: "hardship_indicator", op: "eq", value: true },
      ],
    });
    expect(toRows(cond)).toEqual([
      { field: "dpd", op: "between", value: "31, 60" },
      { field: "overdue_amount", op: "gte", value: "500.50" },
      { field: "hardship_indicator", op: "eq", value: "true" },
    ]);
    expect(parseValue("dpd", "in", "1,2,3")).toEqual([1, 2, 3]);
  });

  it("falls back to JSON editing for conditions the builder cannot express", () => {
    expect(toRows({ any: [{ field: "dpd", op: "gte", value: 1 }] })).toBeNull();
    expect(toRows({ all: [{ any: [] }] })).toBeNull();
  });

  it("describes conditions and drops empty outcome fields", () => {
    expect(
      describeCondition({
        all: [
          { field: "dpd", op: "gte", value: 30 },
          {
            any: [
              { field: "a", op: "eq", value: 1 },
              { field: "b", op: "in", value: [1, 2] },
            ],
          },
        ],
      }),
    ).toBe("dpd gte 30 AND (a eq 1 OR b in [1, 2])");
    expect(
      cleanOutcome({
        strategy_code: "",
        recommended_priority: "HIGH",
        reason_codes: [],
        eligible: false,
      }),
    ).toEqual({ recommended_priority: "HIGH", eligible: false });
  });
});
