import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { APPROVER, pendingPolicies } from "./data";

export const policyApproverConfig: WorkspaceConfig = {
  base: "/policy-approver",
  name: "Policy Approver",
  tagline: "Independent review",
  icon: "fileCheck",
  persona: { name: APPROVER, title: "Policy Approver" },
  scope: { label: "Reviewer only", caption: "Cannot author policies" },
  nav: [
    {
      title: "REVIEW",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        {
          path: "reviews",
          label: "Review queue",
          icon: "fileCheck",
          badge: pendingPolicies().length,
        },
        { path: "history", label: "Decision history", icon: "history" },
      ],
    },
  ],
};
