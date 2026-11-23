import { offsetDate } from "./format";
import type { Bucket } from "./portfolio";

/**
 * Fictional collection policies shared by the Policy Administrator (authoring) and Policy Approver (review)
 * workspaces. These are invented test assumptions, not any real bank's policy.
 */

export type PolicyStatus =
  "Draft" | "Pending approval" | "Active" | "Rejected" | "Retired";
export type PolicyScope =
  "All products" | "Personal Loan" | "Credit Card" | "Asset Finance";
export type Channel = "SMS" | "Email" | "Call" | "Letter" | "Field visit";

export type DpdCondition = {
  id: string;
  name: string;
  minDpd: number;
  maxDpd: number;
  scope: PolicyScope;
  action: string;
};
export type Strategy = {
  id: string;
  bucket: Bucket;
  approach: string;
  channels: Channel[];
  frequency: string;
  team: string;
};
export type CommRule = {
  id: string;
  trigger: string;
  channel: Channel;
  template: string;
  quietHours: string;
  maxPerWeek: number;
};
export type Threshold = {
  id: string;
  label: string;
  value: number;
  unit: string;
  action: string;
};
export type ChangeRow = {
  area: "DPD condition" | "Strategy" | "Communication" | "Threshold";
  field: string;
  current: string;
  proposed: string;
};
export type Review = {
  by: string;
  decision: "Approved" | "Rejected" | "Changes requested";
  comment: string;
  on: string;
};

export type Policy = {
  id: string;
  name: string;
  version: string;
  status: PolicyStatus;
  scope: PolicyScope;
  summary: string;
  author: string;
  updatedOn: string;
  submittedOn?: string;
  risk: "Low" | "Medium" | "High";
  conditions: DpdCondition[];
  strategies: Strategy[];
  comms: CommRule[];
  thresholds: Threshold[];
  /** What changes against the active version (present for pending/rejected policies). */
  changes: ChangeRow[];
  impact: {
    casesAffected: number;
    recoveryDelta: number;
    contactDelta: number;
    costDelta: number;
  };
  reviews: Review[];
};

const conditions = (scope: PolicyScope): DpdCondition[] => [
  {
    id: "c1",
    name: "Early reminder",
    minDpd: 1,
    maxDpd: 7,
    scope,
    action: "Send SMS reminder",
  },
  {
    id: "c2",
    name: "Agent contact",
    minDpd: 8,
    maxDpd: 30,
    scope,
    action: "Assign to collection agent",
  },
  {
    id: "c3",
    name: "Supervisor oversight",
    minDpd: 31,
    maxDpd: 60,
    scope,
    action: "Escalate to supervisor",
  },
  {
    id: "c4",
    name: "Recovery review",
    minDpd: 61,
    maxDpd: 999,
    scope,
    action: "Refer to recovery / legal",
  },
];

const strategies = (team: string): Strategy[] => [
  {
    id: "s1",
    bucket: "1-30",
    approach: "Soft reminder",
    channels: ["SMS", "Call"],
    frequency: "Every 3 days",
    team,
  },
  {
    id: "s2",
    bucket: "31-60",
    approach: "Firm follow-up",
    channels: ["Call", "Email"],
    frequency: "Every 2 days",
    team,
  },
  {
    id: "s3",
    bucket: "61-90",
    approach: "Arrangement focus",
    channels: ["Call", "Letter"],
    frequency: "Daily",
    team,
  },
  {
    id: "s4",
    bucket: "90+",
    approach: "Recovery strategy",
    channels: ["Call", "Field visit", "Letter"],
    frequency: "Daily",
    team,
  },
];

const comms = (): CommRule[] => [
  {
    id: "m1",
    trigger: "DPD = 1",
    channel: "SMS",
    template: "Gentle due-date reminder",
    quietHours: "21:00–08:00",
    maxPerWeek: 2,
  },
  {
    id: "m2",
    trigger: "DPD = 8",
    channel: "Call",
    template: "Agent call script — first contact",
    quietHours: "20:00–09:00",
    maxPerWeek: 3,
  },
  {
    id: "m3",
    trigger: "DPD = 31",
    channel: "Email",
    template: "Statement of arrears",
    quietHours: "—",
    maxPerWeek: 1,
  },
  {
    id: "m4",
    trigger: "DPD = 61",
    channel: "Letter",
    template: "Formal notice of default",
    quietHours: "—",
    maxPerWeek: 1,
  },
];

