import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { supervisorConfig } from "@/features/supervisor/config";

export const metadata: Metadata = {
  title: {
    default: "Collection Supervisor",
    template: "%s · Collection Supervisor",
  },
};

export default function SupervisorLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={supervisorConfig}>{children}</WorkspaceShell>;
}
