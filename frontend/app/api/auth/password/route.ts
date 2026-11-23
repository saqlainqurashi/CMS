import { NextRequest } from "next/server";
import { getAccessToken } from "@/lib/auth/server";
import { backendConfigured, backendUrl } from "@/lib/gateway";

/**
 * Change the signed-in user's own password. Forwards to IAM (POST /api/v1/me/password) with the HttpOnly-cookie token;
 * IAM verifies the current password and enforces the password policy. Passwords are never logged or echoed back.
 */
export async function POST(request: NextRequest) {
  if (process.env.IAM_ADAPTER !== "live" || !backendConfigured("iam"))
    return Response.json(
      { message: "Changing passwords is not available in this environment" },
      { status: 404 },
    );
  if (request.headers.get("origin") !== request.nextUrl.origin)
    return Response.json(
      { message: "Same-origin request required" },
      { status: 403 },
    );
  const token = await getAccessToken();
  if (!token)
    return Response.json(
      { message: "Session expired. Please sign in again." },
      { status: 401 },
    );
  const { currentPassword, newPassword } = (await request
    .json()
    .catch(() => ({}))) as { currentPassword?: string; newPassword?: string };
  if (!currentPassword || !newPassword)
    return Response.json(
      { message: "Enter your current and new password" },
      { status: 422 },
    );
  let upstream: Response;
  try {
    upstream = await fetch(backendUrl("iam", "me/password")!, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(10000),
    });
  } catch {
    return Response.json(
      { message: "IAM service is unavailable" },
      { status: 503 },
    );
  }
  if (upstream.ok) return Response.json({ ok: true });
  const data = await upstream.json().catch(() => null);
  const message = data?.error?.message;
  // Validation (400/422) and a wrong current password (403) carry user-actionable text; anything else is generic.
  if ([400, 403, 422].includes(upstream.status))
    return Response.json(
      {
        message:
          typeof message === "string"
            ? message
            : "The password could not be changed",
      },
      { status: upstream.status === 422 ? 400 : upstream.status },
    );
  if (upstream.status === 401)
    return Response.json(
      { message: "Session expired. Please sign in again." },
      { status: 401 },
    );
  return Response.json(
    { message: "The password could not be changed. Please try again." },
    { status: 502 },
  );
}
