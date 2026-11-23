import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({
  getAccessToken: vi.fn(),
  getSession: vi.fn(),
}));
import { getAccessToken, getSession } from "@/lib/auth/server";
import { GET, POST } from "@/app/api/seed/[...path]/route";
import { landingFor } from "@/lib/auth/home";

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
  vi.stubEnv("SEED_ADMIN_API_BASE_URL", "http://seed.test");
  vi.mocked(getAccessToken).mockResolvedValue("user-token");
  vi.mocked(getSession).mockResolvedValue(session(["platform.seed.manage"]));
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("Seed-admin BFF", () => {
  it("only proxies allow-listed routes", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    expect((await GET(req("/api/seed/other"), ctx("other"))).status).toBe(404);
    expect((await GET(req("/api/seed/jobs/a/b"), ctx("jobs/a/b"))).status).toBe(
      404,
    );
    expect(
      (await GET(req("/api/seed/jobs/..%2Fx"), ctx("jobs/../x"))).status,
    ).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("requires the platform.seed.manage permission", async () => {
    vi.mocked(getSession).mockResolvedValue(
      session(["platform.overview.read"]),
    );
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    expect((await GET(req("/api/seed/runs"), ctx("runs"))).status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects cross-origin job creation", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const res = await POST(
      req("/api/seed/jobs", {
        method: "POST",
        headers: { origin: "http://evil.test" },
        body: "{}",
      }),
      ctx("jobs"),
    );
    expect(res.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("forwards the bearer token and returns upstream data", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ items: [] })));
    vi.stubGlobal("fetch", fetchMock);
    const res = await GET(req("/api/seed/runs"), ctx("runs"));
    expect(res.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://seed.test/api/v1/seed/runs");
    expect(init.headers.Authorization).toBe("Bearer user-token");
  });

  it("reports an unreachable seed service clearly", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    const res = await GET(req("/api/seed/runs"), ctx("runs"));
    expect(res.status).toBe(503);
  });
});

it("lands platform overview users on /superadmin", () => {
  expect(landingFor(["platform.overview.read", "case.read_portfolio"])).toBe(
    "/superadmin",
  );
});
