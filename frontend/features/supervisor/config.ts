import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { supervisor, team, teamCases } from "./data";

export const supervisorConfig: WorkspaceConfig = {
  base: "/supervisor",
  // The incoming-case queue is LIVE (real Collections API, IAM-scoped); every other supervisor screen is still demo data and says so.
  livePaths: ["/supervisor/queue"],
  name: "Collection Supervisor",
  tagline: "Team workspace",
  icon: "team",
  persona: { name: supervisor.name, title: `Supervisor · ${team.name}` },
  scope: { label: team.name, caption: `${teamCases.length} team cases` },
  nav: [
    {
      title: "TEAM",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "queue", label: "Incoming cases (live)", icon: "tasks" },
        { path: "workload", label: "Workload & assignment", icon: "users" },
        { path: "performance", label: "Team performance", icon: "bars" },
      ],
    },
    {
      title: "REVIEW",
      items: [
        { path: "escalations", label: "Escalations", icon: "alert" },
        { path: "approvals", label: "Exception approvals", icon: "fileCheck" },
      ],
    },
  ],
};
