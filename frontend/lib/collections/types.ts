/** Response contracts of the Collections Service (services/collections-service). Money is a decimal string; dates are ISO strings. */
export type CaseStatus = "OPEN" | "IN_PROGRESS" | "ESCALATED" | "CLOSED";
export type Priority = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type CaseView =
  | "all"
  | "my"
  | "team"
  | "unassigned"
  | "escalated"
  | "closed"
  | "followup_due";

export interface CaseSummary {
  case_id: string;
  case_number: string;
  status: CaseStatus;
  priority: Priority;
  opening_source: string;
  opening_event_id: string | null;
  policy_version: string;
  opened_at: string;
  closed_at: string | null;
  closure_reason: string | null;
  reopen_count: number;
  account: {
    account_id: string;
    account_number: string;
    product_code: string;
    product_category: string;
    bank_branch_code: string | null;
    currency: string;
    product_name?: string | null;
    product_family?: string | null;
    business_group?: string | null;
  };
  customer: { customer_id: string; customer_ref: string; display_name: string };
  financial: {
    outstanding_balance: string | null;
    balance_as_of: string | null;
    overdue_amount: string;
    dpd: number;
    bucket: string;
    financial_as_of: string;
    delinquency_snapshot_date: string | null;
    synced_at: string;
  };
  ownership: {
    assigned_user_id: string | null;
    assigned_team_id: string | null;
    branch_id: string | null;
    region_id: string | null;
    portfolio_id: string | null;
  };
  last_activity_at: string | null;
  next_followup_at: string | null;
  cure_detected_at: string | null;
}

export interface Interaction {
  interaction_id: string;
  agent_user_id: string;
  channel: string;
  outcome: string;
  notes: string | null;
  contacted_at: string;
  follow_up_action: string | null;
  next_follow_up_at: string | null;
}
export type PtpStatus =
  "ACTIVE" | "KEPT" | "PARTIALLY_KEPT" | "BROKEN" | "CANCELLED";
export interface Ptp {
  demo_received_amount?: string;
  ptp_id: string;
  promised_amount: string;
  promise_date: string;
  created_business_date: string;
  status: PtpStatus;
  notes: string | null;
  fulfilled_amount: string;
  fulfillment_date: string | null;
  evaluated_as_of: string | null;
  status_reason: string | null;
  payment_refs: string[];
}
export interface Task {
  task_id: string;
  task_type: string;
  title: string;
  notes: string | null;
  assigned_user_id: string | null;
  due_at: string;
  status: "PENDING" | "COMPLETED" | "CANCELLED";
  is_overdue: boolean;
  completed_at: string | null;
  outcome: string | null;
}
export interface Escalation {
  escalation_id: string;
  destination_type: string;
  from_team_id: string | null;
  to_team_id: string | null;
  to_user_id: string | null;
  reason: string;
  previous_status: CaseStatus;
  resulting_status: CaseStatus;
  escalated_at: string;
}
export interface Assignment {
  id: string;
  assignment_type: string;
  assigned_user_id: string | null;
  assigned_team_id: string | null;
  previous_user_id: string | null;
  previous_team_id: string | null;
  reason: string | null;
  assigned_at: string;
}
export interface CaseDetail extends CaseSummary {
  demo_payments_enabled?: boolean;
  interactions: Interaction[];
  ptps: Ptp[];
  tasks: Task[];
  escalations: Escalation[];
  assignments: Assignment[];
}
export interface AuditEntry {
  id: number;
  occurred_at: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  outcome: string;
  details: Record<string, unknown>;
  request_id: string | null;
  source_event_id: string | null;
}
export interface StatusHistoryEntry {
  id: string;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  actor_type: string;
  occurred_at: string;
}
export interface History {
  status_history: StatusHistoryEntry[];
  audit: AuditEntry[];
  audit_total: number;
}
export interface AssignableUser {
  user_id: string;
  username: string | null;
  display_name: string | null;
  member_role: string | null;
}
export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
type Bucketed = Record<string, { cases: number; overdue_amount: string }>;
export interface Summary {
  as_of: string;
  active_cases: number;
  overdue_amount: string;
  outstanding_balance: string;
  closed_cases: number;
  unassigned_cases: number;
  my_cases: number;
  escalated_cases: number;
  followups_due: number;
  overdue_tasks: number;
  by_status: Bucketed;
  by_bucket: Bucketed;
  by_priority: Bucketed;
  by_product: Bucketed;
  ptp_by_status: Record<string, number>;
}
export interface CaseQuery {
  view: CaseView;
  status?: CaseStatus;
  q?: string;
  bucket?: string;
  product_category?: string;
  priority?: string;
  sort?: string;
  direction?: "asc" | "desc";
  limit: number;
  offset: number;
}

/** One governed decision from the Policy & Strategy service, as Collections relays it (advisory; nothing is executed). */
export type PolicyDecisionView = {
  status: string;
  policy_code: string | null;
  policy_version: number | null;
  strategy_name: string | null;
  recommended_action: string | null;
  recommended_priority: string | null;
  follow_up_window: {
    min_days?: number | null;
    max_days?: number | null;
  } | null;
  escalation: { required?: boolean; destination?: string | null } | null;
  allowed_actions: string[];
  restricted_actions: string[];
  explanation: string | null;
  missing_fields: string[];
};
export type PolicyRecommendation =
  | { available: false; mode: string; reason: string }
  | {
      available: true;
      mode: string;
      decisions: Record<string, PolicyDecisionView>;
    };
