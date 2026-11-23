"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";

export type SimState = {
  run_id: string;
  business_date: string;
  customers: number;
  active_accounts: number;
  upcoming_installments: number;
  overdue_accounts: number;
  events_recorded: number;
};
export type Customer = {
  customer_id: string;
  customer_ref: string;
  full_name: string;
  national_id_token: string;
  phone_placeholder: string;
  email_placeholder: string;
  city: string;
  province: string;
  branch_code: string;
  monthly_income: string;
  status: "ACTIVE" | "INACTIVE";
  customer_since: string;
  seeded?: boolean;
};
export type AccountSummary = {
  account_id: string;
  account_number: string;
  customer_id: string;
  customer_name?: string;
  customer_ref?: string;
  seeded?: boolean;
  product_code?: string;
  product_name?: string;
  product_family?: string | null;
  business_group?: string | null;
  category?: string;
  status: string;
  opened_date: string;
  closed_date?: string | null;
  close_reason?: string | null;
  outstanding_balance: string;
  overdue_amount: string;
  overdue_installments: number;
  next_due_date: string | null;
  next_due_amount: string | null;
  last_payment_at?: string | null;
  overdue_since?: string | null;
  overdue_days?: number | null;
};
export type ScheduleRow = {
  installment_no: number;
  due_date: string;
  effective_due_date: string;
  amount: string;
  principal: string;
  interest: string;
  paid: string;
  remaining: string;
  last_payment_date?: string | null;
  status: "PAID" | "OVERDUE" | "DUE" | "SCHEDULED" | "PARTIALLY_PAID";
};
export type PaymentRow = {
  transaction_id: string;
  txn_type: "PAYMENT" | "REVERSAL";
  status: string;
  amount: string;
  channel: string;
  initiated_at?: string | null;
  failure_reason?: string | null;
  posted_at: string | null;
  effective_date: string | null;
  payment_context: string;
  reversed?: boolean;
};
export type AccountDetail = AccountSummary & {
  customer: { customer_id: string; customer_ref: string; full_name: string };
  product: {
    product_code: string;
    product_name: string;
    category: string;
    family?: string | null;
    business_group?: string | null;
  };
  business_date: string;
  assumptions: string;
  schedule: ScheduleRow[];
  payments: PaymentRow[];
  events: {
    event_id: string;
    event_type: string;
    account_sequence: number;
    recorded_at: string;
  }[];
};
export type Page<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};
export type Reference = {
  branches: { branch_code: string; branch_name: string; city: string }[];
  products: {
    product_code: string;
    product_name: string;
    category: string;
    method: string;
    family?: string | null;
    business_group?: string | null;
  }[];
};
export type Flow = {
  event_id: string;
  account_id: string;
  account_number: string;
  event_type: string;
  account_sequence: number;
  correlation_id: string;
  business_date: string | null;
  occurred_at: string;
  recorded_at: string;
  status:
    | "PUBLISHED"
    | "DELINQUENCY_PROCESSED"
    | "COLLECTIONS_PROCESSED"
    | "FAILED"
    | "DEAD_LETTERED";
  published_at: string | null;
  kafka_partition: number | null;
  kafka_offset: number | null;
  delinquency_result: string | null;
  delinquency_processed_at: string | null;
  delinquency_event_ids: string[];
  collections_outcome: string | null;
  collections_processed_at: string | null;
  case_id: string | null;
  attempts: number;
  last_error: string | null;
};
export type IntegrationStatus = {
  by_status: Record<string, number>;
  awaiting_publish: number;
  kafka_reachable: boolean;
  delinquency_events: number;
  delinquency_events_processed_by_collections: number;
  topics: { banking: string; delinquency: string; dead_letter: string };
};
export type DelinquencyState = {
  snapshot: {
    dpd: number;
    bucket: string;
    overdue_amount: string;
    is_collection_eligible: boolean;
    effective_date: string;
  };
  version: number;
} | null;

export async function simRequest<T>(
  area: "simulator" | "integration",
  path: string,
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const response = await fetch(`/api/${area}/${path}`, {
    method: options.method ?? "GET",
    credentials: "same-origin",
    headers:
      options.body === undefined
        ? undefined
        : { "Content-Type": "application/json" },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  }).catch(() => {
    throw new ApiError(0, "Unable to reach the server. Check your connection.");
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.message ?? "The request could not be completed",
    );
  return data as T;
}

const sim = <T>(path: string, o?: { method?: string; body?: unknown }) =>
  simRequest<T>("simulator", path, o);
const integ = <T>(path: string, o?: { method?: string; body?: unknown }) =>
  simRequest<T>("integration", path, o);
const qs = (p: Record<string, string | number | undefined>) => {
  const q = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => {
    if (v !== undefined && v !== "") q.set(k, String(v));
  });
  return q.size ? `?${q}` : "";
};

