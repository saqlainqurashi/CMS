import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { recoveryConfig } from "@/features/recovery/config";

export const metadata: Metadata = {
  title: { default: "Recovery / Legal", template: "%s · Recovery / Legal" },
};

export default function RecoveryLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={recoveryConfig}>{children}</WorkspaceShell>;
}
