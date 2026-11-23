import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { AUDITOR } from "./data";

export const complianceConfig: WorkspaceConfig = {
  base: "/compliance",
  name: "Compliance & Audit",
  tagline: "Independent oversight",
  icon: "scale",
  persona: { name: AUDITOR.name, title: AUDITOR.title },
  scope: {
    label: "Read-only access",
    caption: "All regions · no business edits",
  },
  nav: [
    {
      title: "OVERSIGHT",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "activity", label: "Activity review", icon: "eye" },
        { path: "treatment", label: "Customer treatment", icon: "scroll" },
      ],
    },
    {
      title: "GOVERNANCE",
      items: [
        { path: "policies", label: "Policy compliance", icon: "fileCheck" },
        { path: "exceptions", label: "Exceptions register", icon: "flag" },
      ],
    },
  ],
};
