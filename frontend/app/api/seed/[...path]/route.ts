import { NextRequest } from "next/server";
import { getAccessToken, getSession } from "@/lib/auth/server";

/**
 * Same-origin BFF for the seed-admin service (data_seed/seed/admin). The browser never sees its URL or the access token.
 * This layer allow-lists paths, requires the signed-in user to hold `platform.seed.manage`, rejects cross-origin writes and
 * bounds time. The seed-admin service verifies the token and the permission again with IAM and is the authority.
 */
const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;
const allowed = (method: string, path: string[]) =>
  path.every((s) => SEGMENT.test(s)) &&
  ((method === "GET" && ["runs", "config"].includes(path.join("/"))) ||
    (method === "GET" && path[0] === "jobs" && path.length <= 2) ||
    (method === "POST" && path.join("/") === "jobs"));

async function handle(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  if (!allowed(request.method, path))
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
  if (!session.permissions.includes("platform.seed.manage"))
    return Response.json(
      { message: "You do not have the required permission" },
      { status: 403 },
    );
  const base = (
    process.env.SEED_ADMIN_API_BASE_URL?.trim() || "http://localhost:8005"
  ).replace(/\/+$/, "");
  const hasBody = request.method === "POST";
  let upstream: Response;
  try {
    upstream = await fetch(`${base}/api/v1/seed/${path.join("/")}`, {
      method: request.method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(hasBody ? { "Content-Type": "application/json" } : {}),
      },
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(30000),
    });
  } catch {
    return Response.json(
      {
        message:
          "The seed-admin service is unreachable. Start it with: uvicorn seed.admin.app:app --port 8005 (from data_seed).",
      },
      { status: 503 },
    );
  }
  const data = await upstream.json().catch(() => null);
  if (!upstream.ok)
    return Response.json(
      {
        message:
          typeof data?.message === "string"
            ? data.message
            : "The seed-admin service could not complete the request.",
      },
      { status: upstream.status },
    );
  return Response.json(data ?? {}, {
    status: upstream.status,
    headers: { "Cache-Control": "no-store" },
  });
}
export { handle as GET, handle as POST };
