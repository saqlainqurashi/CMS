import { NextRequest } from "next/server";
import { getAccessToken, getSession } from "@/lib/auth/server";

/**
 * Shared same-origin BFF for the DEVELOPMENT-ONLY banking simulator and integration monitor. The browser never sees the service URLs or the
 * access token. This layer allow-lists paths, requires the signed-in user to hold `platform.simulator.manage`, rejects cross-origin writes and
 * bounds time. The downstream services verify the token and the permission again with IAM and are the authority.
 */
export const PERMISSION = "platform.simulator.manage";
const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;

export type Target = {
  env: string;
  fallback: string;
  prefix: string;
  label: string;
  allowed: (method: string, path: string[]) => boolean;
};

const id = (s?: string) => !!s && SEGMENT.test(s);

export const SIMULATOR: Target = {
  env: "SIMULATOR_API_BASE_URL",
  fallback: "http://localhost:8006",
  prefix: "/api/v1/simulator",
  label: "banking simulator",
  allowed: (m, p) => {
    const key = p.join("/");
    if (m === "GET")
      return (
        [
          "state",
          "reference",
          "history",
          "customers",
          "accounts",
          "products",
        ].includes(key) ||
        (p[0] === "customers" && p.length === 2) ||
        (p[0] === "customers" && p[2] === "accounts" && p.length === 3) ||
        (p[0] === "accounts" && p.length === 2) ||
        (p[0] === "accounts" &&
          p[2] === "overdue-scenarios" &&
          p.length === 3) ||
        (p[0] === "accounts" && p[2] === "trail" && p.length === 3)
      );
    if (m === "POST")
      return (
        ["customers", "accounts", "products", "business-date/advance"].includes(
          key,
        ) ||
        key === "business-date/simulate-missed-installment" ||
        (p[0] === "accounts" && p[2] === "payments" && p.length === 3) ||
        (p[0] === "accounts" &&
          p[2] === "simulate-overdue" &&
          p.length === 3) ||
        (p[0] === "accounts" &&
          p[2] === "payments" &&
          p[4] === "reverse" &&
          p.length === 5)
      );
    if (m === "PATCH") return p[0] === "customers" && p.length === 2;
    if (m === "DELETE")
      return (p[0] === "customers" || p[0] === "accounts") && p.length === 2;
    return false;
  },
};

export const INTEGRATION: Target = {
  env: "INTEGRATION_API_BASE_URL",
  fallback: "http://localhost:8007",
  prefix: "/api/v1/integration",
  label: "integration service",
  allowed: (m, p) => {
    const key = p.join("/");
    if (m === "GET")
      return (
        ["status", "flow", "delinquency-events"].includes(key) ||
        (p[0] === "flow" && p.length === 2) ||
        (p[0] === "accounts" && p[2] === "delinquency" && p.length === 3) ||
        (p[0] === "accounts" && p[2] === "cms-activity" && p.length === 3)
      );
    return (
      m === "POST" && p[0] === "flow" && p[2] === "retry" && p.length === 3
    );
  },
};

export async function proxy(
  request: NextRequest,
  path: string[],
  target: Target,
) {
  if (!path.every((s) => id(s)) || !target.allowed(request.method, path))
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
  if (!session.permissions.includes(PERMISSION))
    return Response.json(
      { message: "You do not have the required permission" },
      { status: 403 },
    );
  const base = (process.env[target.env]?.trim() || target.fallback).replace(
    /\/+$/,
    "",
  );
  const hasBody = request.method === "POST" || request.method === "PATCH";
  let upstream: Response;
  try {
    upstream = await fetch(
      `${base}${target.prefix}/${path.join("/")}${request.nextUrl.search}`,
      {
        method: request.method,
        headers: {
          Authorization: `Bearer ${token}`,
          ...(hasBody ? { "Content-Type": "application/json" } : {}),
        },
        body: hasBody ? await request.text() : undefined,
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(30000),
      },
    );
  } catch {
    return Response.json(
      {
        message: `The ${target.label} is unreachable. Start the demo profile: docker compose --profile demo up -d`,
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
            : typeof data?.detail === "string"
              ? data.detail
              : `The ${target.label} could not complete the request.`,
      },
      { status: upstream.status },
    );
  return Response.json(data ?? {}, {
    headers: { "Cache-Control": "no-store" },
  });
}
