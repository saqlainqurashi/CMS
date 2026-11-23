import { NextRequest } from "next/server";
import { getAccessToken } from "@/lib/auth/server";
import { backendUrl, configHint } from "@/lib/gateway";

// This proxy exposes read endpoints only. Internal worker/replay/outbox routes are never forwarded.
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const { path } = await params;
  const endpoint = path.join("/");
  if (
    !/^(accounts|eligible-accounts|buckets\/summary|dashboard|cures|accounts\/[0-9a-f-]{36}(\/(history|transitions))?)$/.test(
      endpoint,
    )
  )
    return Response.json({ message: "Endpoint not found" }, { status: 404 });
  const token = await getAccessToken();
  if (!token)
    return Response.json(
      { message: "Sign in with IAM to view delinquency." },
      { status: 401 },
    );
  const target = backendUrl(
    "delinquency",
    `${endpoint}${request.nextUrl.search}`,
  );
  if (!target)
    return Response.json(
      {
        message: `Delinquency service is not configured. ${configHint("delinquency")}`,
      },
      { status: 503 },
    );
  try {
    const upstream = await fetch(target, {
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
      },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(15000),
    });
    const data = await upstream.json();
    return Response.json(
      upstream.ok
        ? data
        : { message: data.error?.message ?? "Delinquency request failed" },
      {
        status: upstream.status,
        headers: { "Cache-Control": "no-store" },
      },
    );
  } catch {
    return Response.json(
      { message: "Delinquency service is unavailable. Retry shortly." },
      { status: 503 },
    );
  }
}
