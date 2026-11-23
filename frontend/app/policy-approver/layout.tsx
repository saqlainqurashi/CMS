import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { policyApproverConfig } from "@/features/policy-approver/config";

export const metadata: Metadata = {
  title: { default: "Policy Approver", template: "%s · Policy Approver" },
};

export default function PolicyApproverLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <WorkspaceShell config={policyApproverConfig}>{children}</WorkspaceShell>
  );
}
