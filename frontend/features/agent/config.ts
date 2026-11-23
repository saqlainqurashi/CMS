import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import {
  CURRENT_AGENT_ID,
  agentById,
  casesOf,
  teamById,
} from "@/lib/demo/portfolio";

const agent = agentById(CURRENT_AGENT_ID)!;

export const agentConfig: WorkspaceConfig = {
  base: "/agent",
  name: "Collection Agent",
  tagline: "My collection desk",
  icon: "briefcase",
  persona: {
    name: agent.name,
    title: `Collection Agent · ${teamById(agent.teamId)!.name}`,
  },
  scope: {
    label: teamById(agent.teamId)!.name,
    caption: `${casesOf(agent.id).length} assigned cases`,
  },
  nav: [
    {
      title: "MY WORK",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "cases", label: "My cases", icon: "briefcase" },
        { path: "tasks", label: "Tasks & follow-ups", icon: "tasks" },
        { path: "promises", label: "Promises to pay", icon: "handshake" },
      ],
    },
  ],
};
