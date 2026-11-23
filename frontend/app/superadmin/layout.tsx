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
  title: { default: "Platform Overview", template: "%s · Platform Overview" },
};

const config: WorkspaceConfig = {
  base: "/superadmin",
  dataMode: "live",
  name: "Platform Overview",
  tagline: "Super administrator",
  icon: "shield",
  nav: [
    {
      title: "PLATFORM",
      items: [{ path: "", label: "Overview", icon: "dashboard" }],
    },
    {
      title: "OPERATIONS",
      items: [{ path: "data-seed", label: "Data seeding", icon: "file" }],
    },
    {
      title: "ACCESS",
      items: [
        { path: "access", label: "Roles & permissions", icon: "shield" },
        { path: "audit", label: "Audit log", icon: "history" },
      ],
    },
  ],
  persona: { name: "IAM authenticated", title: "Super administrator" },
  scope: {
    label: "Platform owner",
    caption: "Full control · all changes audited",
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
        <p>The platform overview requires a live, verified IAM session.</p>
        <Link href="/login">Sign in</Link>
      </main>
    );
  if (!session.permissions.includes("platform.overview.read"))
    return (
      <main className="auth-screen">
        <h1>Access denied</h1>
        <p>Your IAM role does not grant the platform overview.</p>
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
