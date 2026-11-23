import { request } from "@/lib/api/client";
export const buckets = [
  "CURRENT",
  "DPD_1_30",
  "DPD_31_60",
  "DPD_61_90",
  "DPD_90_PLUS",
];
export interface Snapshot {
  account_id: string;
  customer_ref: string;
  product: string;
  branch: string;
  risk_band: string | null;
  dpd: number;
  bucket: string;
  overdue_amount: string;
  overdue_obligation_count: number;
  oldest_unpaid_due_date: string | null;
  delinquency_start_date: string | null;
  effective_date: string;
  source_system: string;
  policy_version: string;
  is_collection_eligible: boolean;
}
export interface State {
  account_id: string;
  version: number;
  snapshot: Snapshot;
  posting_cutoff?: string;
}
export interface History {
  id: string;
  effective_date: string;
  posting_cutoff: string;
  processed_at: string;
  event_type: string;
  previous: Snapshot | null;
  snapshot: Snapshot;
  applied_to_current: boolean;
}
export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
export interface Dashboard {
  /** Accounts and distinct customers in the caller's visible portfolio (absent on older service builds). */
  total_accounts?: number;
  total_customers?: number;
  delinquent_accounts: number;
  overdue_exposure: string;
  eligible_accounts: number;
  new_delinquent_accounts: number;
  cured_accounts: number;
  source_context: string;
  oldest_state_date: string | null;
  latest_state_date: string | null;
  buckets: { bucket: string; accounts: number; overdue_amount: string }[];
  products: { product: string; accounts: number; overdue_amount: string }[];
  bucket_migrations: {
    from_bucket: string;
    to_bucket: string;
    count: number;
  }[];
  observed_exposure_trend: {
    effective_date: string;
    observed_accounts: number;
    overdue_amount: string;
  }[];
}
export const delinquencyApi = {
  list: (params: Record<string, string | number>, signal?: AbortSignal) =>
    request<Page<State>>("delinquency/accounts", { params, signal }),
  account: (id: string, signal?: AbortSignal) =>
    request<State>(`delinquency/accounts/${id}`, { signal }),
  history: (id: string, offset = 0, signal?: AbortSignal) =>
    request<Page<History>>(`delinquency/accounts/${id}/history`, {
      params: { limit: 50, offset },
      signal,
    }),
  dashboard: (from: string, to: string, signal?: AbortSignal) =>
    request<Dashboard>("delinquency/dashboard", {
      params: { from_date: from, to_date: to },
      signal,
    }),
  cures: (from: string, to: string, offset = 0, signal?: AbortSignal) =>
    request<Page<History>>("delinquency/cures", {
      params: { from_date: from, to_date: to, offset, limit: 50 },
      signal,
    }),
};
export const pkr = (value: string | number) =>
  new Intl.NumberFormat("en-PK", {
    style: "currency",
    currency: "PKR",
    maximumFractionDigits: 2,
  }).format(Number(value));
