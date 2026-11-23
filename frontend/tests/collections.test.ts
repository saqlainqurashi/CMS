import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({ getAccessToken: vi.fn() }));
import { getAccessToken } from "@/lib/auth/server";
import { GET, POST, PATCH } from "@/app/api/collections/[...path]/route";
import { cRequest } from "@/lib/collections/client";
import { ApiError } from "@/lib/api/error";

const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const req = (
  url: string,
  init?: ConstructorParameters<typeof NextRequest>[1],
) => new NextRequest(`http://localhost${url}`, init);
const upstreamOk = (body: unknown, status = 200) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));

beforeEach(() => {
  vi.stubEnv("COLLECTIONS_API_BASE_URL", "http://collections.test");
  vi.mocked(getAccessToken).mockResolvedValue("user-token");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("Collections BFF", () => {
  it("only proxies allow-listed Collections resources", async () => {
    vi.stubGlobal("fetch", upstreamOk({}));
    for (const path of [
      "users",
      "roles/1",
      "cases/../../etc/passwd",
      "cases/a/b/c/d",
      "cases/%2e%2e",
    ]) {
      const r = await GET(req(`/api/collections/${path}`), ctx(path));
      expect(r.status, path).toBe(404);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("reports a clear configuration error instead of mocking data", async () => {
    vi.stubEnv("COLLECTIONS_API_BASE_URL", "");
    const r = await GET(req("/api/collections/cases"), ctx("cases"));
    expect(r.status).toBe(503);
    expect((await r.json()).code).toBe("not_configured");
  });

  it("requires the HttpOnly session cookie", async () => {
    vi.mocked(getAccessToken).mockResolvedValue(null);
    vi.stubGlobal("fetch", upstreamOk({}));
    const r = await GET(req("/api/collections/cases"), ctx("cases"));
    expect(r.status).toBe(401);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("rejects cross-origin writes but allows same-origin ones", async () => {
    const fetchMock = upstreamOk({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const body = JSON.stringify({ reason: "x" });
    const evil = await POST(
      req("/api/collections/cases/abc/reopen", {
        method: "POST",
        body,
        headers: { origin: "http://evil.test" },
      }),
      ctx("cases/abc/reopen"),
    );
    expect(evil.status).toBe(403);
    const none = await PATCH(
      req("/api/collections/cases/abc", { method: "PATCH", body }),
      ctx("cases/abc"),
    );
    expect(none.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
    const good = await POST(
      req("/api/collections/cases/abc/reopen", {
        method: "POST",
        body,
        headers: { origin: "http://localhost" },
      }),
      ctx("cases/abc/reopen"),
    );
    expect(good.status).toBe(200);
  });

  it("forwards the user's token (never exposing it), the query string and the body", async () => {
    const fetchMock = upstreamOk({ items: [], total: 0, limit: 8, offset: 0 });
    vi.stubGlobal("fetch", fetchMock);
    const r = await GET(
      req("/api/collections/cases?view=my&limit=8"),
      ctx("cases"),
    );
    expect(r.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://collections.test/api/v1/cases?view=my&limit=8");
    expect(init.headers.Authorization).toBe("Bearer user-token");
    expect(init.redirect).toBe("error");
    expect(JSON.stringify(await r.json())).not.toContain("user-token");
  });

  it("normalises upstream errors and never leaks internals", async () => {
    vi.stubGlobal(
      "fetch",
      upstreamOk(
        {
          error: {
            code: "closure_not_permitted",
            message: "Still overdue",
            request_id: "abc123",
          },
        },
        409,
      ),
    );
    const r = await POST(
      req("/api/collections/cases/x/close", {
        method: "POST",
        body: "{}",
        headers: { origin: "http://localhost" },
      }),
      ctx("cases/x/close"),
    );
    expect(r.status).toBe(409);
    expect(await r.json()).toEqual({
      message: "Still overdue",
      code: "closure_not_permitted",
      requestId: "abc123",
    });
  });

  it("maps an unreachable service to a retryable 503", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockRejectedValue(new Error("ECONNREFUSED http://secret-host:8100")),
    );
    const r = await GET(req("/api/collections/cases"), ctx("cases"));
    expect(r.status).toBe(503);
    expect(JSON.stringify(await r.json())).not.toContain("secret-host");
  });

  it("fails closed (503) when the Collections service says IAM is down", async () => {
    vi.stubGlobal(
      "fetch",
      upstreamOk(
        {
          error: {
            code: "authorization_unavailable",
            message: "Authorization service is unavailable",
          },
        },
        503,
      ),
    );
    const r = await GET(req("/api/collections/cases"), ctx("cases"));
    expect(r.status).toBe(503);
    expect((await r.json()).code).toBe("authorization_unavailable");
  });
});

describe("Collections client", () => {
  it("builds the query string and returns the payload", async () => {
    const fetchMock = upstreamOk({ items: [], total: 0 });
    vi.stubGlobal("fetch", fetchMock);
    await cRequest("cases", {
      params: { view: "my", q: "", bucket: undefined, limit: 8 },
    });
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/collections/cases?view=my&limit=8",
    );
  });

  it("surfaces backend messages as ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      upstreamOk({ message: "Insufficient permissions" }, 403),
    );
    await expect(cRequest("cases/x")).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      message: "Insufficient permissions",
    });
  });

  it("reports network failures clearly", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("fetch failed")),
    );
    const error = (await cRequest("cases").catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(0);
  });
});
