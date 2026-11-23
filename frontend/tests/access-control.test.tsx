import { it, expect, vi, beforeEach, afterEach, describe } from "vitest";
import { NextRequest } from "next/server";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth/server", () => ({
  getAccessToken: vi.fn(),
  getSession: vi.fn(),
}));
import { getAccessToken, getSession } from "@/lib/auth/server";
import { DELETE, GET, POST } from "@/app/api/superadmin/iam/[...path]/route";
import { AccessControlPage } from "@/features/superadmin/access-control";

const U1 = "11111111-1111-4111-8111-111111111111";
const U2 = "22222222-2222-4222-8222-222222222222";
const ctx = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});
const req = (
  url: string,
  init?: ConstructorParameters<typeof NextRequest>[1],
) => new NextRequest(`http://localhost${url}`, init);
const session = (permissions: string[]) =>
  ({ permissions }) as never as Awaited<ReturnType<typeof getSession>>;

describe("Access-control BFF", () => {
  beforeEach(() => {
    vi.stubEnv("GATEWAY_BASE_URL", "http://gw.test");
    vi.mocked(getAccessToken).mockResolvedValue("tok");
    vi.mocked(getSession).mockResolvedValue(
      session(["platform.overview.read"]),
    );
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("only forwards allow-listed paths", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    for (const p of ["teams", "audit-logs", "roles/x", `users/${U1}`, "me"])
      expect((await GET(req(`/api/superadmin/iam/${p}`), ctx(p))).status).toBe(
        404,
      );
    expect(f).not.toHaveBeenCalled();
  });

  it("requires the platform owner permission", async () => {
    vi.mocked(getSession).mockResolvedValue(session(["iam.role.read"]));
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    expect(
      (await GET(req("/api/superadmin/iam/roles"), ctx("roles"))).status,
    ).toBe(403);
    expect(f).not.toHaveBeenCalled();
  });

  it("rejects cross-origin writes", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    const res = await POST(
      req("/api/superadmin/iam/roles", {
        method: "POST",
        headers: { origin: "http://evil.test" },
        body: "{}",
      }),
      ctx("roles"),
    );
    expect(res.status).toBe(403);
    expect(f).not.toHaveBeenCalled();
  });

  it("forwards with the caller's token and passes 204 through", async () => {
    const f = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", f);
    const res = await DELETE(
      req(`/api/superadmin/iam/roles/${U1}/permissions/${U2}`, {
        method: "DELETE",
        headers: { origin: "http://localhost" },
      }),
      ctx(`roles/${U1}/permissions/${U2}`),
    );
    expect(res.status).toBe(204);
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`http://gw.test/v1/iam/roles/${U1}/permissions/${U2}`);
    expect(init.method).toBe("DELETE");
    expect((init.headers as Record<string, string>).Authorization).toBe(
      "Bearer tok",
    );
  });

  it("surfaces IAM's error message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          { error: { message: "You cannot change your own role" } },
          { status: 403 },
        ),
      ),
    );
    const res = await GET(req("/api/superadmin/iam/roles"), ctx("roles"));
    expect(res.status).toBe(403);
    expect(await res.json()).toEqual({
      message: "You cannot change your own role",
    });
  });
});

