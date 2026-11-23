import type { WorkspaceConfig } from "@/components/layout/workspace-shell";

export const policyAdminConfig: WorkspaceConfig = {
  base: "/policy-admin",
  name: "Policy Administrator",
  tagline: "Policy authoring",
  icon: "sliders",
  persona: { name: "Rukhsana Ali", title: "Policy / Rules Administrator" },
  scope: { label: "Author only", caption: "Cannot approve policies" },
  nav: [
    {
      title: "AUTHORING",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "policies", label: "Policies", icon: "file" },
        { path: "rules", label: "Rule library", icon: "book" },
      ],
    },
  ],
};
