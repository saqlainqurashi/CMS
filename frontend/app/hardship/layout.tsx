import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { hardshipConfig } from "@/features/hardship/config";

export const metadata: Metadata = {
  title: {
    default: "Hardship / Restructuring",
    template: "%s · Hardship / Restructuring",
  },
};

export default function HardshipLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={hardshipConfig}>{children}</WorkspaceShell>;
}
