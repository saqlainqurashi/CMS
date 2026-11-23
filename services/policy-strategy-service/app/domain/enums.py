from __future__ import annotations

from enum import StrEnum


class PolicyCategory(StrEnum):
    ELIGIBILITY = "ELIGIBILITY"                      # collection eligibility
    DPD_SEGMENTATION = "DPD_SEGMENTATION"            # DPD-based segmentation
    CASE_PRIORITY = "CASE_PRIORITY"
    STRATEGY_SELECTION = "STRATEGY_SELECTION"        # collection strategy selection
    FOLLOW_UP = "FOLLOW_UP"                          # follow-up scheduling
    PTP_RULES = "PTP_RULES"
    ESCALATION = "ESCALATION"
    REASSIGNMENT = "REASSIGNMENT"
    HARDSHIP_REVIEW = "HARDSHIP_REVIEW"
    RESTRUCTURING_REFERRAL = "RESTRUCTURING_REFERRAL"
    RECOVERY_LEGAL_REFERRAL = "RECOVERY_LEGAL_REFERRAL"
    CLOSURE_REOPEN = "CLOSURE_REOPEN"
    CONTACT_RESTRICTION = "CONTACT_RESTRICTION"


class PolicyStatus(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Action(StrEnum):
    """Recommendations only. This service never executes any of them."""

    SEND_REMINDER = "SEND_REMINDER"
    AGENT_CALL = "AGENT_CALL"
    SCHEDULE_FOLLOW_UP = "SCHEDULE_FOLLOW_UP"
    STRUCTURED_CONTACT_PLAN = "STRUCTURED_CONTACT_PLAN"
    SUPERVISOR_REVIEW = "SUPERVISOR_REVIEW"
    ESCALATE = "ESCALATE"
    HARDSHIP_ASSESSMENT = "HARDSHIP_ASSESSMENT"
    RESTRUCTURING_REFERRAL = "RESTRUCTURING_REFERRAL"
    RECOVERY_LEGAL_REVIEW = "RECOVERY_LEGAL_REVIEW"
    REASSESS_PTP = "REASSESS_PTP"
    REASSIGN = "REASSIGN"
    CLOSURE_ASSESSMENT = "CLOSURE_ASSESSMENT"
    FIELD_VISIT = "FIELD_VISIT"
    NO_ACTION = "NO_ACTION"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class EscalationDestination(StrEnum):  # mirrors the Collections Service vocabulary
    COLLECTION_SUPERVISOR = "COLLECTION_SUPERVISOR"
    COLLECTION_MANAGER = "COLLECTION_MANAGER"
    RECOVERY_LEGAL = "RECOVERY_LEGAL"
    OTHER = "OTHER"


class PtpStatus(StrEnum):  # mirrors the Collections Service semantics
    ACTIVE = "ACTIVE"
    KEPT = "KEPT"
    PARTIALLY_KEPT = "PARTIALLY_KEPT"
    BROKEN = "BROKEN"
    CANCELLED = "CANCELLED"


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


BUCKETS = ("CURRENT", "DPD_1_30", "DPD_31_60", "DPD_61_90", "DPD_90_PLUS")


class DecisionStatus(StrEnum):
    DECIDED = "DECIDED"
    MANUAL_REVIEW = "MANUAL_REVIEW"            # a matched rule (or the safe default) requires a human
    INSUFFICIENT_FACTS = "INSUFFICIENT_FACTS"  # a rule that could change the outcome needs a fact that was not supplied
    AMBIGUOUS = "AMBIGUOUS"                    # equally ranked rules disagree
    NO_MATCH = "NO_MATCH"                      # no rule matched and the policy declares no fallback
    NO_ACTIVE_POLICY = "NO_ACTIVE_POLICY"


class ActorType(StrEnum):
    USER = "USER"
    SERVICE = "SERVICE"
    SYSTEM = "SYSTEM"


class AuditOutcome(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILURE = "FAILURE"


class Perm:
    """IAM permission codes (already present in the IAM catalog; none are invented here)."""

    READ = "policy.read"
    CREATE = "policy.create"
    UPDATE_DRAFT = "policy.update_draft"
    DELETE_DRAFT = "policy.delete_draft"
    SIMULATE = "policy.simulate"
    SUBMIT = "policy.submit"
    APPROVE = "policy.approve"
    REJECT = "policy.reject"
    ACTIVATE = "policy.activate"
    VIEW_AUDIT = "policy.view_audit"
