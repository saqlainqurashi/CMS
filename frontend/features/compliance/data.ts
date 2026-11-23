import { offsetDate } from "@/lib/demo/format";
import {
  agentById,
  cases,
  interactionsFor,
  type CollectionCase,
} from "@/lib/demo/portfolio";
import { policies } from "@/lib/demo/policies";

export const AUDITOR = {
  name: "Maryam Zafar",
  title: "Compliance Officer / Auditor",
};

export type Flag =
  | "Outside permitted hours"
  | "Missing interaction note"
  | "Contact cap exceeded";
export type Activity = {
  id: string;
  when: string;
  actor: string;
  caseId: string;
  channel: string;
  outcome: string;
  note: string;
  flags: Flag[];
};

/** Interaction log derived from the shared case history, with deterministic compliance flags injected. */
export function initialActivity(): Activity[] {
  const rows: Activity[] = [];
  cases.slice(0, 26).forEach((c) => {
    interactionsFor(c.id).forEach((i) =>
      rows.push({
        id: i.id,
        when: i.when,
        actor: agentById(c.agentId)!.name,
        caseId: c.id,
        channel: i.channel,
        outcome: i.outcome,
        note: i.note,
        flags: [],
      }),
    );
  });
  rows.sort((a, b) => b.when.localeCompare(a.when));
  rows.forEach((r, i) => {
    if (i % 11 === 0) r.flags.push("Outside permitted hours");
    if (i % 13 === 0) {
      r.flags.push("Missing interaction note");
      r.note = "";
    }
    if (i % 17 === 0) r.flags.push("Contact cap exceeded");
  });
  return rows;
}

export type Notice = {
  id: string;
  caseId: string;
  type: string;
  channel: string;
  sentOn: string;
  delivered: boolean;
  template: string;
  issue?: string;
};
const NOTICE_TYPES: [string, string, string][] = [
  ["Reminder SMS", "SMS", "v4"],
  ["Statement of arrears", "Email", "v3"],
  ["Formal notice of default", "Letter", "v2"],
  ["Legal notice", "Letter", "v2"],
];
export function initialNotices(): Notice[] {
  return cases.slice(0, 18).map((c: CollectionCase, i) => {
    const [type, channel, template] = NOTICE_TYPES[i % 4];
    return {
      id: `NTC-${1200 + i}`,
      caseId: c.id,
      type,
      channel,
      sentOn: offsetDate(-(1 + i)),
      delivered: i % 7 !== 0,
      template: i % 9 === 0 ? "v1 (retired)" : template,
      issue:
        i % 9 === 0
          ? "Sent using a retired template"
          : i % 7 === 0
            ? "Delivery failed; no follow-up recorded"
            : undefined,
    };
  });
}

export type Complaint = {
  id: string;
  caseId: string;
  topic: string;
  openedOn: string;
  status: "Open" | "In review" | "Resolved";
  slaDays: number;
};
export function initialComplaints(): Complaint[] {
  const topics = [
    "Call frequency",
    "Incorrect late fee",
    "Rude behaviour",
    "Notice not received",
    "Privacy of disclosure",
  ];
  return cases.slice(2, 9).map((c, i) => ({
    id: `CMP-${300 + i}`,
    caseId: c.id,
    topic: topics[i % 5],
    openedOn: offsetDate(-(2 + i * 3)),
    status: (
      [
        "Open",
        "In review",
        "Resolved",
        "Open",
        "Resolved",
        "In review",
        "Open",
      ] as const
    )[i],
    slaDays: 15,
  }));
}

export const vulnerable = () =>
  cases
    .filter((c) => c.status === "Escalated" || c.dpd > 120)
    .slice(0, 6)
    .map((c, i) => ({
      caseId: c.id,
      indicator: [
        "Hardship request open",
        "Medical circumstances",
        "Bereavement",
        "Hardship request open",
        "Elderly customer",
        "Medical circumstances",
      ][i],
      handled: i % 3 !== 2,
    }));

export type TrailRow = {
  id: string;
  name: string;
  author: string;
  approver: string;
  decision: string;
  decidedOn: string;
  makerChecker: boolean;
  status: string;
};
export function approvalTrail(): TrailRow[] {
  return policies
    .filter(
      (p) =>
        p.status === "Active" ||
        p.status === "Rejected" ||
        p.status === "Pending approval",
    )
    .map((p) => {
      const r = p.reviews[0];
      return {
        id: p.id,
        name: p.name,
        author: p.author,
        approver: r?.by ?? "—",
        decision: r?.decision ?? "Awaiting review",
        decidedOn: r?.on ?? "",
        makerChecker: r ? r.by !== p.author : true,
        status: p.status,
      };
    });
}

export const complianceChecks = [
  { label: "Quiet hours respected", value: 98.4, target: 99 },
  { label: "Notice sent before legal referral", value: 100, target: 100 },
  { label: "Contact caps honoured", value: 97.1, target: 98 },
  { label: "Interaction notes recorded", value: 94.6, target: 98 },
  { label: "Approved templates used", value: 96.2, target: 99 },
  { label: "Complaints answered within SLA", value: 91.0, target: 95 },
];

export type ExceptionRow = {
  id: string;
  caseId: string;
  kind: string;
  amount: number;
  approver: string;
  limit: number;
  on: string;
  reason: string;
};
export function initialExceptions(): ExceptionRow[] {
  const kinds: [string, number, string][] = [
    ["Late fee waiver", 1_500, "Bank holiday posting delay"],
    ["Settlement discount", 42_000, "Hardship — one-time settlement"],
    ["Promise date extension", 0, "Salary delayed"],
    ["Late fee waiver", 3_000, "System error"],
    ["Settlement discount", 18_000, "Lump sum offer"],
    ["Contact pause", 0, "Customer hospitalised"],
    ["Settlement discount", 61_000, "Deceased customer's family"],
    ["Late fee waiver", 2_000, "Goodwill"],
  ];
  const approvers = ["Sana Malik", "Bilal Qureshi", "Hina Rafiq"];
  return kinds.map(([kind, amount, reason], i) => ({
    id: `EXC-${500 + i}`,
    caseId: cases[i * 3].id,
    kind,
    amount,
    approver: approvers[i % 3],
    limit: 25_000,
    on: offsetDate(-(1 + i * 2)),
    reason,
  }));
}
