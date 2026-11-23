import {
  agents,
  cases,
  supervisors,
  teamById,
  type CollectionCase,
} from "@/lib/demo/portfolio";
import { offsetDate } from "@/lib/demo/format";

/** The logged-in demo supervisor and their team. */
export const supervisor = supervisors[0];
export const team = teamById(supervisor.teamId)!;
export const teamAgents = agents.filter((a) => a.teamId === team.id);
export const teamCases: CollectionCase[] = cases.filter(
  (c) => c.teamId === team.id,
);

/** Supervisors may approve exceptions up to this amount; larger ones go to the manager. */
export const APPROVAL_LIMIT = 25_000;

export type EscalationType =
  | "Customer dispute"
  | "Hardship claim"
  | "Complaint"
  | "Cannot contact"
  | "Deep delinquency";
export type EscalationStatus =
  "Open" | "In review" | "Resolved" | "With manager";

export type Escalation = {
  id: string;
  caseId: string;
  type: EscalationType;
  raisedBy: string;
  raisedOn: string;
  note: string;
  status: EscalationStatus;
};

const types: EscalationType[] = [
  "Customer dispute",
  "Hardship claim",
  "Complaint",
  "Cannot contact",
  "Deep delinquency",
];
const notes: Record<EscalationType, string> = {
  "Customer dispute":
    "Customer disputes the late fee and requests a written breakdown.",
  "Hardship claim":
    "Customer reports job loss and asks for a revised repayment plan.",
  Complaint: "Customer complained about the frequency of calls this week.",
  "Cannot contact": "Seven attempts across three channels with no response.",
  "Deep delinquency":
    "Account passed 90 DPD; agent requests a recovery strategy review.",
};

export function initialEscalations(): Escalation[] {
  return teamCases
    .filter(
      (c) =>
        c.priority === "Critical" || c.status === "Escalated" || c.dpd > 75,
    )
    .slice(0, 8)
    .map((c, i) => {
      const type =
        c.dpd > 90 && i % 2 === 0
          ? "Deep delinquency"
          : types[i % types.length];
      return {
        id: `ESC-${200 + i}`,
        caseId: c.id,
        type,
        raisedBy: agents.find((a) => a.id === c.agentId)!.name,
        raisedOn: offsetDate(-(1 + i)),
        note: notes[type],
        status: i === 3 ? "In review" : i === 6 ? "Resolved" : "Open",
      };
    });
}

export type ExceptionKind =
  | "Waive late fee"
  | "Extend promise date"
  | "Reduce settlement"
  | "Pause contact";
export type ExceptionStatus = "Pending" | "Approved" | "Rejected";
export type ExceptionRequest = {
  id: string;
  caseId: string;
  kind: ExceptionKind;
  amount: number;
  reason: string;
  requestedBy: string;
  requestedOn: string;
  status: ExceptionStatus;
};

const kinds: [ExceptionKind, number, string][] = [
  [
    "Waive late fee",
    1_500,
    "Customer paid in full within 2 days of the due date after a bank holiday.",
  ],
  [
    "Extend promise date",
    0,
    "Salary credit delayed; customer asks to move the promise by 5 days.",
  ],
  [
    "Reduce settlement",
    42_000,
    "One-time settlement offer for a long-standing customer in hardship.",
  ],
  [
    "Pause contact",
    0,
    "Customer is hospitalised; family requested a 10-day pause.",
  ],
  [
    "Waive late fee",
    3_000,
    "System posted the payment a day late; fee should be reversed.",
  ],
  [
    "Reduce settlement",
    18_000,
    "Customer offers a lump sum if markup is partially waived.",
  ],
];

export function initialExceptions(): ExceptionRequest[] {
  return teamCases.slice(0, kinds.length).map((c, i) => ({
    id: `EXC-${300 + i}`,
    caseId: c.id,
    kind: kinds[i][0],
    amount: kinds[i][1],
    reason: kinds[i][2],
    requestedBy: agents.find((a) => a.id === c.agentId)!.name,
    requestedOn: offsetDate(-i),
    status: i === 4 ? "Approved" : i === 5 ? "Rejected" : "Pending",
  }));
}
