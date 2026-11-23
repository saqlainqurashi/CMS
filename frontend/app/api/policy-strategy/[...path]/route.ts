import { NextRequest } from "next/server";
import { getAccessToken } from "@/lib/auth/server";
import { backendUrl, configHint } from "@/lib/gateway";

/**
 * Same-origin BFF for the Policy & Strategy Service. The browser never sees the service URL or the access token (HttpOnly cookie,
 * forwarded as a Bearer token). The service verifies the token, asks IAM what the user may do and enforces maker-checker; this layer only
 * (a) allow-lists resources (the service's internal /api/internal/** API is unreachable by construction), (b) rejects cross-origin
 * writes, (c) bounds time and (d) normalises errors.
 */
const RESOURCES = new Set([
  "policies",
  "strategies",
  "simulations",
  "reference",
]);
const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;
const WRITES = new Set(["POST", "PATCH", "DELETE"]);

async function handle(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  if (
    !RESOURCES.has(path[0]) ||
    path.length > 4 ||
    !path.every((s) => SEGMENT.test(s))
  )
    return Response.json({ message: "Endpoint not found" }, { status: 404 });
  const target = backendUrl(
    "policy-strategy",
    `${path.join("/")}${request.nextUrl.search}`,
  );
  if (!target)
    return Response.json(
      {
        message: `The Policy & Strategy service is not configured. ${configHint("policy-strategy")}`,
        code: "not_configured",
      },
      { status: 503 },
    );
  if (
    WRITES.has(request.method) &&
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
      signal: AbortSignal.timeout(30000),
    });
  } catch {
    return Response.json(
      {
        message: "The Policy & Strategy service is unavailable. Please retry.",
        code: "upstream_unavailable",
      },
      { status: 503 },
    );
  }
  if (upstream.status === 204)
    return new Response(null, {
      status: 204,
      headers: { "Cache-Control": "no-store" },
    });
  const data = await upstream.json().catch(() => null);
  if (!upstream.ok) {
    const error = data?.error as
      | {
          code?: string;
          message?: string;
          request_id?: string;
          details?: unknown;
        }
      | undefined;
    return Response.json(
      {
        message:
          error?.message ??
          "The Policy & Strategy service could not complete the request.",
        code: error?.code,
        requestId: error?.request_id,
        details: error?.details,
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
