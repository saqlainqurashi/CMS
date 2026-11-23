from __future__ import annotations

from enum import StrEnum


class CaseStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    ESCALATED = "ESCALATED"
    CLOSED = "CLOSED"


ACTIVE_STATUSES = (CaseStatus.OPEN, CaseStatus.IN_PROGRESS, CaseStatus.ESCALATED)


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


PRIORITY_RANK = {Priority.LOW: 1, Priority.MEDIUM: 2, Priority.HIGH: 3, Priority.CRITICAL: 4}


class OpeningSource(StrEnum):
    EVENT = "EVENT"
    SNAPSHOT = "SNAPSHOT"
    MANUAL = "MANUAL"
    REOPEN = "REOPEN"


class AssignmentType(StrEnum):
    AUTO_ROUTE = "AUTO_ROUTE"
    INITIAL = "INITIAL"
    MANUAL = "MANUAL"
    REASSIGN = "REASSIGN"
    UNASSIGN = "UNASSIGN"
    ESCALATION = "ESCALATION"


class Channel(StrEnum):
    CALL_OUTBOUND = "CALL_OUTBOUND"
    CALL_INBOUND = "CALL_INBOUND"
    SMS = "SMS"
    EMAIL = "EMAIL"
    FIELD_VISIT = "FIELD_VISIT"
    BRANCH_VISIT = "BRANCH_VISIT"
    LETTER = "LETTER"
    OTHER = "OTHER"


class ContactOutcome(StrEnum):
    CUSTOMER_CONTACTED = "CUSTOMER_CONTACTED"
    NO_ANSWER = "NO_ANSWER"
    WRONG_NUMBER = "WRONG_NUMBER"
    CALLBACK_REQUESTED = "CALLBACK_REQUESTED"
    PROMISE_OBTAINED = "PROMISE_OBTAINED"
    AMOUNT_DISPUTED = "AMOUNT_DISPUTED"
    HARDSHIP_REPORTED = "HARDSHIP_REPORTED"
    ESCALATION_REQUESTED = "ESCALATION_REQUESTED"
    REFUSED_TO_PAY = "REFUSED_TO_PAY"
    LEFT_MESSAGE = "LEFT_MESSAGE"


class PtpStatus(StrEnum):
    ACTIVE = "ACTIVE"
    KEPT = "KEPT"
    PARTIALLY_KEPT = "PARTIALLY_KEPT"
    BROKEN = "BROKEN"
    CANCELLED = "CANCELLED"


class TaskStatus(StrEnum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TaskType(StrEnum):
    CALL_BACK = "CALL_BACK"
    FOLLOW_UP = "FOLLOW_UP"
    FIELD_VISIT = "FIELD_VISIT"
    VERIFY_PAYMENT = "VERIFY_PAYMENT"
    DOCUMENT_REQUEST = "DOCUMENT_REQUEST"
    OTHER = "OTHER"


class EscalationDestination(StrEnum):
    COLLECTION_SUPERVISOR = "COLLECTION_SUPERVISOR"
    COLLECTION_MANAGER = "COLLECTION_MANAGER"
    RECOVERY_LEGAL = "RECOVERY_LEGAL"
    OTHER = "OTHER"


class RecoveryDecision(StrEnum):
    ACCEPT = "ACCEPT"  # the recovery officer takes the referral on (ESCALATED -> IN_PROGRESS)
    RETURN = "RETURN"  # sent back to the collections team queue (-> OPEN)


class ClosureReason(StrEnum):
    CURED = "CURED"
    NO_LONGER_ELIGIBLE = "NO_LONGER_ELIGIBLE"
    ACCOUNT_CLOSED = "ACCOUNT_CLOSED"
    RESTRUCTURED = "RESTRUCTURED"


class ActorType(StrEnum):
    USER = "USER"
    SYSTEM = "SYSTEM"
    SERVICE = "SERVICE"


class AuditOutcome(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILURE = "FAILURE"


class EventOutcome(StrEnum):
    APPLIED = "APPLIED"
    NO_ACTION = "NO_ACTION"
    SKIPPED_STALE = "SKIPPED_STALE"
    FAILED = "FAILED"


# Banking delinquency buckets (owned by the seeder / Delinquency system)
BUCKETS = ("CURRENT", "DPD_1_30", "DPD_31_60", "DPD_61_90", "DPD_90_PLUS")

# Permission codes (IAM catalog). The last four are added by this change; see data_seed/seed/identity.
class Perm:
    READ_ASSIGNED = "case.read_assigned"
    READ_TEAM = "case.read_team"
    READ_PORTFOLIO = "case.read_portfolio"
    CREATE = "case.create"
    UPDATE = "case.update"
    ASSIGN = "case.assign"
    ESCALATE = "case.escalate"
    CLOSE = "case.close"
    REOPEN = "case.reopen"
    INTERACTION_CREATE = "case.interaction.create"
    TASK_MANAGE = "case.task.manage"
    PTP_CREATE = "ptp.create"
    PTP_READ = "ptp.read"
    PTP_UPDATE = "ptp.update"
    RECOVERY_REVIEW = "recovery.review"
    READ_ANY = (READ_ASSIGNED, READ_TEAM, READ_PORTFOLIO)
