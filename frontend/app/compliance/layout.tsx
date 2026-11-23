import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { complianceConfig } from "@/features/compliance/config";

export const metadata: Metadata = {
  title: { default: "Compliance & Audit", template: "%s · Compliance & Audit" },
};

export default function ComplianceLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={complianceConfig}>{children}</WorkspaceShell>;
}
