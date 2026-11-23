import type {
  NavItem,
  WorkspaceConfig,
} from "@/components/layout/workspace-shell";
import type { Session } from "@/lib/api/types";

const ITEMS: (NavItem & { needs: string[] })[] = [
  { path: "", label: "Dashboard", icon: "dashboard", needs: ["policy.read"] },
  { path: "policies", label: "Policies", icon: "file", needs: ["policy.read"] },
  {
    path: "approvals",
    label: "Approvals",
    icon: "fileCheck",
    needs: ["policy.approve", "policy.reject"],
  },
  {
    path: "strategies",
    label: "Strategies",
    icon: "layers",
    needs: ["policy.create", "policy.update_draft"],
  },
  {
    path: "simulator",
    label: "Strategy simulator",
    icon: "flask",
    needs: ["policy.simulate"],
  },
  {
    path: "audit",
    label: "Audit & history",
    icon: "history",
    needs: ["policy.view_audit"],
  },
];

/** Navigation shows only what the verified IAM session may use; the persona is the real session, never a mock. */
export const policyStrategyConfig = (session: Session): WorkspaceConfig => ({
  base: "/policy-strategy",
  name: "Policy & Strategy",
  tagline: "Governed policies",
  dataMode: "live",
  icon: "sliders",
  persona: {
    name: session.name,
    title: session.role.replaceAll("_", " ").toLowerCase() || "Policy user",
  },
  scope: {
    label: "Maker-checker",
    caption: "Reviewer must differ from author",
  },
  nav: [
    {
      title: "POLICY GOVERNANCE",
      items: ITEMS.filter((i) =>
        i.needs.some((p) => session.permissions.includes(p)),
      ).map((i) => ({
        path: i.path,
        label: i.label,
        icon: i.icon,
      })),
    },
  ],
});
