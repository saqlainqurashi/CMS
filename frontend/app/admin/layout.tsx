import { Suspense } from "react";
import { connection } from "next/server";
import Link from "next/link";
import { getSession } from "@/lib/auth/server";
import { LogoMark } from "@/components/brand/logo";
import { Providers } from "@/app/providers";
import { AdminShell } from "@/components/layout/admin-shell";
async function AuthenticatedAdmin({ children }: { children: React.ReactNode }) {
  await connection();
  const session = await getSession();
  if (!session)
    return (
      <main className="auth-screen">
        <LogoMark size={56} />
        <h1>Sign in required</h1>
        <p>This workspace requires a verified IAM session.</p>
        <Link href={process.env.IAM_ADAPTER === "live" ? "/login" : "/"}>
          {process.env.IAM_ADAPTER === "live"
            ? "Sign in"
            : "Return to application"}
        </Link>
      </main>
    );
  return (
    <Providers session={session}>
      <AdminShell>{children}</AdminShell>
    </Providers>
  );
}

export default function AdminLayout({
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
      <AuthenticatedAdmin>{children}</AuthenticatedAdmin>
    </Suspense>
  );
}