const thresholds = (): Threshold[] => [
  {
    id: "t1",
    label: "Escalate to supervisor",
    value: 60,
    unit: "DPD",
    action: "Create escalation",
  },
  {
    id: "t2",
    label: "Priority case overdue amount",
    value: 250_000,
    unit: "PKR",
    action: "Mark Critical",
  },
  {
    id: "t3",
    label: "Broken promises before escalation",
    value: 2,
    unit: "count",
    action: "Create escalation",
  },
  {
    id: "t4",
    label: "Max contact attempts per week",
    value: 5,
    unit: "count",
    action: "Pause outreach",
  },
];

const none = {
  casesAffected: 0,
  recoveryDelta: 0,
  contactDelta: 0,
  costDelta: 0,
};

export const policies: Policy[] = [
  {
    id: "POL-101",
    name: "Early Stage Reminder Policy",
    version: "v4",
    status: "Active",
    scope: "All products",
    summary:
      "Reminder and first-contact rules for accounts up to 30 days past due.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-40),
    risk: "Low",
    conditions: conditions("All products"),
    strategies: strategies("Lahore Early Stage"),
    comms: comms(),
    thresholds: thresholds(),
    changes: [],
    impact: none,
    reviews: [
      {
        by: "Imran Saeed",
        decision: "Approved",
        comment: "Clear, proportionate and consistent with conduct guidelines.",
        on: offsetDate(-41),
      },
    ],
  },
  {
    id: "POL-102",
    name: "Credit Card Grace Handling",
    version: "v2",
    status: "Active",
    scope: "Credit Card",
    summary:
      "Grace-period, minimum-payment and finance-charge reminders for cards.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-75),
    risk: "Medium",
    conditions: conditions("Credit Card"),
    strategies: strategies("Rawalpindi Mid Stage"),
    comms: comms(),
    thresholds: thresholds(),
    changes: [],
    impact: none,
    reviews: [
      {
        by: "Imran Saeed",
        decision: "Approved",
        comment: "Approved after review of fee disclosure wording.",
        on: offsetDate(-76),
      },
    ],
  },
  {
    id: "POL-103",
    name: "Late Stage Escalation Thresholds",
    version: "v3",
    status: "Pending approval",
    scope: "All products",
    summary:
      "Lowers the escalation DPD and tightens contact limits for late-stage accounts.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-2),
    submittedOn: offsetDate(-2),
    risk: "High",
    conditions: conditions("All products").map((c) =>
      c.id === "c3"
        ? { ...c, maxDpd: 45 }
        : c.id === "c4"
          ? { ...c, minDpd: 46 }
          : c,
    ),
    strategies: strategies("Faisalabad Late Stage"),
    comms: comms(),
    thresholds: thresholds().map((t) =>
      t.id === "t1"
        ? { ...t, value: 45 }
        : t.id === "t3"
          ? { ...t, value: 1 }
          : t,
    ),
    changes: [
      {
        area: "DPD condition",
        field: "Supervisor oversight — max DPD",
        current: "60",
        proposed: "45",
      },
      {
        area: "DPD condition",
        field: "Recovery review — min DPD",
        current: "61",
        proposed: "46",
      },
      {
        area: "Threshold",
        field: "Escalate to supervisor (DPD)",
        current: "60",
        proposed: "45",
      },
      {
        area: "Threshold",
        field: "Broken promises before escalation",
        current: "2",
        proposed: "1",
      },
    ],
    impact: {
      casesAffected: 412,
      recoveryDelta: 2.8,
      contactDelta: 11,
      costDelta: 4.2,
    },
    reviews: [],
  },
  {
    id: "POL-104",
    name: "Hardship Referral Rules",
    version: "v1",
    status: "Pending approval",
    scope: "Personal Loan",
    summary:
      "Defines when an agent must offer a hardship review instead of continuing collection.",
    author: "Imran Saeed",
    updatedOn: offsetDate(-1),
    submittedOn: offsetDate(-1),
    risk: "Medium",
    conditions: conditions("Personal Loan"),
    strategies: strategies("Lahore Early Stage"),
    comms: comms(),
    thresholds: thresholds(),
    changes: [
      {
        area: "Strategy",
        field: "61-90 approach",
        current: "Arrangement focus",
        proposed: "Hardship review first",
      },
      {
        area: "Threshold",
        field: "Hardship referral after broken promises",
        current: "—",
        proposed: "2",
      },
    ],
    impact: {
      casesAffected: 188,
      recoveryDelta: -0.6,
      contactDelta: -3,
      costDelta: 1.1,
    },
    reviews: [],
  },
  {
    id: "POL-105",
    name: "Contact Frequency Cap",
    version: "v2",
    status: "Pending approval",
    scope: "All products",
    summary:
      "Caps total weekly contact attempts across channels and extends quiet hours.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-4),
    submittedOn: offsetDate(-4),
    risk: "Low",
    conditions: conditions("All products"),
    strategies: strategies("Rawalpindi Mid Stage"),
    comms: comms().map((m) => ({
      ...m,
      quietHours: m.quietHours === "—" ? "—" : "20:00–09:00",
    })),
    thresholds: thresholds().map((t) =>
      t.id === "t4" ? { ...t, value: 4 } : t,
    ),
    changes: [
      {
        area: "Threshold",
        field: "Max contact attempts per week",
        current: "5",
        proposed: "4",
      },
      {
        area: "Communication",
        field: "SMS quiet hours",
        current: "21:00–08:00",
        proposed: "20:00–09:00",
      },
    ],
    impact: {
      casesAffected: 960,
      recoveryDelta: -0.9,
      contactDelta: -14,
      costDelta: -2.4,
    },
    reviews: [],
  },
  {
    id: "POL-106",
    name: "Asset Finance Recovery Strategy",
    version: "v1",
    status: "Draft",
    scope: "Asset Finance",
    summary:
      "Draft strategy for scooty and bike financing, including collateral-review triggers.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-3),
    risk: "High",
    conditions: conditions("Asset Finance"),
    strategies: strategies("Faisalabad Late Stage"),
    comms: comms(),
    thresholds: thresholds(),
    changes: [],
    impact: {
      casesAffected: 140,
      recoveryDelta: 1.9,
      contactDelta: 6,
      costDelta: 2.0,
    },
    reviews: [],
  },
  {
    id: "POL-107",
    name: "SMS Quiet Hours Update",
    version: "v1",
    status: "Rejected",
    scope: "All products",
    summary: "Proposed extension of SMS sending hours into the evening.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-9),
    submittedOn: offsetDate(-12),
    risk: "Medium",
    conditions: conditions("All products"),
    strategies: strategies("Lahore Early Stage"),
    comms: comms().map((m) =>
      m.channel === "SMS" ? { ...m, quietHours: "23:00–07:00" } : m,
    ),
    thresholds: thresholds(),
    changes: [
      {
        area: "Communication",
        field: "SMS quiet hours",
        current: "21:00–08:00",
        proposed: "23:00–07:00",
      },
    ],
    impact: {
      casesAffected: 1_240,
      recoveryDelta: 0.4,
      contactDelta: 8,
      costDelta: 0.3,
    },
    reviews: [
      {
        by: "Imran Saeed",
        decision: "Rejected",
        comment:
          "Late-evening SMS conflicts with customer-treatment guidelines. Keep the current quiet hours.",
        on: offsetDate(-9),
      },
    ],
  },
  {
    id: "POL-098",
    name: "Legacy Reminder Cadence",
    version: "v6",
    status: "Retired",
    scope: "All products",
    summary: "Superseded by the Early Stage Reminder Policy.",
    author: "Rukhsana Ali",
    updatedOn: offsetDate(-160),
    risk: "Low",
    conditions: conditions("All products"),
    strategies: strategies("Lahore Early Stage"),
    comms: comms(),
    thresholds: thresholds(),
    changes: [],
    impact: none,
    reviews: [],
  },
];

