import { Suspense, type ReactNode } from "react";
import { redirect } from "next/navigation";
import { connection } from "next/server";
import { getSession } from "@/lib/auth/server";
import { landingFor } from "@/lib/auth/home";

/** Sends each signed-in user to the workspace their permissions fit; everyone else to sign-in. */
async function Redirector(): Promise<ReactNode> {
  await connection();
  const session = await getSession();
  redirect(session ? landingFor(session.permissions) : "/login");
}

export default function Home() {
  return (
    <Suspense
      fallback={
        <main className="loading-state" role="status">
          Opening your workspace…
        </main>
      }
    >
      <Redirector />
    </Suspense>
  );
}
