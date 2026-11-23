import type { WorkspaceConfig } from "@/components/layout/workspace-shell";

export const managerConfig: WorkspaceConfig = {
  base: "/manager",
  name: "Collection Manager",
  tagline: "Operations workspace",
  icon: "bars",
  persona: { name: "Tariq Hussain", title: "Collection Manager · Punjab" },
  scope: { label: "Punjab region", caption: "3 teams · 9 agents" },
  nav: [
    {
      title: "OPERATIONS",
      items: [
        { path: "", label: "Portfolio overview", icon: "dashboard" },
        { path: "portfolio", label: "Overdue portfolio", icon: "briefcase" },
        { path: "recovery", label: "Recovery performance", icon: "trend" },
      ],
    },
    {
      title: "MANAGEMENT",
      items: [
        { path: "teams", label: "Supervisors & teams", icon: "team" },
        { path: "objectives", label: "Operational objectives", icon: "target" },
      ],
    },
  ],
};
