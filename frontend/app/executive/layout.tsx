import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { executiveConfig } from "@/features/executive/config";

export const metadata: Metadata = {
  title: {
    default: "Executive Portfolio",
    template: "%s · Executive Portfolio",
  },
};

export default function ExecutiveLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={executiveConfig}>{children}</WorkspaceShell>;
}
