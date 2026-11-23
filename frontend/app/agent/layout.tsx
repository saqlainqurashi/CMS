import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { agentConfig } from "@/features/agent/config";

export const metadata: Metadata = {
  title: { default: "Collection Agent", template: "%s · Collection Agent" },
};

export default function AgentLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={agentConfig}>{children}</WorkspaceShell>;
}
