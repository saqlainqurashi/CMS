import { describe, expect, it } from "vitest";
import { landingFor, workspacesFor } from "@/lib/auth/home";

/** Permission sets as IAM returns them for the seeded demo roles (GET /me/permissions). */
const AGENT = [
  "case.read_assigned",
  "case.update",
  "case.escalate",
  "case.interaction.create",
  "case.task.manage",
  "ptp.create",
  "ptp.read",
  "ptp.update",
];
const ROLES: Record<string, string[]> = {
  agent: AGENT,
  supervisor: [
    ...AGENT,
    "case.read_team",
    "case.assign",
    "report.view_team",
    "iam.team.read",
    "iam.access.request",
  ],
  manager: [
    "case.read_team",
    "case.read_portfolio",
    "case.assign",
    "report.view_team",
    "report.view_portfolio",
    "policy.read",
    "delinquency.read",
    "delinquency.read_portfolio",
    "iam.access.request",
  ],
  policyAdmin: [
    "policy.read",
    "policy.create",
    "policy.submit",
    "policy.view_audit",
  ],
  policyApprover: [
    "policy.read",
    "policy.approve",
    "policy.reject",
    "policy.activate",
    "policy.view_audit",
  ],
  sysadmin: [
    "iam.user.read",
    "iam.user.create",
    "iam.role.read",
    "iam.access.approve",
    "iam.audit.read",
    "iam.team.read",
  ],
  legal: [
    "recovery.read",
    "recovery.review",
    "case.read_assigned",
    "ptp.read",
    "communication.read",
  ],
  hardship: [
    "case.read_assigned",
    "case.update",
    "case.interaction.create",
    "case.task.manage",
    "ptp.read",
    "ptp.update",
  ],
  auditor: [
    "iam.audit.read",
    "iam.user.read",
    "policy.read",
    "policy.view_audit",
    "report.view_portfolio",
    "case.read_portfolio",
    "recovery.read",
    "delinquency.read",
    "delinquency.read_portfolio",
  ],
  executive: [
    "report.view_portfolio",
    "policy.read",
    "delinquency.read",
    "delinquency.read_portfolio",
  ],
};

describe("role-aware landing", () => {
  it("sends every role to the workspace its responsibilities fit (not always the admin console)", () => {
    expect(landingFor(ROLES.agent)).toBe("/collections");
    expect(landingFor(ROLES.supervisor)).toBe("/collections");
    expect(landingFor(ROLES.hardship)).toBe("/collections");
    expect(landingFor(ROLES.manager)).toBe("/collections");
    expect(landingFor(ROLES.auditor)).toBe("/collections");
    expect(landingFor(ROLES.executive)).toBe("/delinquency");
    expect(landingFor(ROLES.legal)).toBe("/recovery-review");
    expect(landingFor(ROLES.policyAdmin)).toBe("/policy-strategy");
    expect(landingFor(ROLES.policyApprover)).toBe("/policy-strategy");
    expect(landingFor(ROLES.sysadmin)).toBe("/admin/dashboard");
  });

  it("never sends a user somewhere they have no permission for", () => {
    for (const [role, perms] of Object.entries(ROLES)) {
      const target = landingFor(perms);
      expect(
        workspacesFor(perms).some((w) => w.href === target),
        `${role} -> ${target}`,
      ).toBe(true);
    }
  });

  it("falls back to the workspace launcher, never to a restricted page", () => {
    expect(landingFor([])).toBe("/workspaces");
    expect(landingFor(["communication.read"])).toBe("/workspaces");
    expect(workspacesFor([])).toEqual([]);
  });

  it("offers an audit-only or request-only user the admin page they can actually open", () => {
    expect(landingFor(["iam.audit.read"])).toBe("/admin/audit-logs");
    expect(landingFor(["iam.access.request"])).toBe("/admin/access-requests");
  });

  it("lists the workspaces a user may open, so a restricted page can point somewhere useful", () => {
    // a manager may also raise access requests (iam.access.request), which is the one admin page open to them
    expect(workspacesFor(ROLES.manager).map((w) => w.key)).toEqual([
      "collections",
      "delinquency",
      "policy-strategy",
      "admin",
    ]);
    expect(workspacesFor(ROLES.legal).map((w) => w.key)).toEqual([
      "collections",
      "recovery-review",
    ]);
    expect(workspacesFor(ROLES.sysadmin).map((w) => w.key)).toEqual(["admin"]);
  });

  it("is driven by permission codes only", () => {
    expect(
      landingFor(["case.read_assigned_but_not_really", "policy.read.all"]),
    ).toBe("/workspaces");
  });
});