describe("Access-control page", () => {
  const ROLE = {
    id: U1,
    code: "COLLECTION_AGENT",
    name: "Collection Agent",
    description: "Works cases",
    status: "ACTIVE",
    is_system: true,
    is_privileged: false,
  };
  const PERMS = [
    {
      id: U2,
      code: "report.view_team",
      description: "View team reports",
      category: "report",
      is_sensitive: false,
    },
    {
      id: "33333333-3333-4333-8333-333333333333",
      code: "policy.approve",
      description: "Approve policies",
      category: "policy",
      is_sensitive: true,
    },
  ];
  function api(granted: unknown[] = []) {
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      const m = init?.method ?? "GET";
      if (m !== "GET")
        return m === "DELETE"
          ? new Response(null, { status: 204 })
          : Response.json(PERMS[0], { status: 201 });
      if (url.includes("/permissions?"))
        return Response.json({ items: PERMS, total: 2 });
      if (url.includes("/permissions")) return Response.json(granted);
      if (url.includes("/roles?"))
        return Response.json({ items: [ROLE], total: 1 });
      return Response.json({}, { status: 404 });
    });
    vi.stubGlobal("fetch", f);
    return f;
  }
  const wrap = () =>
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <AccessControlPage />
      </QueryClientProvider>,
    );
  afterEach(() => vi.unstubAllGlobals());

  it("grants a permission immediately and confirms with a toast", async () => {
    const f = api();
    wrap();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Manage Collection Agent" }),
    );
    const box = await screen.findByRole("checkbox", {
      name: "report.view_team",
    });
    expect(box).not.toBeChecked();
    expect(screen.getByText("Sensitive")).toBeInTheDocument();
    await user.click(box);
    await waitFor(() => {
      const post = f.mock.calls.find(([, i]) => i?.method === "POST")!;
      expect(String(post[0])).toBe(
        `/api/superadmin/iam/roles/${U1}/permissions`,
      );
      expect(JSON.parse(String(post[1]!.body))).toEqual({ permission_id: U2 });
    });
    expect(
      await screen.findByText(/Added report.view_team to Collection Agent/),
    ).toBeInTheDocument();
  });

  it("removes a granted permission", async () => {
    const f = api([PERMS[0]]);
    wrap();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Manage Collection Agent" }),
    );
    const box = await screen.findByRole("checkbox", {
      name: "report.view_team",
    });
    await waitFor(() => expect(box).toBeChecked());
    await user.click(box);
    await waitFor(() =>
      expect(f.mock.calls.some(([, i]) => i?.method === "DELETE")).toBe(true),
    );
    expect(
      await screen.findByText(/Removed report.view_team from Collection Agent/),
    ).toBeInTheDocument();
  });

  it("creates a role from the dialog", async () => {
    const f = api();
    wrap();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New role…" }));
    const dialog = await screen.findByRole("dialog");
    const create = within(dialog).getByRole("button", { name: "Create role" });
    expect(create).toBeDisabled();
    await user.type(
      within(dialog).getByLabelText("Role code"),
      "branch_reviewer",
    );
    await user.type(
      within(dialog).getByLabelText("Role name"),
      "Branch Reviewer",
    );
    await user.click(create);
    await waitFor(() => {
      const post = f.mock.calls.find(
        ([u, i]) => i?.method === "POST" && String(u).endsWith("/roles"),
      )!;
      expect(JSON.parse(String(post[1]!.body))).toMatchObject({
        code: "BRANCH_REVIEWER",
        name: "Branch Reviewer",
      });
    });
  });

  it("shows IAM's refusal as an error toast", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "POST")
          return Response.json(
            { message: "Role is not active" },
            { status: 409 },
          );
        if (url.includes("/permissions?"))
          return Response.json({ items: PERMS, total: 2 });
        if (url.includes("/permissions")) return Response.json([]);
        return Response.json({ items: [ROLE], total: 1 });
      }),
    );
    wrap();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Manage Collection Agent" }),
    );
    await user.click(
      await screen.findByRole("checkbox", { name: "report.view_team" }),
    );
    expect(await screen.findByText("Role is not active")).toBeInTheDocument();
  });

  it("opens a role from the list and can go back to all roles", async () => {
    api();
    wrap();
    const user = userEvent.setup();
    expect(await screen.findByText("Collection Agent")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Manage Collection Agent" }),
    );
    expect(await screen.findByText("Permissions granted")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /All roles/ }));
    expect(
      await screen.findByRole("button", { name: "New role…" }),
    ).toBeInTheDocument();
  });

  it("shows only granted permissions when asked", async () => {
    api([PERMS[0]]);
    wrap();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Manage Collection Agent" }),
    );
    await screen.findByRole("checkbox", { name: "policy.approve" });
    await user.selectOptions(screen.getByLabelText("Show"), "granted");
    expect(
      screen.queryByRole("checkbox", { name: "policy.approve" }),
    ).toBeNull();
    expect(
      screen.getByRole("checkbox", { name: "report.view_team" }),
    ).toBeInTheDocument();
  });

  it("pages through roles ten at a time", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({
      ...ROLE,
      id: `00000000-0000-4000-8000-0000000000${String(i).padStart(2, "0")}`,
      code: `ROLE_${String(i).padStart(2, "0")}`,
      name: `Role ${String(i).padStart(2, "0")}`,
    }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ items: many, total: 12 })),
    );
    wrap();
    const user = userEvent.setup();
    expect(await screen.findByText("1–10 of 12 roles")).toBeInTheDocument();
    expect(screen.queryByText("Role 11")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("11–12 of 12 roles")).toBeInTheDocument();
    expect(screen.getByText("Role 11")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Search roles…"), "Role 03");
    expect(await screen.findByText("1–1 of 1 roles")).toBeInTheDocument();
  });

  it("asks the server for the right page of users", async () => {
    const f = vi.fn(async (url: string) =>
      url.includes("/users?")
        ? Response.json({
            items: [
              {
                id: U1,
                username: "a.one",
                display_name: "A One",
                email: "a@x.co",
                status: "ACTIVE",
              },
            ],
            total: 25,
          })
        : Response.json({ items: [ROLE], total: 1 }),
    );
    vi.stubGlobal("fetch", f);
    wrap();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Users" }));
    expect(await screen.findByText("1–10 of 25 users")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() =>
      expect(
        f.mock.calls.some(([u]) =>
          String(u).includes("users?limit=10&offset=10"),
        ),
      ).toBe(true),
    );
  });
});
