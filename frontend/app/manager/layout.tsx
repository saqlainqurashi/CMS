import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { managerConfig } from "@/features/manager/config";

export const metadata: Metadata = {
  title: { default: "Collection Manager", template: "%s · Collection Manager" },
};

export default function ManagerLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={managerConfig}>{children}</WorkspaceShell>;
}
