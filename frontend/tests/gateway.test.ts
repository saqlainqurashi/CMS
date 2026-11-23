import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({
  getAccessToken: vi.fn(),
  TOKEN_COOKIE: "iam_access_token",
}));
import { getAccessToken } from "@/lib/auth/server";
import { backendConfigured, backendUrl, gatewayBase } from "@/lib/gateway";
import { GET as collectionsGet } from "@/app/api/collections/[...path]/route";
import { GET as delinquencyGet } from "@/app/api/v1/delinquency/[...path]/route";
import { POST as login } from "@/app/api/auth/login/route";

const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const ok = (body: unknown = {}) =>
  vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }));

beforeEach(() => {
  vi.mocked(getAccessToken).mockResolvedValue("user-token");
  for (const k of [
    "GATEWAY_BASE_URL",
    "IAM_API_BASE_URL",
    "COLLECTIONS_API_BASE_URL",
    "DELINQUENCY_API_BASE_URL",
  ])
    vi.stubEnv(k, "");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("backendUrl", () => {
  it("routes every backend through the gateway under /v1/<backend>/ when GATEWAY_BASE_URL is set", () => {
    vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test:8080/");
    expect(gatewayBase()).toBe("http://gw.test:8080");
    expect(backendUrl("iam", "auth/login")).toBe(
      "http://gw.test:8080/v1/iam/auth/login",
    );
    expect(backendUrl("collections", "cases?view=my")).toBe(
      "http://gw.test:8080/v1/collections/cases?view=my",
    );
    expect(backendUrl("delinquency", "accounts/abc/history")).toBe(
      "http://gw.test:8080/v1/delinquency/accounts/abc/history",
    );
  });

  it("falls back to the legacy per-service URLs, keeping each service's own path scheme", () => {
    vi.stubEnv("IAM_API_BASE_URL", "http://iam.test");
    vi.stubEnv("COLLECTIONS_API_BASE_URL", "http://collections.test/");
    vi.stubEnv("DELINQUENCY_API_BASE_URL", "http://delinquency.test");
    expect(backendUrl("iam", "me")).toBe("http://iam.test/api/v1/me");
    expect(backendUrl("collections", "cases")).toBe(
      "http://collections.test/api/v1/cases",
    );
    expect(backendUrl("delinquency", "accounts")).toBe(
      "http://delinquency.test/api/v1/delinquency/accounts",
    );
  });

  it("prefers the gateway when both are configured, and reports unconfigured backends", () => {
    expect(backendUrl("iam", "me")).toBeNull();
    expect(backendConfigured("iam")).toBe(false);
    vi.stubEnv("IAM_API_BASE_URL", "http://iam.test");
    vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test");
    expect(backendUrl("iam", "me")).toBe("http://gw.test/v1/iam/me");
    expect(backendConfigured("collections")).toBe(true); // the gateway serves all three
  });
});

describe("BFF proxies through the gateway", () => {
  beforeEach(() => vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test"));

  it("Collections BFF forwards to /v1/collections with the user's token", async () => {
    const fetchMock = ok({ items: [] });
    vi.stubGlobal("fetch", fetchMock);
    const r = await collectionsGet(
      new NextRequest("http://localhost/api/collections/cases?view=my&limit=8"),
      ctx("cases"),
    );
    expect(r.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://gw.test/v1/collections/cases?view=my&limit=8");
    expect(init.headers.Authorization).toBe("Bearer user-token");
  });

  it("Delinquency BFF forwards to /v1/delinquency and still refuses internal endpoints before any network call", async () => {
    const fetchMock = ok({ items: [] });
    vi.stubGlobal("fetch", fetchMock);
    const good = await delinquencyGet(
      new NextRequest("http://localhost/api/v1/delinquency/accounts?limit=1"),
      ctx("accounts"),
    );
    expect(good.status).toBe(200);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://gw.test/v1/delinquency/accounts?limit=1",
    );
    fetchMock.mockClear();
    const blocked = await delinquencyGet(
      new NextRequest("http://localhost/api/v1/delinquency/internal/outbox"),
      ctx("internal/outbox"),
    );
    expect(blocked.status).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sign-in posts credentials to the gateway's login route", async () => {
    vi.stubEnv("IAM_ADAPTER", "live");
    const fetchMock = ok({ access_token: "tok", expires_in: 3600 });
    vi.stubGlobal("fetch", fetchMock);
    const request = new NextRequest("http://localhost/api/auth/login", {
      method: "POST",
      headers: {
        origin: "http://localhost",
        "content-type": "application/json",
      },
      body: JSON.stringify({ username: "agent001", password: "x" }),
    });
    const r = await login(request);
    expect(r.status).toBe(200);
    expect(fetchMock.mock.calls[0][0]).toBe("http://gw.test/v1/iam/auth/login");
    expect(r.headers.get("set-cookie")).toContain("HttpOnly");
  });

  it("forwards the real client IP to the gateway (and only a plausible IP literal)", async () => {
    vi.stubEnv("IAM_ADAPTER", "live");
    const fetchMock = ok({ access_token: "tok", expires_in: 3600 });
    vi.stubGlobal("fetch", fetchMock);
    const mk = (xff: string | null) =>
      new NextRequest("http://localhost/api/auth/login", {
        method: "POST",
        headers: {
          origin: "http://localhost",
          "content-type": "application/json",
          ...(xff ? { "x-forwarded-for": xff } : {}),
        },
        body: JSON.stringify({ username: "agent001", password: "x" }),
      });
    await login(mk("203.0.113.7, 10.0.0.2"));
    expect(fetchMock.mock.calls[0][1].headers["X-Forwarded-For"]).toBe(
      "203.0.113.7",
    );
    await login(mk("not an ip; drop table"));
    expect(
      fetchMock.mock.calls[1][1].headers["X-Forwarded-For"],
    ).toBeUndefined();
    await login(mk(null));
    expect(
      fetchMock.mock.calls[2][1].headers["X-Forwarded-For"],
    ).toBeUndefined();
  });

  it("explains how to configure a missing backend", async () => {
    vi.stubEnv("GATEWAY_BASE_URL", "");
    const r = await collectionsGet(
      new NextRequest("http://localhost/api/collections/cases"),
      ctx("cases"),
    );
    expect(r.status).toBe(503);
    expect((await r.json()).message).toMatch(/GATEWAY_BASE_URL/);
  });
});
