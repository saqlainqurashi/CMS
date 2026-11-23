import type { Metadata } from "next";
import { Suspense } from "react";
import { connection } from "next/server";
import Link from "next/link";
import { getSession } from "@/lib/auth/server";
import { can } from "@/lib/auth/policy";
import { backendConfigured } from "@/lib/gateway";
import { Providers } from "@/app/providers";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { AccessRestricted } from "@/components/auth/restricted";
import { recoveryReviewConfig } from "@/features/recovery-review/config";

export const metadata: Metadata = {
  title: { default: "Recovery review", template: "%s · Recovery review" },
};

async function Authenticated({ children }: { children: React.ReactNode }) {
  await connection();
  const live = process.env.IAM_ADAPTER === "live";
  const session = live ? await getSession() : null;
  if (!live || !backendConfigured("collections") || !session)
    return (
      <main className="auth-screen">
        <h1>
          {live && backendConfigured("collections")
            ? "Sign in required"
            : "Recovery review is not connected"}
        </h1>
        <p>
          {live && backendConfigured("collections")
            ? "This workspace shows live recovery referrals and needs a verified IAM session."
            : "This workspace talks to the real Collections Service. Set IAM_ADAPTER=live and GATEWAY_BASE_URL (or the per-service URLs; see frontend/README.md); it does not run on mock data."}
        </p>
        {live && <Link href="/login">Sign in</Link>}
      </main>
    );
  if (!can(session, "recovery.read") && !can(session, "recovery.review"))
    return (
      <main className="auth-screen">
        <AccessRestricted
          permissions={session.permissions}
          message="Your role does not include recovery / legal review."
        />
      </main>
    );
  return (
    <Providers session={session}>
      <WorkspaceShell config={recoveryReviewConfig(session)}>
        {children}
      </WorkspaceShell>
    </Providers>
  );
}

export default function RecoveryReviewLayout({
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
