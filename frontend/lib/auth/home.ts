/**
 * Which workspace a signed-in user belongs in, derived from their IAM permission codes (never from the role name), in the
 * same order the mobile app uses: case workers, then dashboards, recovery, policy and administration. This only chooses
 * where to send people: every page and API call is still authorized again by IAM and the services.
 */
export type WorkspaceLink = {
  key: string;
  name: string;
  href: string;
  description: string;
};

const has = (perms: readonly string[], ...codes: string[]) =>
  codes.some((c) => perms.includes(c));

/** Every live workspace this user may open, most relevant first. */
export function workspacesFor(perms: readonly string[]): WorkspaceLink[] {
  const readsCases = has(
    perms,
    "case.read_assigned",
    "case.read_team",
    "case.read_portfolio",
  );
  const out: WorkspaceLink[] = [];
  if (has(perms, "platform.overview.read"))
    out.push({
      key: "superadmin",
      name: "Platform overview",
      href: "/superadmin",
      description:
        "Aggregated figures across identity, collections and delinquency",
    });
  if (has(perms, "platform.simulator.manage"))
    out.push({
      key: "cbs",
      name: "Core banking (CBS)",
      href: "/cbs",
      description:
        "Development/demo only: fictional upstream bank feeding the CMS through Kafka",
    });
  if (readsCases)
    out.push({
      key: "collections",
      name: "Collections",
      href: "/collections",
      description: "Cases, work queues, promises and follow-ups",
    });
  if (has(perms, "delinquency.read", "delinquency.read_portfolio"))
    out.push({
      key: "delinquency",
      name: "Delinquency",
      href: "/delinquency",
      description: "Overdue accounts, buckets and portfolio exposure",
    });
  if (has(perms, "recovery.read", "recovery.review"))
    out.push({
      key: "recovery-review",
      name: "Recovery review",
      href: "/recovery-review",
      description: "Recovery and legal referrals",
    });
  if (has(perms, "policy.read"))
    out.push({
      key: "policy-strategy",
      name: "Policy & Strategy",
      href: "/policy-strategy",
      description: "Governed collection policies and approvals",
    });
  if (has(perms, "iam.user.read"))
    out.push({
      key: "admin",
      name: "Administration",
      href: "/admin/dashboard",
      description: "Users, roles, access requests and audit",
    });
  else if (has(perms, "iam.audit.read"))
    out.push({
      key: "admin",
      name: "Audit log",
      href: "/admin/audit-logs",
      description: "IAM audit records",
    });
  else if (has(perms, "iam.access.request"))
    out.push({
      key: "admin",
      name: "Access requests",
      href: "/admin/access-requests",
      description: "Request and track access changes",
    });
  return out;
}

/** The page to open after sign-in (and at "/"). */
export function landingFor(perms: readonly string[]): string {
  if (has(perms, "platform.overview.read")) return "/superadmin";
  const workCases =
    has(perms, "case.read_assigned") &&
    has(perms, "case.interaction.create", "case.task.manage", "ptp.create");
  if (workCases) return "/collections";
  const teamCases = has(perms, "case.read_team", "case.read_portfolio");
  const caseInsights =
    teamCases && has(perms, "report.view_team", "report.view_portfolio");
  const portfolioInsights = has(perms, "delinquency.read_portfolio");
  if (caseInsights || portfolioInsights)
    return teamCases ? "/collections" : "/delinquency";
  if (has(perms, "recovery.read", "recovery.review")) return "/recovery-review";
  if (has(perms, "policy.read")) return "/policy-strategy";
  return workspacesFor(perms)[0]?.href ?? "/workspaces";
}
