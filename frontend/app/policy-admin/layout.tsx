import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { policyAdminConfig } from "@/features/policy-admin/config";

export const metadata: Metadata = {
  title: {
    default: "Policy Administrator",
    template: "%s · Policy Administrator",
  },
};

export default function PolicyAdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <WorkspaceShell config={policyAdminConfig}>{children}</WorkspaceShell>;
}