export const useSimState = () =>
  useQuery({
    queryKey: ["sim", "state"],
    queryFn: () => sim<SimState>("state"),
    refetchInterval: 5000,
  });
export type ProductType = {
  product_code: string;
  product_name: string;
  category: "PERSONAL_LOAN" | "ASSET_FINANCING" | "CREDIT_CARD";
  currency: string;
  method: string | null;
  supported: boolean;
  family: string | null;
  business_group: string | null;
  source: "SEEDED" | "SIMULATOR";
  accounts: number;
  terms: number[] | null;
  rate_range: [number, number] | null;
  principal_range: [number, number] | null;
  card: Record<string, string | number> | null;
};
export type ProductInput = {
  product_code: string;
  product_name: string;
  category: "PERSONAL_LOAN" | "ASSET_FINANCING";
  terms: number[];
  rate_min: string;
  rate_max: string;
  principal_min: string;
  principal_max: string;
  family?: string;
  business_group?: "CRBG" | "SME_AGRI" | "CIBG";
  method?: "REDUCING_BALANCE" | "FLAT_RATE";
};
export const useProducts = () =>
  useQuery({
    queryKey: ["sim", "products"],
    queryFn: () => sim<{ items: ProductType[] }>("products"),
    staleTime: 30000,
  });
export const useReference = () =>
  useQuery({
    queryKey: ["sim", "reference"],
    queryFn: () => sim<Reference>("reference"),
    staleTime: 60000,
  });
export const useCustomers = (p: {
  q?: string;
  status?: string;
  scope?: string;
  limit: number;
  offset: number;
}) =>
  useQuery({
    queryKey: ["sim", "customers", p],
    queryFn: () => sim<Page<Customer>>(`customers${qs(p)}`),
    placeholderData: (prev) => prev,
  });
export const useAccounts = (p: {
  q?: string;
  scope?: string;
  limit: number;
  offset: number;
}) =>
  useQuery({
    queryKey: ["sim", "accounts", p],
    queryFn: () => sim<Page<AccountSummary>>(`accounts${qs(p)}`),
    placeholderData: (prev) => prev,
  });
export const useCustomerAccounts = (id: string | null) =>
  useQuery({
    queryKey: ["sim", "customer-accounts", id],
    queryFn: () => sim<Page<AccountSummary>>(`customers/${id}/accounts`),
    enabled: !!id,
  });
export type TrailRow = {
  seq: number;
  at: string;
  business_date: string;
  kind:
    | "DISBURSED"
    | "INSTALLMENT_DUE"
    | "BECAME_OVERDUE"
    | "PAYMENT"
    | "PAYMENT_REVERSED"
    | "PAYMENT_FAILED"
    | "PAYMENT_PENDING"
    | "LOAN_COMPLETED";
  title: string;
  detail: string | null;
  amount: string | null;
  installment_no: number | null;
  transaction_id: string | null;
  status: string | null;
  paid_to_date: string;
  overdue_amount: string;
  upcoming_amount: string;
  /** Amount of the next installment still to be paid (absent from an older simulator build). */
  next_installment_amount?: string;
  outstanding_balance: string;
};
export type AccountTrail = {
  account_id: string;
  account_number: string;
  business_date: string;
  consistent: boolean;
  note?: string;
  product?: {
    product_code: string;
    product_name: string;
    category: string;
    family?: string | null;
    business_group?: string | null;
  } | null;
  items: TrailRow[];
};
export const useAccountTrail = (id: string, enabled = true) =>
  useQuery({
    queryKey: ["sim", "trail", id],
    queryFn: () => sim<AccountTrail>(`accounts/${id}/trail`),
    enabled,
    refetchInterval: 5000,
  });
export type CmsKind =
  | "CASE_OPENED"
  | "ASSIGNMENT"
  | "STATUS"
  | "CONTACT"
  | "PROMISE_MADE"
  | "PROMISE_KEPT"
  | "PROMISE_PARTIALLY_KEPT"
  | "PROMISE_BROKEN"
  | "PROMISE_CANCELLED"
  | "REFRESH";
