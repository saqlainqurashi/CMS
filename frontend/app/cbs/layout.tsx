import { Suspense, type ReactNode } from "react";
import Link from "next/link";
import type { Metadata } from "next";
import { connection } from "next/server";
import { getSession } from "@/lib/auth/server";
import { Providers } from "@/app/providers";
import {
  WorkspaceShell,
  type WorkspaceConfig,
} from "@/components/layout/workspace-shell";

export const metadata: Metadata = {
  title: { default: "Core Banking (CBS)", template: "%s · Core Banking (CBS)" },
};

/** Deliberately a different workspace from every CMS role: this is the UPSTREAM bank (LMS/CBS stand-in), development and demos only. */
const config: WorkspaceConfig = {
  base: "/cbs",
  dataMode: "live",
  name: "Core Banking (CBS)",
  tagline: "Upstream bank · demo only",
  icon: "flask",
  nav: [
    {
      title: "SIMULATED BANK",
      items: [
        { path: "", label: "Dashboard", icon: "dashboard" },
        { path: "customers", label: "Accounts", icon: "users" },
        { path: "accounts", label: "Loans & accounts", icon: "wallet" },
        { path: "products", label: "Product types", icon: "layers" },
      ],
    },
    {
      title: "INTEGRATION",
      items: [
        { path: "scenario", label: "End-to-end scenario", icon: "flag" },
        { path: "monitor", label: "Integration monitor", icon: "transfer" },
      ],
    },
  ],
  persona: { name: "IAM authenticated", title: "CBS operator" },
  scope: {
    label: "NOT the CMS",
    caption: "Fictional data · development only",
  },
};

async function Authenticated({ children }: { children: ReactNode }) {
  await connection();
  const session =
    process.env.IAM_ADAPTER === "live" ? await getSession() : null;
  if (!session)
    return (
      <main className="auth-screen">
        <h1>Sign in required</h1>
        <p>
          The core banking demo requires a live, verified IAM session. Sign in
          with the CBS operator account.
        </p>
        <Link href="/login">Sign in</Link>
      </main>
    );
  if (!session.permissions.includes("platform.simulator.manage"))
    return (
      <main className="auth-screen">
        <h1>Access denied</h1>
        <p>
          The core banking demo is limited to the CBS operator account
          (permission platform.simulator.manage).
        </p>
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
