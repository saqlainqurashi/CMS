import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({
  getAccessToken: vi.fn(),
  getSession: vi.fn(),
}));
import { getAccessToken, getSession } from "@/lib/auth/server";
import { GET, POST, DELETE } from "@/app/api/simulator/[...path]/route";
import {
  GET as IGET,
  POST as IPOST,
} from "@/app/api/integration/[...path]/route";
import { workspacesFor } from "@/lib/auth/home";

const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const req = (
  url: string,
  init?: ConstructorParameters<typeof NextRequest>[1],
) => new NextRequest(`http://localhost${url}`, init);
const session = (permissions: string[]) =>
  ({ permissions }) as never as Awaited<ReturnType<typeof getSession>>;

beforeEach(() => {
  vi.stubEnv("SIMULATOR_API_BASE_URL", "http://sim.test");
  vi.stubEnv("INTEGRATION_API_BASE_URL", "http://int.test");
  vi.mocked(getAccessToken).mockResolvedValue("user-token");
  vi.mocked(getSession).mockResolvedValue(
    session(["platform.simulator.manage"]),
  );
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("Simulator BFF", () => {
  it("only proxies allow-listed routes and rejects traversal", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    for (const p of [
      "other",
      "customers/a/b/c",
      "customers/..%2Fx",
      "accounts/x/payments/y",
    ]) {
      expect((await GET(req(`/api/simulator/${p}`), ctx(p))).status).toBe(404);
    }
    expect(
      (
        await POST(
          req("/api/simulator/state", {
            method: "POST",
            headers: { origin: "http://localhost" },
            body: "{}",
          }),
          ctx("state"),
        )
      ).status,
    ).toBe(404);
    expect(f).not.toHaveBeenCalled();
  });

  it("requires platform.simulator.manage, a session, and same-origin writes", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    vi.mocked(getSession).mockResolvedValue(session(["case.read_team"]));
    expect((await GET(req("/api/simulator/state"), ctx("state"))).status).toBe(
      403,
    );
    vi.mocked(getSession).mockResolvedValue(null as never);
    expect((await GET(req("/api/simulator/state"), ctx("state"))).status).toBe(
      401,
    );
    vi.mocked(getSession).mockResolvedValue(
      session(["platform.simulator.manage"]),
    );
    const cross = await POST(
      req("/api/simulator/customers", {
        method: "POST",
        headers: { origin: "http://evil.test" },
        body: "{}",
      }),
      ctx("customers"),
    );
    expect(cross.status).toBe(403);
    expect(f).not.toHaveBeenCalled();
  });

  it("forwards the bearer token, path, query and body", async () => {
    const f = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ ok: 1 })));
    vi.stubGlobal("fetch", f);
    await POST(
      req(
        "/api/simulator/accounts/11111111-1111-1111-1111-111111111111/payments",
        {
          method: "POST",
          headers: { origin: "http://localhost" },
          body: '{"kind":"PARTIAL"}',
        },
      ),
      ctx("accounts/11111111-1111-1111-1111-111111111111/payments"),
    );
    const [url, init] = f.mock.calls[0];
    expect(url).toBe(
      "http://sim.test/api/v1/simulator/accounts/11111111-1111-1111-1111-111111111111/payments",
    );
    expect(init.headers.Authorization).toBe("Bearer user-token");
    expect(init.body).toBe('{"kind":"PARTIAL"}');
    await GET(req("/api/simulator/customers?q=ali&limit=5"), ctx("customers"));
    expect(f.mock.calls[1][0]).toBe(
      "http://sim.test/api/v1/simulator/customers?q=ali&limit=5",
    );
  });

  it("deactivates customers / closes accounts (DELETE) only and surfaces upstream messages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ message: "still active" }), {
          status: 409,
        }),
      ),
    );
    const r = await DELETE(
      req("/api/simulator/customers/abc", {
        method: "DELETE",
        headers: { origin: "http://localhost" },
      }),
      ctx("customers/abc"),
    );
    expect(r.status).toBe(409);
    expect((await r.json()).message).toBe("still active");
    expect(
      (
        await DELETE(
          req("/api/simulator/business-date/advance", {
            method: "DELETE",
            headers: { origin: "http://localhost" },
          }),
          ctx("business-date/advance"),
        )
      ).status,
    ).toBe(404);
  });

  it("reports an unreachable service clearly", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    const r = await GET(req("/api/simulator/state"), ctx("state"));
    expect(r.status).toBe(503);
    expect((await r.json()).message).toMatch(/demo/);
  });
});

