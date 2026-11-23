import { NextRequest } from "next/server";
import { getAccessToken, getSession } from "@/lib/auth/server";
import { backendUrl, configHint } from "@/lib/gateway";

/**
 * Same-origin BFF for the Super Administrator's role / permission / role-assignment controls. It forwards to the IAM
 * service with the caller's own token, so IAM remains the authority (permission checks, self-assignment and
 * self-escalation blocks, and the audit log). This layer only allow-lists paths and methods, requires the platform owner
 * permission, rejects cross-origin writes and bounds time.
 */
const ID = "[0-9a-fA-F-]{36}";
const ROUTES: { method: string; pattern: RegExp }[] = [
  { method: "GET", pattern: /^(roles|permissions|users)$/ },
  { method: "GET", pattern: new RegExp(`^roles/${ID}/permissions$`) },
  { method: "GET", pattern: new RegExp(`^users/${ID}/roles$`) },
  { method: "POST", pattern: /^roles$/ },
  { method: "POST", pattern: new RegExp(`^roles/${ID}/permissions$`) },
  { method: "POST", pattern: new RegExp(`^users/${ID}/roles$`) },
  { method: "PATCH", pattern: new RegExp(`^roles/${ID}$`) },
  { method: "DELETE", pattern: new RegExp(`^roles/${ID}/permissions/${ID}$`) },
  { method: "DELETE", pattern: new RegExp(`^users/${ID}/roles/${ID}$`) },
];
const QUERY = ["limit", "offset", "q", "status", "category"];

async function handle(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  const joined = path.join("/");
  if (
    !ROUTES.some((r) => r.method === request.method && r.pattern.test(joined))
  )
    return Response.json({ message: "Endpoint not found" }, { status: 404 });
  if (
    request.method !== "GET" &&
    request.headers.get("origin") !== request.nextUrl.origin
  )
    return Response.json(
      { message: "Same-origin request required" },
      { status: 403 },
    );
  const session = await getSession();
  const token = await getAccessToken();
  if (!session || !token)
    return Response.json(
      { message: "Session expired. Please sign in again." },
      { status: 401 },
    );
  if (!session.permissions.includes("platform.overview.read"))
    return Response.json(
      { message: "You do not have the required permission" },
      { status: 403 },
    );
  const base = backendUrl("iam", joined);
  if (!base)
    return Response.json(
      { message: `IAM is not configured. ${configHint("iam")}` },
      { status: 503 },
    );
  const query = new URLSearchParams();
  QUERY.forEach((k) => {
    const v = request.nextUrl.searchParams.get(k);
    if (v) query.set(k, v);
  });
  const hasBody = ["POST", "PATCH"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetch(`${base}${query.size ? `?${query}` : ""}`, {
      method: request.method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(hasBody ? { "Content-Type": "application/json" } : {}),
      },
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(15000),
    });
  } catch {
    return Response.json(
      { message: "IAM service is unavailable. Please retry." },
      { status: 503 },
    );
  }
  if (upstream.status === 204) return new Response(null, { status: 204 });
  const data = await upstream.json().catch(() => null);
  if (!upstream.ok) {
    const detail = data?.error?.message ?? data?.detail;
    return Response.json(
      {
        message:
          typeof detail === "string"
            ? detail
            : "IAM could not complete the request",
      },
      { status: upstream.status },
    );
  }
  return Response.json(data ?? {}, {
    status: upstream.status,
    headers: { "Cache-Control": "no-store" },
  });
}
export { handle as GET, handle as POST, handle as PATCH, handle as DELETE };
