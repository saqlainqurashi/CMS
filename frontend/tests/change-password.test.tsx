import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextRequest } from "next/server";

vi.mock("@/lib/auth/server", () => ({
  getAccessToken: vi.fn(),
  TOKEN_COOKIE: "iam_access_token",
}));
import { getAccessToken } from "@/lib/auth/server";
import { POST } from "@/app/api/auth/password/route";
import { ChangePasswordDialog } from "@/components/auth/change-password-dialog";

const post = (body: unknown, origin = "http://localhost") =>
  new NextRequest("http://localhost/api/auth/password", {
    method: "POST",
    headers: { origin, "content-type": "application/json" },
    body: JSON.stringify(body),
  });

describe("password BFF", () => {
  beforeEach(() => {
    vi.stubEnv("IAM_ADAPTER", "live");
    vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test");
    vi.mocked(getAccessToken).mockResolvedValue("tok");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("forwards both passwords to IAM with the bearer token", async () => {
    const f = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", f);
    const r = await POST(
      post({ currentPassword: "old-pass-1", newPassword: "new-pass-12345" }),
    );
    expect(r.status).toBe(200);
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("http://gw.test/v1/iam/me/password");
    expect(init.headers.Authorization).toBe("Bearer tok");
    expect(JSON.parse(init.body)).toEqual({
      current_password: "old-pass-1",
      new_password: "new-pass-12345",
    });
  });

  it("rejects cross-origin and unauthenticated calls", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    expect((await POST(post({}, "http://evil.test"))).status).toBe(403);
    vi.mocked(getAccessToken).mockResolvedValue(null);
    expect(
      (await POST(post({ currentPassword: "a", newPassword: "b" }))).status,
    ).toBe(401);
    expect(f).not.toHaveBeenCalled();
  });

  it("relays IAM's wrong-password message and never echoes passwords", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(
            { error: { message: "The current password is incorrect" } },
            { status: 403 },
          ),
        ),
    );
    const r = await POST(
      post({ currentPassword: "oops-oops-1", newPassword: "new-pass-12345" }),
    );
    const text = await r.text();
    expect(r.status).toBe(403);
    expect(text).toContain("incorrect");
    expect(text).not.toContain("oops-oops-1");
  });
});

describe("ChangePasswordDialog", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("validates locally before calling the server", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    render(<ChangePasswordDialog open onOpenChange={() => {}} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Current password"), "12345678");
    await user.type(screen.getByLabelText(/New password/), "short");
    await user.type(screen.getByLabelText("Confirm new password"), "short");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at least 10");
    expect(f).not.toHaveBeenCalled();
  });

  it("submits and confirms success", async () => {
    const f = vi.fn().mockResolvedValue(Response.json({ ok: true }));
    vi.stubGlobal("fetch", f);
    render(<ChangePasswordDialog open onOpenChange={() => {}} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Current password"), "12345678");
    await user.type(screen.getByLabelText(/New password/), "a-much-longer-one");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "a-much-longer-one",
    );
    await user.click(screen.getByRole("button", { name: "Change password" }));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(
        "password was changed",
      ),
    );
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({
      currentPassword: "12345678",
      newPassword: "a-much-longer-one",
    });
  });

  it("shows the server's message on failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(
            { message: "The current password is incorrect" },
            { status: 403 },
          ),
        ),
    );
    render(<ChangePasswordDialog open onOpenChange={() => {}} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Current password"), "wrong-wrong-1");
    await user.type(screen.getByLabelText(/New password/), "a-much-longer-one");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "a-much-longer-one",
    );
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("incorrect");
  });
});
