import { ApiError } from "@/lib/api/error";
import type {
  AssignableUser,
  CaseDetail,
  CaseQuery,
  CaseSummary,
  History,
  Page,
  PolicyRecommendation,
  Ptp,
  Summary,
  Task,
} from "./types";

const BASE = "/api/collections";

/** Calls the same-origin BFF, which forwards the signed-in user's IAM token to the Collections Service. */
export async function cRequest<T>(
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
  const timeout = AbortSignal.timeout(20000);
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
      "Unable to reach the Collections service. Check your connection and retry.",
    );
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.message ?? "The request could not be completed",
    );
  return data as T;
}

export const collections = {
  summary: (signal?: AbortSignal) =>
    cRequest<Summary>("dashboard/summary", { signal }),
  cases: (params: CaseQuery, signal?: AbortSignal) =>
    cRequest<Page<CaseSummary>>("cases", { params, signal }),
  case: (id: string, signal?: AbortSignal) =>
    cRequest<CaseDetail>(`cases/${id}`, { signal }),
  history: (id: string, signal?: AbortSignal) =>
    cRequest<History>(`cases/${id}/history`, {
      params: { limit: 100 },
      signal,
    }),
  recommendation: (id: string, signal?: AbortSignal) =>
    cRequest<PolicyRecommendation>(`cases/${id}/policy-recommendation`, {
      signal,
    }),
  assignable: (id: string, signal?: AbortSignal) =>
    cRequest<AssignableUser[]>(`cases/${id}/assignable-users`, { signal }),
  post: <T = CaseDetail>(path: string, body: unknown) =>
    cRequest<T>(path, { method: "POST", body }),
  patch: <T = CaseDetail>(path: string, body: unknown) =>
    cRequest<T>(path, { method: "PATCH", body }),
};
export type { Ptp, Task };
