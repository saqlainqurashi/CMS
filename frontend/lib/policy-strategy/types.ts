export type PolicyStatus =
  "DRAFT" | "SUBMITTED" | "APPROVED" | "REJECTED" | "ACTIVE" | "RETIRED";

export type Page<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};

export type VersionSummary = {
  id: string;
  version_no: number;
  status: PolicyStatus;
  effective_from: string;
  effective_to: string | null;
  synthetic: boolean;
  created_by: string;
  submitted_by: string | null;
  approved_by: string | null;
  activated_by: string | null;
  approved_at: string | null;
  activated_at: string | null;
  updated_at: string;
  row_version: number;
};

export type PolicyItem = {
  id: string;
  policy_code: string;
  category: string;
  name: string;
  description: string | null;
  created_by: string;
  created_at: string;
  latest_version: VersionSummary;
  active_version_no: number | null;
  version_count: number;
};

export type RuleOut = {
  rule_code: string;
  position: number;
  name: string;
  description: string | null;
  priority: number;
  specificity: number;
  condition: Record<string, unknown>;
  outcome: Record<string, unknown>;
  effective_from: string | null;
  effective_to: string | null;
  enabled: boolean;
};

export type VersionDetail = VersionSummary & {
  policy_id: string;
  name: string;
  description: string | null;
  scope: Record<string, string[]>;
  fallback: Record<string, unknown> | null;
  content_hash: string | null;
  last_modified_by: string;
  submitted_at: string | null;
  rejected_by: string | null;
  rejected_at: string | null;
  retired_at: string | null;
  approval_comments: string | null;
  created_at: string;
  rules: RuleOut[];
};

export type Summary = {
  total_policies: number;
  by_status: Record<PolicyStatus, number>;
  draft: number;
  pending_approval: number;
  active: number;
  recently_activated: {
    policy_id: string;
    policy_code: string;
    version_no: number;
    name: string;
    kind: string;
    activated_at: string;
    effective_from: string;
  }[];
};

export type HistoryEvent = {
  id: number;
  policy_id: string;
  policy_code?: string;
  version_id: string;
  event: string;
  from_status: string | null;
  to_status: string;
  actor_id: string;
  comment: string | null;
  occurred_at: string;
};

export type AuditEvent = {
  id: number;
  occurred_at: string;
  actor_ref: string | null;
  action: string;
  outcome: string;
  details: Record<string, unknown>;
  request_id: string | null;
};

export type ValidationReport = {
  valid: boolean;
  rule_count: number;
  errors: { code: string; message: string; rules?: string[] }[];
  warnings: { code: string; message: string; rules?: string[] }[];
};

export type SimulationResult = {
  index: number;
  input: Record<string, unknown>;
  status: string;
  matched_rule: string | null;
  strategy_code: string | null;
  recommended_action: string | null;
  recommended_priority: string | null;
  escalation_required: boolean;
  reason_codes: string[];
  explanation: string;
  missing_fields: string[];
};

export type Summary2 = {
  status_counts: Record<string, number>;
  strategy_distribution: Record<string, number>;
  priority_distribution: Record<string, number>;
  action_distribution: Record<string, number>;
  matched_rule_breakdown: Record<string, number>;
  escalation_counts: { recommended: number; not_recommended: number };
};

export type SimulationReport = {
  simulation_id: string;
  kind: string;
  policy_code: string;
  category: string;
  version_no: number;
  version_status: string;
  business_date: string;
  case_count: number;
  validation: ValidationReport;
  summary: Summary2;
  results: SimulationResult[];
  comparison?: {
    compared_version_no: number;
    changed_count: number;
    unchanged_count: number;
    changes: {
      index: number;
      input: Record<string, unknown>;
      changed_fields: string[];
      explanation: string;
    }[];
    summary_before: Summary2;
    summary_after: Summary2;
  };
};

/** Product categories currently loaded (data seed). `available: false` = could not be read; typed identifiers are still accepted. */
export type ProductReference = {
  available: boolean;
  categories: {
    category: string;
    products: { code: string; name: string }[];
  }[];
};

export type StrategyDefinition = {
  code: string;
  name: string;
  description: string | null;
  active: boolean;
  synthetic: boolean;
  /** Policies whose live or in-flight versions still recommend this strategy (it cannot be retired while any). */
  used_by: string[];
};
