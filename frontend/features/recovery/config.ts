import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { OFFICER } from "./data";

export const recoveryConfig: WorkspaceConfig = {
  base: "/recovery",
  name: "Recovery / Legal",
  tagline: "Serious delinquency",
  icon: "gavel",
  persona: { name: OFFICER.name, title: OFFICER.title },
  scope: { label: "Punjab region", caption: "Authorized referrals only" },
  nav: [
    {
      title: "RECOVERY",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "referrals", label: "Referral queue", icon: "flag" },
        { path: "legal", label: "Legal proceedings", icon: "gavel" },
        { path: "collateral", label: "Collateral recovery", icon: "car" },
        { path: "agencies", label: "Recovery agencies", icon: "building" },
      ],
    },
  ],
};
