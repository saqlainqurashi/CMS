import type { WorkspaceConfig } from "@/components/layout/workspace-shell";
import { EXEC } from "./data";

export const executiveConfig: WorkspaceConfig = {
  base: "/executive",
  livePaths: ["/executive/delinquency"],
  name: "Executive Portfolio",
  tagline: "Management view",
  icon: "trend",
  persona: { name: EXEC.name, title: EXEC.title },
  scope: { label: "Read-only", caption: "Aggregated · no customer detail" },
  nav: [
    {
      title: "PORTFOLIO",
      items: [
        { path: "", label: "Overview", icon: "dashboard" },
        { path: "recovery", label: "Recovery trends", icon: "line" },
        { path: "delinquency", label: "Delinquency distribution", icon: "pie" },
      ],
    },
    {
      title: "REPORTING",
      items: [{ path: "reports", label: "Management reports", icon: "file" }],
    },
  ],
};
