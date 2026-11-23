"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { policyApi } from "./client";

/** Denials and validation failures are final answers; only transient failures retry (once). */
const retry = (count: number, error: Error) =>
  !(error instanceof ApiError && error.status >= 400 && error.status < 500) &&
  count < 1;

const KEY = "policy-strategy";

export const useSummary = () =>
  useQuery({
    queryKey: [KEY, "summary"],
    queryFn: ({ signal }) => policyApi.summary(signal),
    retry,
  });

export const usePolicies = (params: {
  q?: string;
  status?: string;
  category?: string;
  limit?: number;
  offset?: number;
}) =>
  useQuery({
    queryKey: [KEY, "list", params],
    queryFn: ({ signal }) => policyApi.list(params, signal),
    placeholderData: (previous) => previous,
    retry,
  });

export const usePolicy = (id: string) =>
  useQuery({
    queryKey: [KEY, "policy", id],
    queryFn: ({ signal }) => policyApi.policy(id, signal),
    retry,
  });

export const useVersions = (id: string) =>
  useQuery({
    queryKey: [KEY, "versions", id],
    queryFn: ({ signal }) => policyApi.versions(id, signal),
    retry,
  });

export const useVersion = (id: string, no: number | undefined) =>
  useQuery({
    queryKey: [KEY, "version", id, no],
    queryFn: ({ signal }) => policyApi.version(id, no as number, signal),
    enabled: no !== undefined,
    retry,
  });

export const useHistory = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: [KEY, "history", id],
    queryFn: ({ signal }) => policyApi.history(id, signal),
    enabled,
    retry,
  });

export const useAudit = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: [KEY, "audit", id],
    queryFn: ({ signal }) => policyApi.audit(id, signal),
    enabled,
    retry,
  });

export const useGlobalHistory = (params: {
  event?: string;
  limit?: number;
  offset?: number;
}) =>
  useQuery({
    queryKey: [KEY, "global-history", params],
    queryFn: ({ signal }) => policyApi.globalHistory(params, signal),
    placeholderData: (previous) => previous,
    retry,
  });

/** Product categories from the loaded (seeded) products; a failure is non-fatal because identifiers can still be typed. */
export const useProductCategories = () =>
  useQuery({
    queryKey: [KEY, "reference", "product-categories"],
    queryFn: ({ signal }) => policyApi.productCategories(signal),
    staleTime: 60_000,
    retry,
  });

export const useDefinitions = (includeInactive = false) =>
  useQuery({
    queryKey: [KEY, "definitions", includeInactive],
    queryFn: ({ signal }) => policyApi.definitions(includeInactive, signal),
    retry,
  });

/** Every mutation refreshes all policy queries: the service is the single source of truth. */
export function usePolicyMutation<TVars, TResult>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: [KEY] }),
  });
}
