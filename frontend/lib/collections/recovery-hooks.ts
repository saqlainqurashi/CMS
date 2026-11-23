"use client";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { collections } from "./client";
import { referralState, type Referral } from "./recovery";
import type { CaseStatus, CaseSummary } from "./types";

const retry = (count: number, error: Error) =>
  !(error instanceof ApiError && error.status >= 400 && error.status < 500) &&
  count < 1;

/**
 * The officer's referrals: cases assigned to them that are escalated (awaiting review) or in progress (accepted). The reason for
 * a referral lives in the case's escalation history, so each case is read in full (a few cases per officer; failures tolerated).
 */
export const useReferrals = () =>
  useQuery({
    queryKey: ["collections", "referrals"],
    queryFn: async ({ signal }) => {
      const pages = await Promise.all(
        (["ESCALATED", "IN_PROGRESS"] as CaseStatus[]).map((status) =>
          collections.cases(
            {
              view: "my",
              status,
              limit: 100,
              offset: 0,
              sort: "priority",
              direction: "desc",
            },
            signal,
          ),
        ),
      );
      const items: CaseSummary[] = pages.flatMap((p) => p.items);
      return Promise.all(
        items.map(async (c): Promise<Referral & { summary: CaseSummary }> => ({
          summary: c,
          state: referralState(c.status)!,
          detail: await collections.case(c.case_id, signal).catch(() => null),
        })),
      );
    },
    retry,
  });
