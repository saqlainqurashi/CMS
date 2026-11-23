"use client";
import { useState } from "react";
import { keepPreviousData } from "@tanstack/react-query";
import * as Tabs from "@radix-ui/react-tabs";
import { ArrowLeft, LockKeyhole } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import {
  Badge,
  EmptyState,
  PageHeader,
  Panel,
  QueryState,
  SearchInput,
} from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Pager } from "@/components/ui/pager";
import { Toaster, useToasts } from "@/components/ui/toast";

type Role = {
  id: string;
  code: string;
  name: string;
  description: string | null;
  status: string;
  is_system: boolean;
  is_privileged: boolean;
};
type Permission = {
  id: string;
  code: string;
  description: string;
  category: string;
  is_sensitive: boolean;
};
type UserRow = {
  id: string;
  username: string;
  display_name: string;
  email: string;
  status: string;
};
type UserRole = { id: string; role: Role };
type Page<T> = { items: T[]; total: number };

const OWN_ROLE = "SUPER_ADMIN";
const PAGE_SIZE = 10;

async function iam<T>(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(`/api/superadmin/iam/${path}`, {
    method,
    credentials: "same-origin",
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  }).catch((error) => {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "Unable to reach the server. Check your connection.");
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.message ?? "The request could not be completed",
    );
  return data as T;
}

const useRoles = () =>
  useQuery({
    queryKey: ["sa", "roles"],
    queryFn: ({ signal }) =>
      iam<Page<Role>>("GET", "roles?limit=200", undefined, signal),
    retry: false,
  });

export function AccessControlPage() {
  const { toasts, push, dismiss } = useToasts();
  const notify: Notify = {
    ok: (title) => push({ tone: "success", title }),
    fail: (e) =>
      push({
        tone: "error",
        title: "Change not applied",
        description: e.message,
      }),
  };
  return (
    <>
      <Toaster toasts={toasts} onDismiss={dismiss} />
      <PageHeader
        eyebrow="ACCESS"
        title="Roles & permissions"
        description="Decide what each role can do and who holds which role. Changes take effect immediately and are recorded in the audit log."
      />
      <Tabs.Root defaultValue="roles">
        <Tabs.List className="tabs-list" aria-label="Access control">
          <Tabs.Trigger value="roles">Roles</Tabs.Trigger>
          <Tabs.Trigger value="users">Users</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="roles">
          <RolesTab {...notify} />
        </Tabs.Content>
        <Tabs.Content value="users">
          <UsersTab {...notify} />
        </Tabs.Content>
      </Tabs.Root>
    </>
  );
}

type Notify = { ok: (title: string) => void; fail: (e: Error) => void };

function BackLink({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <div style={{ margin: "4px 0 12px" }}>
      <Button variant="ghost" size="sm" onClick={onClick}>
        <ArrowLeft size={15} aria-hidden /> {label}
      </Button>
    </div>
  );
}

const roleKind = (r: Role) =>
  r.is_privileged ? "Privileged" : r.is_system ? "System" : "Custom";

/* ------------------------------------------------------------------ roles */
function RolesTab({ ok, fail }: Notify) {
  const roles = useRoles();
  const [openId, setOpenId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const items = roles.data?.items ?? [];
  const open = items.find((r) => r.id === openId);
  if (open)
    return (
      <>
        <BackLink label="All roles" onClick={() => setOpenId(null)} />
        <RoleDetail role={open} ok={ok} fail={fail} />
      </>
    );
  const matching = items.filter((r) =>
    `${r.name} ${r.code}`.toLowerCase().includes(search.toLowerCase()),
  );
  const lastPage = Math.max(1, Math.ceil(matching.length / PAGE_SIZE));
  const shown = matching.slice(
    (Math.min(page, lastPage) - 1) * PAGE_SIZE,
    Math.min(page, lastPage) * PAGE_SIZE,
  );
  return (
    <Panel
      title="Roles"
      description="Choose a role to see and change what it is allowed to do."
      action={<Button onClick={() => setCreating(true)}>New role…</Button>}
    >
      <div className="filter-toolbar">
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
          placeholder="Search roles…"
        />
      </div>
      <QueryState query={roles}>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Role</th>
                <th>Type</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.id}>
                  <td>
                    <strong>{r.name}</strong>
                    <div className="muted mono">{r.code}</div>
                  </td>
                  <td>
                    <Badge tone={r.is_privileged ? "amber" : "gray"}>
                      {roleKind(r)}
                    </Badge>
                  </td>
                  <td>
                    <Badge tone={r.status === "ACTIVE" ? "green" : "red"}>
                      {r.status === "ACTIVE" ? "Active" : "Inactive"}
                    </Badge>
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={`Manage ${r.name}`}
                      onClick={() => setOpenId(r.id)}
                    >
                      Manage permissions
                    </Button>
                  </td>
                </tr>
              ))}
              {!shown.length && (
                <tr>
                  <td colSpan={4}>No roles match.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <Pager
          total={matching.length}
          page={page}
          pageSize={PAGE_SIZE}
          onPage={setPage}
          noun="roles"
        />
      </QueryState>
      <CreateRoleDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={(r) => {
          setOpenId(r.id);
          ok(`Role ${r.code} created. Now choose its permissions.`);
        }}
        fail={fail}
      />
    </Panel>
  );
}

