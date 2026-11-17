"""Role -> permission mapping (additive: re-seeding never removes grants an administrator approved)."""
_AGENT = ["case.read_assigned", "case.update", "case.escalate", "case.close", "case.interaction.create", "case.task.manage",
          "ptp.create", "ptp.read", "ptp.update", "communication.read", "communication.create"]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "COLLECTION_AGENT": _AGENT,
    "COLLECTION_SUPERVISOR": _AGENT + ["case.read_team", "case.assign", "case.create", "case.reopen", "report.view_team",
                                        "iam.team.read", "iam.access.request"],
    "COLLECTION_MANAGER": ["case.read_team", "case.read_portfolio", "case.assign", "case.reopen", "report.view_team",
                           "report.view_portfolio", "ptp.read", "communication.read", "policy.read", "iam.team.read",
                           "iam.access.request"],
    "POLICY_ADMINISTRATOR": ["policy.read", "policy.create", "policy.update_draft", "policy.delete_draft",
                             "policy.simulate", "policy.submit", "policy.view_audit"],
    "POLICY_APPROVER": ["policy.read", "policy.approve", "policy.reject", "policy.activate", "policy.view_audit"],
    "SYSTEM_ADMINISTRATOR": [
        "iam.user.read", "iam.user.create", "iam.user.update", "iam.user.deactivate",
        "iam.role.read", "iam.role.create", "iam.role.update", "iam.permission.read", "iam.permission.assign",
        "iam.user_role.assign", "iam.user_role.revoke", "iam.team.read", "iam.team.manage",
        "iam.scope.read", "iam.scope.assign", "iam.access.request", "iam.access.approve", "iam.audit.read"],
    "RECOVERY_LEGAL_OFFICER": ["recovery.read", "recovery.review", "case.read_assigned", "ptp.read", "communication.read"],
    "HARDSHIP_OFFICER": ["case.read_assigned", "case.update", "case.interaction.create", "case.task.manage", "ptp.read", "ptp.update",
                         "communication.read",
                         "communication.create"],
    "COMPLIANCE_AUDITOR": ["iam.audit.read", "iam.user.read", "iam.role.read", "iam.permission.read", "iam.team.read",
                           "iam.scope.read", "policy.read", "policy.view_audit", "report.view_portfolio",
                           "case.read_portfolio", "recovery.read", "communication.read"],
    "PORTFOLIO_EXECUTIVE": ["report.view_portfolio", "policy.read"],
    # Platform owner: aggregate dashboards plus direct control of roles, permissions and role assignments.
    # The demo "core banking system" login (username cbs). Separate from SUPER_ADMIN on purpose.
    "CBS_OPERATOR": ["platform.simulator.manage"],
    "SUPER_ADMIN": ["platform.overview.read", "platform.seed.manage", "iam.user.read", "iam.role.read", "iam.team.read", "iam.audit.read",
                    "report.view_portfolio", "case.read_portfolio", "recovery.read", "policy.read",
                    # Controls roles, role permissions and role assignments directly (no second approver; IAM audits every change).
                    "iam.role.create", "iam.role.update", "iam.permission.read", "iam.permission.assign",
                    "iam.user.create", "iam.user.update", "iam.user.deactivate", "iam.user_role.assign", "iam.user_role.revoke"],
}

# Grants that earlier releases made and that re-seeding must now remove (seeding is otherwise additive).
REVOKED: dict[str, list[str]] = {"SUPER_ADMIN": ["platform.simulator.manage"]}  # the simulator moved to the separate CBS_OPERATOR login

# No business data or operational mutation permissions are added to SYSTEM_ADMINISTRATOR.
for _role in ("COLLECTION_MANAGER", "PORTFOLIO_EXECUTIVE", "COMPLIANCE_AUDITOR", "SUPER_ADMIN"):
    ROLE_PERMISSIONS[_role] += ["delinquency.read", "delinquency.read_portfolio"]
ROLE_PERMISSIONS["COMPLIANCE_AUDITOR"] += ["delinquency.audit.read"]

for _role in ("COLLECTION_AGENT", "COLLECTION_SUPERVISOR", "HARDSHIP_OFFICER"):
    ROLE_PERMISSIONS[_role] += ["communication.template.read", "communication.schedule", "communication.cancel", "communication.retry", "communication.report.read"]
ROLE_PERMISSIONS["COLLECTION_SUPERVISOR"] += ["communication.preferences.manage"]
for _role in ("COLLECTION_MANAGER", "COMPLIANCE_AUDITOR"):
    ROLE_PERMISSIONS[_role] += ["communication.template.read", "communication.report.read", "communication.audit.read"]
ROLE_PERMISSIONS["POLICY_ADMINISTRATOR"] += ["communication.template.read", "communication.template.manage"]
ROLE_PERMISSIONS["POLICY_APPROVER"] += ["communication.template.read", "communication.template.approve"]