export const policyById = (id: string) => policies.find((p) => p.id === id);

/** Past review decisions for the approver's history view. */
export const decisionHistory: (Review & {
  policyId: string;
  policyName: string;
  author: string;
})[] = [
  {
    policyId: "POL-107",
    policyName: "SMS Quiet Hours Update",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Rejected",
    comment: policies[6].reviews[0].comment,
    on: offsetDate(-9),
  },
  {
    policyId: "POL-102",
    policyName: "Credit Card Grace Handling",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Approved",
    comment: "Approved after review of fee disclosure wording.",
    on: offsetDate(-76),
  },
  {
    policyId: "POL-101",
    policyName: "Early Stage Reminder Policy",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Approved",
    comment: "Clear, proportionate and consistent with conduct guidelines.",
    on: offsetDate(-41),
  },
  {
    policyId: "POL-099",
    policyName: "Settlement Offer Limits",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Changes requested",
    comment:
      "Add a maximum waiver per case and the approver level for exceptions.",
    on: offsetDate(-52),
  },
  {
    policyId: "POL-097",
    policyName: "Field Visit Eligibility",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Approved",
    comment: "Eligibility criteria are specific and auditable.",
    on: offsetDate(-88),
  },
  {
    policyId: "POL-095",
    policyName: "Weekend Contact Rules",
    author: "Rukhsana Ali",
    by: "Imran Saeed",
    decision: "Rejected",
    comment:
      "Weekend calls to salaried customers are not justified by the projected uplift.",
    on: offsetDate(-120),
  },
];
