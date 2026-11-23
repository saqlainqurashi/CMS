import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { OFFICER } from "./data";

export const hardshipConfig: WorkspaceConfig = {
  base: "/hardship",
  name: "Hardship / Restructuring",
  tagline: "Customer relief",
  icon: "hardship",
  persona: { name: OFFICER.name, title: OFFICER.title },
  scope: { label: "Punjab region", caption: "Instalment-based accounts" },
  nav: [
    {
      title: "HARDSHIP",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "requests", label: "Hardship requests", icon: "clipboard" },
        { path: "plans", label: "Restructuring plans", icon: "transfer" },
        { path: "outcomes", label: "Outcomes", icon: "trend" },
      ],
    },
  ],
};
