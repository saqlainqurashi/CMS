import { ApiError } from "@/lib/api/error";
import type {
  AuditEvent,
  HistoryEvent,
  Page,
  PolicyItem,
  SimulationReport,
  ProductReference,
  StrategyDefinition,
  Summary,
  ValidationReport,
  VersionDetail,
  VersionSummary,
} from "./types";

const BASE = "/api/policy-strategy";

/** Details the service attaches to 422/409 answers (validation problems, conflicting rules ...). */
export class PolicyApiError extends ApiError {
  constructor(
    status: number,
    message: string,
    public code?: string,
    public details?: unknown,
  ) {
    super(status, message);
    this.name = "PolicyApiError";
  }
}

export async function pRequest<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    params?: object;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const query = new URLSearchParams();
  Object.entries(options.params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== "" && v !== null) query.set(k, String(v));
  });
  const timeout = AbortSignal.timeout(30000);
  const response = await fetch(
    `${BASE}/${path}${query.size ? `?${query}` : ""}`,
    {
      method: options.method ?? "GET",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal
        ? AbortSignal.any([options.signal, timeout])
        : timeout,
    },
  ).catch((error) => {
    if (error.name === "AbortError") throw error;
    throw new ApiError(
      0,
      "Unable to reach the Policy & Strategy service. Check your connection and retry.",
    );
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new PolicyApiError(
      response.status,
      data?.message ?? "The request could not be completed",
      data?.code,
      data?.details,
    );
  return data as T;
}

export const policyApi = {
  summary: (signal?: AbortSignal) =>
    pRequest<Summary>("policies/summary", { signal }),
  list: (params: object, signal?: AbortSignal) =>
    pRequest<Page<PolicyItem>>("policies", { params, signal }),
  policy: (id: string, signal?: AbortSignal) =>
    pRequest<PolicyItem>(`policies/${id}`, { signal }),
  versions: (id: string, signal?: AbortSignal) =>
    pRequest<VersionSummary[]>(`policies/${id}/versions`, { signal }),
  version: (id: string, no: number, signal?: AbortSignal) =>
    pRequest<VersionDetail>(`policies/${id}/versions/${no}`, { signal }),
  history: (id: string, signal?: AbortSignal) =>
    pRequest<Page<HistoryEvent>>(`policies/${id}/history`, {
      params: { limit: 100 },
      signal,
    }),
  audit: (id: string, signal?: AbortSignal) =>
    pRequest<Page<AuditEvent>>(`policies/${id}/audit`, {
      params: { limit: 100 },
      signal,
    }),
  globalHistory: (params: object, signal?: AbortSignal) =>
    pRequest<Page<HistoryEvent>>("policies/history", { params, signal }),
  definitions: (includeInactive = false, signal?: AbortSignal) =>
    pRequest<StrategyDefinition[]>("strategies/definitions", {
      params: includeInactive ? { include_inactive: true } : {},
      signal,
    }),
  productCategories: (signal?: AbortSignal) =>
    pRequest<ProductReference>("reference/product-categories", { signal }),
  addStrategy: (body: unknown) =>
    pRequest<StrategyDefinition>("strategies/definitions", {
      method: "POST",
      body,
    }),
  patchStrategy: (code: string, body: unknown) =>
    pRequest<StrategyDefinition>(`strategies/definitions/${code}`, {
      method: "PATCH",
      body,
    }),
  validate: (id: string, versionNo?: number) =>
    pRequest<ValidationReport>(`policies/${id}/validate`, {
      method: "POST",
      params: { version_no: versionNo },
    }),
  simulate: (body: unknown) =>
    pRequest<SimulationReport>("simulations", { method: "POST", body }),
  action: (id: string, action: string, body: unknown, params?: object) =>
    pRequest<VersionDetail>(`policies/${id}/${action}`, {
      method: "POST",
      body,
      params,
    }),
  create: (body: unknown) =>
    pRequest<VersionDetail>("policies", { method: "POST", body }),
  newVersion: (id: string, body: unknown) =>
    pRequest<VersionDetail>(`policies/${id}/versions`, {
      method: "POST",
      body,
    }),
  patchDraft: (id: string, body: unknown) =>
    pRequest<VersionDetail>(`policies/${id}/draft`, { method: "PATCH", body }),
  deleteDraft: (id: string) =>
    pRequest<void>(`policies/${id}/draft`, { method: "DELETE" }),
};
