import { Suspense } from "react";
import Link from "next/link";
import { connection } from "next/server";
import { getSession } from "@/lib/auth/server";
import { can } from "@/lib/auth/policy";
import { AccessRestricted } from "@/components/auth/restricted";
import { backendConfigured } from "@/lib/gateway";
import { Providers } from "@/app/providers";

/** The live queue needs a real session and the real Collections Service; the parent supervisor layout supplies the shell. */
async function Authenticated({ children }: { children: React.ReactNode }) {
  await connection();
  const live = process.env.IAM_ADAPTER === "live";
  const session = live ? await getSession() : null;
  if (!live || !backendConfigured("collections") || !session)
    return (
      <div className="auth-screen">
        <h1>Sign in required</h1>
        <p>
          The incoming-case queue shows live Collections data and needs a
          verified IAM session (IAM_ADAPTER=live and a Collections URL).
        </p>
        {live && <Link href="/login">Sign in</Link>}
      </div>
    );
  if (!["case.read_team", "case.read_portfolio"].some((p) => can(session, p)))
    return (
      <AccessRestricted
        permissions={session.permissions}
        message="Your role does not include access to your team’s cases."
      />
    );
  return <Providers session={session}>{children}</Providers>;
}

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <p className="loading-state" role="status">
          Verifying IAM session…
        </p>
      }
    >
      <Authenticated>{children}</Authenticated>
    </Suspense>
  );
}
