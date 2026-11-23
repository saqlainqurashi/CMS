import { Suspense, type ReactNode } from "react";
import Link from "next/link";
import { connection } from "next/server";
import { getSession } from "@/lib/auth/server";
import { Providers } from "@/app/providers";
import {
  WorkspaceShell,
  type WorkspaceConfig,
} from "@/components/layout/workspace-shell";
const config: WorkspaceConfig = {
  base: "/delinquency",
  dataMode: "live",
  name: "Delinquency",
  tagline: "Banking operations",
  icon: "briefcase",
  nav: [
    {
      title: "DELINQUENCY",
      items: [
        { path: "", label: "Dashboard", icon: "dashboard" },
        { path: "accounts", label: "Accounts", icon: "briefcase" },
        { path: "cures", label: "Cure history", icon: "history" },
      ],
    },
  ],
  persona: { name: "IAM authenticated", title: "Scope enforced by IAM" },
  scope: { label: "Banking data", caption: "Authorized portfolio" },
};
async function Authenticated({ children }: { children: ReactNode }) {
  await connection();
  const session =
    process.env.IAM_ADAPTER === "live" ? await getSession() : null;
  if (!session)
    return (
      <main className="auth-screen">
        <h1>Sign in required</h1>
        <p>Delinquency requires a live IAM connection and verified session.</p>
        <Link href="/login">Sign in</Link>
      </main>
    );
  if (
    !session.permissions.some((p) =>
      ["delinquency.read", "delinquency.read_portfolio"].includes(p),
    )
  )
    return (
      <main className="auth-screen">
        <h1>Access denied</h1>
        <p>Your IAM role does not grant delinquency access.</p>
      </main>
    );
  return (
    <Providers session={session}>
      <WorkspaceShell
        config={{
          ...config,
          persona: { name: session.name, title: session.role },
        }}
      >
        {children}
      </WorkspaceShell>
    </Providers>
  );
}
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<p role="status">Verifying IAM session…</p>}>
      <Authenticated>{children}</Authenticated>
    </Suspense>
  );
}
