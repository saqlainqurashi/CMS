import { offsetDate } from "@/lib/demo/format";
import { cases, type CollectionCase } from "@/lib/demo/portfolio";

export const OFFICER = {
  name: "Nadia Perveen",
  title: "Hardship / Restructuring Officer",
};

export type RequestStatus =
  "New" | "In review" | "More info needed" | "Approved" | "Declined";
export type Relief = "Reduce instalment" | "Extend tenor" | "Payment holiday";
export type HardshipRequest = {
  id: string;
  caseId: string;
  reason: string;
  relief: Relief;
  submittedOn: string;
  status: RequestStatus;
  monthlyIncome: number;
  monthlyExpenses: number;
  dependants: number;
  documents: { name: string; verified: boolean }[];
  statement: string;
};

const REASONS = [
  [
    "Job loss",
    "Employer closed the Lahore office in September; customer is seeking new work.",
  ],
  [
    "Medical emergency",
    "Hospitalisation of a family member; large out-of-pocket expenses.",
  ],
  ["Business slowdown", "Shop revenue fell by about 40% over three months."],
  ["Salary reduction", "Employer reduced salary by 25% from October."],
  [
    "Family emergency",
    "Primary earner passed away; spouse is now the only income.",
  ],
] as const;
const RELIEFS: Relief[] = [
  "Reduce instalment",
  "Extend tenor",
  "Payment holiday",
];

/** Only instalment-based accounts are restructured here (not revolving cards). */
export const eligibleCases = (): CollectionCase[] =>
  cases
    .filter((c) => c.product !== "Credit Card" && c.dpd > 20 && c.dpd <= 120)
    .slice(0, 9);

export function initialRequests(): HardshipRequest[] {
  return eligibleCases().map((c, i) => {
    const [reason, statement] = REASONS[i % REASONS.length];
    const income =
      Math.round((c.installment * (2.4 + (i % 4) * 0.5)) / 1000) * 1000;
    return {
      id: `HRD-${900 + i}`,
      caseId: c.id,
      reason,
      relief: RELIEFS[i % 3],
      submittedOn: offsetDate(-(1 + i * 2)),
      status: (
        [
          "New",
          "New",
          "In review",
          "In review",
          "More info needed",
          "Approved",
          "Declined",
          "New",
          "In review",
        ] as const
      )[i % 9],
      monthlyIncome: income,
      monthlyExpenses:
        Math.round((income * (0.52 + (i % 3) * 0.08)) / 1000) * 1000,
      dependants: 1 + (i % 4),
      documents: [
        { name: "CNIC copy (synthetic)", verified: true },
        {
          name: i % 2 ? "Termination letter" : "Medical bills",
          verified: i % 3 !== 0,
        },
        { name: "Bank statements (3 months)", verified: i % 4 !== 1 },
      ],
      statement,
    };
  });
}

/** Standard reducing-balance instalment. A zero rate degrades to straight-line. */
export function instalment(
  principal: number,
  annualRatePct: number,
  months: number,
) {
  if (months <= 0) return 0;
  const i = annualRatePct / 1200;
  if (i === 0) return Math.round(principal / months);
  return Math.round((principal * i) / (1 - (1 + i) ** -months));
}

export type PlanStatus = "On track" | "At risk" | "Completed" | "Defaulted";
export type Plan = {
  id: string;
  caseId: string;
  relief: Relief;
  oldInstalment: number;
  newInstalment: number;
  paid: number;
  total: number;
  startedOn: string;
  status: PlanStatus;
};
export function initialPlans(): Plan[] {
  return eligibleCases()
    .slice(0, 8)
    .map((c, i) => ({
      id: `PLN-${600 + i}`,
      caseId: c.id,
      relief: RELIEFS[(i + 1) % 3],
      oldInstalment: c.installment,
      newInstalment:
        Math.round((c.installment * (0.6 + (i % 3) * 0.08)) / 100) * 100,
      paid: [5, 3, 6, 2, 1, 4, 6, 2][i],
      total: [12, 18, 6, 24, 12, 12, 6, 18][i],
      startedOn: offsetDate(-(30 * [5, 3, 6, 2, 1, 4, 6, 2][i])),
      status: (
        [
          "On track",
          "On track",
          "Completed",
          "At risk",
          "On track",
          "At risk",
          "Completed",
          "Defaulted",
        ] as const
      )[i],
    }));
}
