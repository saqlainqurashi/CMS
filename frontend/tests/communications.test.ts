import { beforeEach, afterEach, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
vi.mock("@/lib/auth/server", () => ({ getAccessToken: vi.fn() }));
import { getAccessToken } from "@/lib/auth/server";
import { GET, POST, PATCH } from "@/app/api/communications/[...path]/route";
const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const req = (
  path: string,
  init?: ConstructorParameters<typeof NextRequest>[1],
) => new NextRequest(`http://localhost/api/communications/${path}`, init);
beforeEach(() => {
  vi.stubEnv("COMMUNICATION_API_BASE_URL", "http://communication.test");
  vi.mocked(getAccessToken).mockResolvedValue("private-iam-token");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
it("blocks internal dispatch, webhooks and path traversal from the browser", async () => {
  vi.stubGlobal("fetch", vi.fn());
  for (const path of [
    "internal/messages/dispatch",
    "webhooks/sandbox-sms",
    "templates/../internal",
    "preferences/%2f",
    "communications/a/b/c",
  ]) {
    expect((await POST(req(path, { method: "POST" }), ctx(path))).status).toBe(
      404,
    );
  }
  expect(fetch).not.toHaveBeenCalled();
});
it("fails closed without a server configuration or IAM cookie", async () => {
  vi.stubEnv("COMMUNICATION_API_BASE_URL", "");
  expect((await GET(req("communications"), ctx("communications"))).status).toBe(
    503,
  );
  vi.stubEnv("COMMUNICATION_API_BASE_URL", "http://communication.test");
  vi.mocked(getAccessToken).mockResolvedValue(null);
  expect((await GET(req("communications"), ctx("communications"))).status).toBe(
    401,
  );
});
it("rejects cross-origin compose and preference writes", async () => {
  vi.stubGlobal("fetch", vi.fn());
  for (const handler of [POST, PATCH]) {
    expect(
      (
        await handler(
          req("communications", {
            method: "POST",
            headers: { origin: "https://evil.test" },
          }),
          ctx("communications"),
        )
      ).status,
    ).toBe(403);
  }
  expect(fetch).not.toHaveBeenCalled();
});
it("forwards the private token and real message payload through the same-origin BFF", async () => {
  const mock = vi
    .fn()
    .mockResolvedValue(
      Response.json({ id: "message-1", simulated: true }, { status: 201 }),
    );
  vi.stubGlobal("fetch", mock);
  const body = JSON.stringify({ case_id: "case-1", channel: "SMS" });
  const response = await POST(
    req("communications", {
      method: "POST",
      body,
      headers: { origin: "http://localhost" },
    }),
    ctx("communications"),
  );
  expect(response.status).toBe(201);
  expect(mock.mock.calls[0][0]).toBe(
    "http://communication.test/api/v1/communications",
  );
  expect(mock.mock.calls[0][1].headers.Authorization).toBe(
    "Bearer private-iam-token",
  );
  expect(mock.mock.calls[0][1].body).toBe(body);
  expect(JSON.stringify(await response.json())).not.toContain(
    "private-iam-token",
  );
});
it("keeps authorization error envelopes actionable", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json(
        {
          error: {
            code: "forbidden",
            message: "Insufficient permissions",
            request_id: "request-1",
          },
        },
        { status: 403 },
      ),
    ),
  );
  const response = await GET(req("communications"), ctx("communications"));
  expect(response.status).toBe(403);
  expect((await response.json()).code).toBe("forbidden");
});
