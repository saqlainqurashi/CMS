import type { IconName } from "@/components/layout/icons";

export type WorkspaceEntry = {
  key: string;
  name: string;
  href: string;
  icon: IconName;
  description: string;
};

/** Every CMS role and its workspace route. Descriptions follow the product role definitions. */
export const workspaces: WorkspaceEntry[] = [
  {
    key: "delinquency",
    name: "Delinquency (live)",
    href: "/delinquency",
    icon: "pie",
    description:
      "Live overdue accounts, DPD, bucket and payment history, cures and portfolio aggregates. Requires IAM authorization.",
  },
  {
    key: "collections",
    name: "Collections (live)",
    href: "/collections",
    icon: "briefcase",
    description:
      "Live collection cases from the Collections Service: work queues, assignment, interactions, promises, tasks, escalation and closure. Needs a live IAM sign-in.",
  },
  {
    key: "policy-strategy",
    name: "Policy & Strategy (live)",
    href: "/policy-strategy",
    icon: "sliders",
    description:
      "Governed collection policies: versioned rules, simulation, independent maker-checker approval, activation and audit. Needs a live IAM sign-in with policy permissions.",
  },
  {
    key: "agent",
    name: "Collection Agent",
    href: "/agent",
    icon: "briefcase",
    description:
      "View assigned delinquent accounts, contact customers, record interactions, register PTP and schedule follow-ups.",
  },
  {
    key: "supervisor",
    name: "Collection Supervisor",
    href: "/supervisor",
    icon: "team",
    description:
      "Monitor team performance, review escalations, reassign cases and approve permitted exceptions.",
  },
  {
    key: "manager",
    name: "Collection Manager",
    href: "/manager",
    icon: "bars",
    description:
      "Manage collection operations, monitor overdue portfolios and review recovery performance.",
  },
  {
    key: "policy-admin",
    name: "Policy / Rules Administrator",
    href: "/policy-admin",
    icon: "sliders",
    description:
      "Create draft collection policies; configure DPD conditions, strategies, communication rules and escalation thresholds.",
  },
  {
    key: "policy-approver",
    name: "Policy Approver",
    href: "/policy-approver",
    icon: "fileCheck",
    description:
      "Independently review, approve or reject proposed policies before activation.",
  },
  {
    key: "recovery-review",
    name: "Recovery review (live)",
    href: "/recovery-review",
    icon: "gavel",
    description:
      "Live recovery and legal referrals from Collections: read the file, then accept the referral or return it to collections. Needs a live IAM sign-in.",
  },
  {
    key: "recovery",
    name: "Recovery / Legal Officer",
    href: "/recovery",
    icon: "gavel",
    description:
      "Review serious delinquency, manage recovery referrals, legal proceedings and collateral recovery.",
  },
  {
    key: "hardship",
    name: "Hardship / Restructuring Officer",
    href: "/hardship",
    icon: "hardship",
    description:
      "Review hardship requests, coordinate approved restructuring and track outcomes.",
  },
  {
    key: "compliance",
    name: "Compliance Officer / Auditor",
    href: "/compliance",
    icon: "scale",
    description:
      "Review collection activity, customer treatment, notices, policy compliance and approval trails.",
  },
  {
    key: "executive",
    name: "Portfolio / Business Executive",
    href: "/executive",
    icon: "trend",
    description:
      "View collection KPIs, recovery trends, delinquency distributions and management reports.",
  },
  {
    key: "admin",
    name: "System Administrator",
    href: "/admin/dashboard",
    icon: "shield",
    description:
      "Manage users, roles, permissions, organisational configuration and application settings.",
  },
];
