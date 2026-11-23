"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { collections } from "./client";
import type { CaseQuery } from "./types";

/** Denials and validation failures are final answers: retrying them only delays the message. Transient failures retry once. */
const retry = (count: number, error: Error) =>
  !(error instanceof ApiError && error.status >= 400 && error.status < 500) &&
  count < 1;

export const useSummary = () =>
  useQuery({
    queryKey: ["collections", "summary"],
    queryFn: ({ signal }) => collections.summary(signal),
  });

export const useCases = (query: CaseQuery) =>
  useQuery({
    queryKey: ["collections", "cases", query],
    queryFn: ({ signal }) => collections.cases(query, signal),
    placeholderData: (previous) => previous,
    retry,
  });

export const useCase = (id: string) =>
  useQuery({
    queryKey: ["collections", "case", id],
    queryFn: ({ signal }) => collections.case(id, signal),
  });

export const useHistory = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: ["collections", "history", id],
    queryFn: ({ signal }) => collections.history(id, signal),
    enabled,
    retry,
  });

export const useRecommendation = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: ["collections", "recommendation", id],
    queryFn: ({ signal }) => collections.recommendation(id, signal),
    enabled,
    retry,
  });

export const useAssignable = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: ["collections", "assignable", id],
    queryFn: ({ signal }) => collections.assignable(id, signal),
    enabled,
    retry,
  });

/** Every mutation refreshes all Collections queries: the backend is the single source of truth. */
export function useCaseMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      path,
      body,
      method = "POST",
    }: {
      path: string;
      body: unknown;
      method?: "POST" | "PATCH";
    }) =>
      method === "PATCH"
        ? collections.patch(path, body)
        : collections.post(path, body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["collections"] }),
  });
}
