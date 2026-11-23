import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import type { Session } from "@/lib/api/types";

/** Shell configuration for the live Collections workspace; the persona is the verified IAM session (never a mock). */
export const collectionsConfig = (session: Session): WorkspaceConfig => ({
  base: "/collections",
  name: "Collections",
  tagline: "Live cases",
  dataMode: "live",
  icon: "briefcase",
  persona: {
    name: session.name,
    title:
      session.role.replaceAll("_", " ").toLowerCase() || "Collections user",
  },
  scope: { label: session.regions.join(", "), caption: "Scope from IAM" },
  nav: [
    {
      title: "COLLECTIONS",
      items: [
        { path: "", label: "Dashboard", icon: "dashboard" },
        { path: "cases", label: "Case work queues", icon: "briefcase" },
        { path: "communications", label: "Communications", icon: "tasks" },
      ],
    },
  ],
});
