import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { workspacesFor } from "@/lib/auth/home";

/**
 * "Access restricted" that helps: it names the workspaces this user CAN open instead of leaving them at a dead end.
 * Pure (no hooks), so it works in both server and client components.
 */
export function AccessRestricted({
  permissions,
  message = "Your verified session does not authorize this workspace.",
}: {
  permissions: readonly string[];
  message?: string;
}) {
  const options = workspacesFor(permissions);
  return (
    <div className="error-state">
      <ShieldCheck />
      <h1>Access restricted</h1>
      <p>{message}</p>
      {options.length > 0 ? (
        <>
          <p>Your role can open:</p>
          <div
            className="ws-actions"
            role="group"
            aria-label="Workspaces you can open"
          >
            {options.map((w, i) => (
              <Link
                key={w.key}
                href={w.href}
                className={`btn ${i === 0 ? "btn-primary" : "btn-outline"}`}
                title={w.description}
              >
                {w.name}
              </Link>
            ))}
          </div>
        </>
      ) : (
        <Link className="btn btn-outline" href="/workspaces">
          Choose a workspace
        </Link>
      )}
    </div>
  );
}
