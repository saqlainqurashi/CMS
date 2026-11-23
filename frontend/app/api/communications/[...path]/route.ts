import { NextRequest } from "next/server";
import { getAccessToken } from "@/lib/auth/server";

/**
 * Same-origin BFF for the Communications Service. The browser never sees the service URL or the access token: the IAM token lives in an
 * HttpOnly cookie and is forwarded as a Bearer token. The Communications Service verifies it, asks IAM what the user may do, and decides.
 * This layer only (a) allow-lists resources, (b) rejects cross-origin writes, (c) bounds time, and (d) normalises errors.
 */
const RESOURCES = new Set([
  "communications",
  "templates",
  "cases",
  "preferences",
]);
const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;

async function handle(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  if (
    !RESOURCES.has(path[0]) ||
    path.length > 3 ||
    !path.every((s) => SEGMENT.test(s))
  )
    return Response.json({ message: "Endpoint not found" }, { status: 404 });
  const base = process.env.COMMUNICATION_API_BASE_URL;
  const target = base
    ? `${base.replace(/\/$/, "")}/api/v1/${path.join("/")}${request.nextUrl.search}`
    : null;
  if (!target)
    return Response.json(
      {
        message: `The Communications service is not configured. Set COMMUNICATION_API_BASE_URL.`,
        code: "not_configured",
      },
      { status: 503 },
    );
  if (
    request.method !== "GET" &&
    request.headers.get("origin") !== request.nextUrl.origin
  )
    return Response.json(
      { message: "Same-origin request required" },
      { status: 403 },
    );
  const token = await getAccessToken();
  if (!token)
    return Response.json(
      {
        message: "Session expired. Please sign in again.",
        code: "unauthenticated",
      },
      { status: 401 },
    );
  const hasBody = request.method === "POST" || request.method === "PATCH";
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers: {
        Authorization: `Bearer ${token}`,
        "X-Request-ID": crypto.randomUUID().replaceAll("-", ""),
        ...(hasBody ? { "Content-Type": "application/json" } : {}),
      },
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(20000),
    });
  } catch {
    return Response.json(
      {
        message: "The Communications service is unavailable. Please retry.",
        code: "upstream_unavailable",
      },
      { status: 503 },
    );
  }
  const data = await upstream.json().catch(() => null);
  if (!upstream.ok) {
    const error = data?.error as
      { code?: string; message?: string; request_id?: string } | undefined;
    return Response.json(
      {
        message:
          error?.message ??
          "The Communications service could not complete the request.",
        code: error?.code,
        requestId: error?.request_id,
      },
      { status: upstream.status },
    );
  }
  return Response.json(data ?? {}, {
    status: upstream.status,
    headers: { "Cache-Control": "no-store" },
  });
}
export { handle as GET, handle as POST, handle as PATCH };