function CreateRoleDialog({
  open,
  onOpenChange,
  onCreated,
  fail,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onCreated: (r: Role) => void;
  fail: (e: Error) => void;
}) {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const valid = /^[A-Z][A-Z0-9_]{2,63}$/.test(code) && name.trim().length > 0;
  const create = useMutation({
    mutationFn: () =>
      iam<Role>("POST", "roles", {
        code,
        name: name.trim(),
        description: description.trim() || null,
      }),
    onSuccess: (role) => {
      client.invalidateQueries({ queryKey: ["sa", "roles"] });
      setCode("");
      setName("");
      setDescription("");
      onOpenChange(false);
      onCreated(role);
    },
    onError: fail,
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Create a role"
      description="A new role starts with no permissions. Add them after creating it."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <div className="dialog-body" style={{ display: "grid", gap: 14 }}>
          <label className="field">
            <span>Code (capital letters, digits and _)</span>
            <input
              aria-label="Role code"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="BRANCH_REVIEWER"
              autoComplete="off"
            />
          </label>
          <label className="field">
            <span>Name</span>
            <input
              aria-label="Role name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Branch Reviewer"
            />
          </label>
          <label className="field">
            <span>Description (optional)</span>
            <textarea
              aria-label="Role description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
            />
          </label>
        </div>
        <div className="dialog-footer">
          <Button
            type="button"
            variant="ghost"
            onClick={() => onOpenChange(false)}
          >
            Cancel
          </Button>
          <Button type="submit" disabled={!valid || create.isPending}>
            {create.isPending ? "Creating…" : "Create role"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RoleDetail({ role, ok, fail }: { role: Role } & Notify) {
  const client = useQueryClient();
  const catalog = useQuery({
    queryKey: ["sa", "permissions"],
    queryFn: ({ signal }) =>
      iam<Page<Permission>>("GET", "permissions?limit=200", undefined, signal),
    retry: false,
  });
  const granted = useQuery({
    queryKey: ["sa", "role-permissions", role.id],
    queryFn: ({ signal }) =>
      iam<Permission[]>(
        "GET",
        `roles/${role.id}/permissions`,
        undefined,
        signal,
      ),
    retry: false,
  });
  const [filter, setFilter] = useState("");
  const [show, setShow] = useState<"all" | "granted">("all");
  const locked = role.code === OWN_ROLE;
  const has = new Set((granted.data ?? []).map((p) => p.id));
  const toggle = useMutation<unknown, Error, { p: Permission; on: boolean }>({
    mutationFn: ({ p, on }) =>
      on
        ? iam<Permission>("POST", `roles/${role.id}/permissions`, {
            permission_id: p.id,
          })
        : iam<void>("DELETE", `roles/${role.id}/permissions/${p.id}`),
    onSuccess: (_, { p, on }) => {
      client.invalidateQueries({
        queryKey: ["sa", "role-permissions", role.id],
      });
      ok(
        `${on ? "Added" : "Removed"} ${p.code} ${on ? "to" : "from"} ${role.name}`,
      );
    },
    onError: fail,
  });
  const status = useMutation({
    mutationFn: (next: "ACTIVE" | "INACTIVE") =>
      iam<Role>("PATCH", `roles/${role.id}`, { status: next }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["sa", "roles"] });
      ok(`${r.name} is now ${r.status === "ACTIVE" ? "active" : "inactive"}`);
    },
    onError: fail,
  });
  const all = catalog.data?.items ?? [];
  const q = filter.trim().toLowerCase();
  const visible = all.filter(
    (p) =>
      (show === "all" || has.has(p.id)) &&
      (!q ||
        p.code.includes(q) ||
        p.description.toLowerCase().includes(q) ||
        p.category.includes(q)),
  );
  const categories = [...new Set(visible.map((p) => p.category))];
  return (
    <>
      <PageHeader
        eyebrow="ROLE"
        title={role.name}
        description={role.description ?? `Role code ${role.code}`}
        actions={
          !role.is_system && (
            <Button
              variant="outline"
              disabled={status.isPending}
              onClick={() =>
                status.mutate(role.status === "ACTIVE" ? "INACTIVE" : "ACTIVE")
              }
            >
              {role.status === "ACTIVE" ? "Deactivate role" : "Activate role"}
            </Button>
          )
        }
      />
      {locked && (
        <div className="info-banner" role="note">
          <LockKeyhole size={18} aria-hidden />
          This is your own role. Its permissions can&apos;t be changed from
          here, so nobody can grant or remove their own access.
        </div>
      )}
      <div className="detail-grid panel padded">
        <div>
          <small>Role code</small>
          <strong className="mono">{role.code}</strong>
        </div>
        <div>
          <small>Type</small>
          <strong>{roleKind(role)}</strong>
        </div>
        <div>
          <small>Status</small>
          <strong>{role.status === "ACTIVE" ? "Active" : "Inactive"}</strong>
        </div>
        <div>
          <small>Permissions granted</small>
          <strong>
            {granted.data ? `${granted.data.length} of ${all.length}` : "…"}
          </strong>
        </div>
      </div>
      <Panel
        title="Permissions"
        description="Tick a permission to give it to this role; untick to take it away. Each change applies straight away."
      >
        <div className="filter-toolbar">
          <SearchInput
            value={filter}
            onChange={setFilter}
            placeholder="Search permissions…"
          />
          <select
            aria-label="Show"
            value={show}
            onChange={(e) => setShow(e.target.value as "all" | "granted")}
          >
            <option value="all">Show all permissions</option>
            <option value="granted">Show only granted</option>
          </select>
        </div>
        <QueryState query={catalog}>
          <QueryState query={granted}>
            <div className="permission-matrix">
              {categories.map((category) => (
                <fieldset key={category}>
                  <legend style={{ textTransform: "capitalize" }}>
                    {category}
                  </legend>
                  {visible
                    .filter((p) => p.category === category)
                    .map((p) => (
                      <label key={p.id} className="permission-row">
                        <input
                          type="checkbox"
                          aria-label={p.code}
                          checked={has.has(p.id)}
                          disabled={locked || toggle.isPending}
                          onChange={(e) =>
                            toggle.mutate({ p, on: e.target.checked })
                          }
                        />
                        <span>
                          <code>{p.code}</code>
                          <small>{p.description}</small>
                        </span>
                        {p.is_sensitive && (
                          <Badge tone="amber">Sensitive</Badge>
                        )}
                      </label>
                    ))}
                </fieldset>
              ))}
              {!visible.length && (
                <p className="empty-state">No matching permissions.</p>
              )}
            </div>
          </QueryState>
        </QueryState>
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ users */
function UsersTab({ ok, fail }: Notify) {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<string | null>(null);
  const users = useQuery({
    queryKey: ["sa", "users", q, page],
    queryFn: ({ signal }) =>
      iam<Page<UserRow>>(
        "GET",
        `users?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}${q ? `&q=${encodeURIComponent(q)}` : ""}`,
        undefined,
        signal,
      ),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const items = users.data?.items ?? [];
  const open = items.find((u) => u.id === openId);
  if (open)
    return (
      <>
        <BackLink label="All users" onClick={() => setOpenId(null)} />
        <UserRoles user={open} ok={ok} fail={fail} />
      </>
    );
  return (
    <Panel
      title="Users"
      description="Choose a user to see and change the roles they hold."
    >
      <div className="filter-toolbar">
        <SearchInput
          value={q}
          onChange={(v) => {
            setQ(v);
            setPage(1);
          }}
          placeholder="Search by name or username…"
        />
      </div>
      <QueryState query={users}>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>User</th>
                <th>Email</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {items.map((u) => (
                <tr key={u.id}>
                  <td>
                    <strong>{u.display_name}</strong>
                    <div className="muted mono">{u.username}</div>
                  </td>
                  <td>{u.email}</td>
                  <td>
                    <Badge tone={u.status === "ACTIVE" ? "green" : "red"}>
                      {u.status === "ACTIVE" ? "Active" : "Inactive"}
                    </Badge>
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={`Manage roles of ${u.display_name}`}
                      onClick={() => setOpenId(u.id)}
                    >
                      Manage roles
                    </Button>
                  </td>
                </tr>
              ))}
              {!items.length && (
                <tr>
                  <td colSpan={4}>No users found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <Pager
          total={users.data?.total ?? 0}
          page={page}
          pageSize={PAGE_SIZE}
          onPage={setPage}
          noun="users"
        />
      </QueryState>
    </Panel>
  );
}

function UserRoles({ user, ok, fail }: { user: UserRow } & Notify) {
  const client = useQueryClient();
  const roles = useRoles();
  const held = useQuery({
    queryKey: ["sa", "user-roles", user.id],
    queryFn: ({ signal }) =>
      iam<UserRole[]>("GET", `users/${user.id}/roles`, undefined, signal),
    retry: false,
  });
  const [pick, setPick] = useState("");
  const heldIds = new Set((held.data ?? []).map((r) => r.role.id));
  const available = (roles.data?.items ?? []).filter(
    (r) => r.status === "ACTIVE" && !heldIds.has(r.id),
  );
  const refresh = () =>
    client.invalidateQueries({ queryKey: ["sa", "user-roles", user.id] });
  const assign = useMutation({
    mutationFn: (roleId: string) =>
      iam<UserRole>("POST", `users/${user.id}/roles`, { role_id: roleId }),
    onSuccess: (r) => {
      setPick("");
      refresh();
      ok(`${r.role.name} assigned to ${user.display_name}`);
    },
    onError: fail,
  });
  const revoke = useMutation({
    mutationFn: (r: Role) =>
      iam<void>("DELETE", `users/${user.id}/roles/${r.id}`),
    onSuccess: (_, r) => {
      refresh();
      ok(`${r.name} removed from ${user.display_name}`);
    },
    onError: fail,
  });
  return (
    <>
      <PageHeader
        eyebrow="USER"
        title={user.display_name}
        description={`${user.username} · ${user.email}`}
      />
      <Panel
        title="Add a role"
        description="The user gets everything the role allows as soon as you add it."
      >
        <div className="filter-toolbar">
          <select
            aria-label="Role to add"
            value={pick}
            onChange={(e) => setPick(e.target.value)}
          >
            <option value="">Choose a role…</option>
            {available.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} ({r.code})
              </option>
            ))}
          </select>
          <Button
            disabled={!pick || assign.isPending}
            onClick={() => assign.mutate(pick)}
          >
            {assign.isPending ? "Adding…" : "Add role"}
          </Button>
        </div>
      </Panel>
      <Panel
        title="Roles this user holds"
        description="Remove a role to take its permissions away."
      >
        <QueryState query={held}>
          {(held.data ?? []).length ? (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Type</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {(held.data ?? []).map((ur) => (
                    <tr key={ur.id}>
                      <td>
                        <strong>{ur.role.name}</strong>
                        <div className="muted mono">{ur.role.code}</div>
                      </td>
                      <td>
                        <Badge tone={ur.role.is_privileged ? "amber" : "gray"}>
                          {roleKind(ur.role)}
                        </Badge>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <Button
                          size="sm"
                          variant="outline"
                          aria-label={`Remove ${ur.role.name}`}
                          disabled={revoke.isPending}
                          onClick={() => revoke.mutate(ur.role)}
                        >
                          Remove
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState message="This user holds no roles." />
          )}
        </QueryState>
      </Panel>
    </>
  );
}