export type CmsItem = {
  at: string;
  kind: CmsKind;
  title: string;
  detail: string | null;
  case_number: string;
  amount?: string | null;
};
export type CmsActivity = {
  account_id: string;
  cases: CmsCase[];
  items: CmsItem[];
};
/** The newer fields are absent when the Collections service is an older build, so every one is optional. */
export type CmsCase = {
  case_number: string;
  status: string;
  dpd?: number;
  priority?: string;
  assigned_team_id?: string | null;
  assigned_user_id?: string | null;
  assigned_to?: string | null;
  supervisor?: string | null;
  next_step?: string;
};
/** What the CMS did for the account (case, assignment, contacts, promises to pay, balance refreshes). Optional: the trail still works without it. */
export const useCmsActivity = (id: string, enabled = true) =>
  useQuery({
    queryKey: ["sim", "cms-activity", id],
    queryFn: () => integ<CmsActivity>(`accounts/${id}/cms-activity`),
    enabled,
    retry: false,
    refetchInterval: 5000,
  });
export const useAccount = (id: string) =>
  useQuery({
    queryKey: ["sim", "account", id],
    queryFn: () => sim<AccountDetail>(`accounts/${id}`),
    refetchInterval: 5000,
  });
export type OverdueScenario = {
  scenario:
    | "SALARY_DELAY"
    | "MISSED_INSTALLMENT"
    | "PARTIAL_PAYER"
    | "TWO_MISSED"
    | "SERIOUS"
    | "CUSTOM";
  label: string;
  story: string;
  days_past_due: number;
  feasible: boolean;
  reason: string | null;
  missed?: number[];
  overdue_amount?: string;
  partial_payment?: string;
  dpd?: number;
  bucket?: string;
  expected_case?: boolean;
  team_code?: string;
  team_name?: string;
  case_note?: string;
  auto_assign?: boolean;
  auto_assign_min_dpd?: number;
  assign_note?: string;
};
export type OverdueScenarios = {
  account_id: string;
  business_date: string;
  city: string;
  scenarios: OverdueScenario[];
};
export type SimulateOverdueResult = {
  plan: OverdueScenario;
  installment_due_events: number;
  payment: { amount: string } | null;
  account: AccountDetail;
};
/** `dueDate` (YYYY-MM-DD) adds the CUSTOM scenario: the oldest unpaid installment fell due on that date. */
export const useOverdueScenarios = (id: string, dueDate?: string) =>
  useQuery({
    queryKey: ["sim", "overdue-scenarios", id, dueDate ?? null],
    queryFn: () =>
      sim<OverdueScenarios>(
        `accounts/${id}/overdue-scenarios${dueDate ? `?due_date=${encodeURIComponent(dueDate)}` : ""}`,
      ),
    placeholderData: (prev) => prev,
  });
export const useFlows = (p: {
  status?: string;
  account_id?: string;
  limit: number;
  offset: number;
}) =>
  useQuery({
    queryKey: ["integration", "flow", p],
    queryFn: () => integ<Page<Flow>>(`flow${qs(p)}`),
    refetchInterval: 2000,
    placeholderData: (prev) => prev,
  });
export const useIntegrationStatus = () =>
  useQuery({
    queryKey: ["integration", "status"],
    queryFn: () => integ<IntegrationStatus>("status"),
    refetchInterval: 3000,
  });
export const useDelinquencyState = (accountId: string) =>
  useQuery({
    queryKey: ["integration", "delinquency", accountId],
    queryFn: () =>
      integ<{ state: DelinquencyState }>(
        `accounts/${accountId}/delinquency`,
      ).then((r) => r.state),
    refetchInterval: 3000,
  });

/** Every write refreshes simulator + monitor queries: the backends are the single source of truth. */
export function useSimMutation<TBody = unknown, TResult = unknown>(
  path: (b: TBody) => string,
  method = "POST",
  payload: (b: TBody) => unknown = (b) => b,
) {
  const client = useQueryClient();
  return useMutation<TResult, Error, TBody>({
    mutationFn: (body) =>
      sim<TResult>(path(body), { method, body: payload(body) }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["sim"] });
      client.invalidateQueries({ queryKey: ["integration"] });
    },
  });
}
export function useRetryFlow() {
  const client = useQueryClient();
  return useMutation<unknown, Error, string>({
    mutationFn: (eventId) =>
      integ(`flow/${eventId}/retry`, { method: "POST", body: {} }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["integration"] }),
  });
}

export const money = (value: string | number | null | undefined) =>
  value === null || value === undefined
    ? "—"
    : `PKR ${Number(value).toLocaleString("en-PK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const day = (iso: string | null | undefined) =>
  iso
    ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString(
        "en-GB",
        { day: "2-digit", month: "short", year: "numeric" },
      )
    : "—";
// Always Asia/Karachi (the app's operating timezone, shown in the footer), never the browser's own zone.
export const stamp = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString("en-GB", {
        timeZone: "Asia/Karachi",
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      })
    : "—";
export const newKey = () =>
  `ui-${crypto.randomUUID().replaceAll("-", "").slice(0, 24)}`;
