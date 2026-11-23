import type { Metadata } from "next";
import { Suspense } from "react";
import { connection } from "next/server";
import Link from "next/link";
import { getSession } from "@/lib/auth/server";
import { backendConfigured } from "@/lib/gateway";
import { Providers } from "@/app/providers";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { policyStrategyConfig } from "@/features/policy-strategy/config";

export const metadata: Metadata = {
  title: { default: "Policy & Strategy", template: "%s · Policy & Strategy" },
};

async function Authenticated({ children }: { children: React.ReactNode }) {
  await connection();
  const live = process.env.IAM_ADAPTER === "live";
  const session = live ? await getSession() : null;
  const configured = backendConfigured("policy-strategy");
  if (!live || !configured || !session)
    return (
      <main className="auth-screen">
        <h1>
          {live && configured
            ? "Sign in required"
            : "Policy & Strategy is not connected"}
        </h1>
        <p>
          {live && configured
            ? "This workspace manages live, governed policies and needs a verified IAM session."
            : "This workspace talks to the real Policy & Strategy Service. Set IAM_ADAPTER=live and GATEWAY_BASE_URL (or POLICY_STRATEGY_API_BASE_URL); it does not run on mock data."}
        </p>
        {live && <Link href="/login">Sign in</Link>}
      </main>
    );
  if (!session.permissions.includes("policy.read"))
    return (
      <main className="auth-screen">
        <h1>Access denied</h1>
        <p>
          Your role does not include permission to view collection policies.
        </p>
        <Link href="/workspaces">Back to workspaces</Link>
      </main>
    );
  return (
    <Providers session={session}>
      <WorkspaceShell config={policyStrategyConfig(session)}>
        {children}
      </WorkspaceShell>
    </Providers>
  );
}

export default function PolicyStrategyLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <Suspense
      fallback={
        <main className="loading-state" role="status">
          Verifying IAM session…
        </main>
      }
    >
      <Authenticated>{children}</Authenticated>
    </Suspense>
  );
}
