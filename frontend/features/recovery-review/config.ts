import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import type { Session } from "@/lib/api/types";

/** Shell for the live Recovery review workspace; the persona is the verified IAM session (never a mock). */
export const recoveryReviewConfig = (session: Session): WorkspaceConfig => ({
  base: "/recovery-review",
  name: "Recovery review",
  tagline: "Live referrals",
  dataMode: "live",
  icon: "gavel",
  persona: {
    name: session.name,
    title:
      session.role.replaceAll("_", " ").toLowerCase() || "Recovery officer",
  },
  scope: { label: session.regions.join(", "), caption: "Scope from IAM" },
  nav: [
    {
      title: "RECOVERY & LEGAL",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "referrals", label: "Referrals", icon: "flag" },
      ],
    },
  ],
});