describe("Integration BFF", () => {
  it("allows the monitor reads and retry, nothing else", async () => {
    const f = vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch", f);
    expect(
      (await IGET(req("/api/integration/flow?status=FAILED"), ctx("flow")))
        .status,
    ).toBe(200);
    expect(
      (
        await IGET(
          req("/api/integration/accounts/abc/delinquency"),
          ctx("accounts/abc/delinquency"),
        )
      ).status,
    ).toBe(200);
    expect(f.mock.calls[0][0]).toBe(
      "http://int.test/api/v1/integration/flow?status=FAILED",
    );
    expect(
      (await IGET(req("/api/integration/secret"), ctx("secret"))).status,
    ).toBe(404);
    const retry = await IPOST(
      req("/api/integration/flow/e1/retry", {
        method: "POST",
        headers: { origin: "http://localhost" },
        body: "{}",
      }),
      ctx("flow/e1/retry"),
    );
    expect(retry.status).toBe(200);
    expect(
      (
        await IPOST(
          req("/api/integration/flow", {
            method: "POST",
            headers: { origin: "http://localhost" },
            body: "{}",
          }),
          ctx("flow"),
        )
      ).status,
    ).toBe(404);
  });
});

it("offers the simulator workspace only to holders of the permission", () => {
  expect(
    workspacesFor(["platform.simulator.manage"]).map((w) => w.key),
  ).toContain("cbs");
  expect(workspacesFor(["case.read_team"]).map((w) => w.key)).not.toContain(
    "cbs",
  );
});

it("allows listing (GET) and adding (POST) product types, but never changing or deleting them", async () => {
  const { SIMULATOR } = await import("@/lib/simulator/proxy");
  expect(SIMULATOR.allowed("GET", ["products"])).toBe(true);
  expect(SIMULATOR.allowed("POST", ["products"])).toBe(true);
  expect(SIMULATOR.allowed("PATCH", ["products", "PL-GOLD"])).toBe(false);
  expect(SIMULATOR.allowed("DELETE", ["products", "PL-GOLD"])).toBe(false);
});

it("allows the read-only CMS activity for an account (GET) on the integration target only", async () => {
  const { INTEGRATION, SIMULATOR } = await import("@/lib/simulator/proxy");
  const id = "11111111-1111-1111-1111-111111111111";
  expect(INTEGRATION.allowed("GET", ["accounts", id, "cms-activity"])).toBe(
    true,
  );
  expect(INTEGRATION.allowed("POST", ["accounts", id, "cms-activity"])).toBe(
    false,
  );
  expect(SIMULATOR.allowed("GET", ["accounts", id, "cms-activity"])).toBe(
    false,
  );
});

it("allows the read-only account trail (GET) and nothing else on that path", async () => {
  const { SIMULATOR } = await import("@/lib/simulator/proxy");
  const id = "11111111-1111-1111-1111-111111111111";
  expect(SIMULATOR.allowed("GET", ["accounts", id, "trail"])).toBe(true);
  expect(SIMULATOR.allowed("POST", ["accounts", id, "trail"])).toBe(false);
  expect(SIMULATOR.allowed("DELETE", ["accounts", id, "trail"])).toBe(false);
});

it("allows exactly the overdue-scenario preview (GET) and simulate-overdue (POST) paths", async () => {
  const { SIMULATOR } = await import("@/lib/simulator/proxy");
  const id = "11111111-1111-1111-1111-111111111111";
  expect(SIMULATOR.allowed("GET", ["accounts", id, "overdue-scenarios"])).toBe(
    true,
  );
  expect(SIMULATOR.allowed("POST", ["accounts", id, "simulate-overdue"])).toBe(
    true,
  );
  expect(SIMULATOR.allowed("POST", ["accounts", id, "overdue-scenarios"])).toBe(
    false,
  );
  expect(SIMULATOR.allowed("GET", ["accounts", id, "simulate-overdue"])).toBe(
    false,
  );
  expect(
    SIMULATOR.allowed("DELETE", ["accounts", id, "simulate-overdue"]),
  ).toBe(false);
});
