import "server-only";

/**
 * One place that turns "backend + resource path" into a URL.
 *
 * GATEWAY_BASE_URL set  -> every backend call goes through the API gateway:  <gateway>/v1/<backend>/<path>
 * otherwise (legacy)    -> the service's own URL (IAM_API_BASE_URL, COLLECTIONS_API_BASE_URL, DELINQUENCY_API_BASE_URL)
 *
 * The gateway wins when both are configured. Paths are resource paths without a leading slash, e.g. "cases?limit=8",
 * "auth/login", "accounts/<id>/history". URLs are server-only: the browser never learns them.
 */
export type Backend = "iam" | "collections" | "delinquency" | "policy-strategy";

const LEGACY_ENV: Record<Backend, string> = {
  iam: "IAM_API_BASE_URL",
  collections: "COLLECTIONS_API_BASE_URL",
  delinquency: "DELINQUENCY_API_BASE_URL",
  "policy-strategy": "POLICY_STRATEGY_API_BASE_URL",
};

const trim = (url: string) => url.replace(/\/+$/, "");

export function gatewayBase(): string | null {
  const base = process.env.GATEWAY_BASE_URL?.trim();
  return base ? trim(base) : null;
}

export function backendConfigured(backend: Backend): boolean {
  return gatewayBase() !== null || Boolean(process.env[LEGACY_ENV[backend]]);
}

export function backendUrl(backend: Backend, path: string): string | null {
  const gateway = gatewayBase();
  if (gateway) return `${gateway}/v1/${backend}/${path}`;
  const direct = process.env[LEGACY_ENV[backend]];
  if (!direct) return null;
  // Delinquency's public API lives under /api/v1/delinquency; IAM and Collections under /api/v1.
  return `${trim(direct)}/api/v1/${backend === "delinquency" ? "delinquency/" : ""}${path}`;
}

/** Human hint for "not configured" messages. */
export const configHint = (backend: Backend) =>
  `Set GATEWAY_BASE_URL (preferred) or ${LEGACY_ENV[backend]}.`;
