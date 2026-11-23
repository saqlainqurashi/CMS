import { offsetDate } from "@/lib/demo/format";
import { cases, type CollectionCase } from "@/lib/demo/portfolio";

export const OFFICER = {
  name: "Farhan Qadir",
  title: "Recovery / Legal Officer",
};

export type ReferralStatus =
  "New" | "Under review" | "Authorized" | "Declined" | "Returned";
export type Route =
  "Legal notice" | "Recovery agency" | "Collateral review" | "Write-off review";
export type Referral = {
  id: string;
  caseId: string;
  referredBy: string;
  referredOn: string;
  reason: string;
  recommended: Route;
  status: ReferralStatus;
};

const REASONS = [
  "90+ DPD with no contact",
  "Repeated broken promises",
  "Suspected asset disposal",
  "Customer disputes the debt",
  "Customer untraceable",
];
const ROUTES: Route[] = [
  "Legal notice",
  "Recovery agency",
  "Collateral review",
  "Legal notice",
  "Write-off review",
];
const REFERRERS = ["Sana Malik", "Bilal Qureshi", "Hina Rafiq"];

/** Serious delinquency: accounts more than 90 days past due, worst first. */
export const seriousCases = (): CollectionCase[] =>
  cases.filter((c) => c.dpd > 90).sort((a, b) => b.dpd - a.dpd);

export function initialReferrals(): Referral[] {
  return seriousCases().map((c, i) => ({
    id: `REF-${400 + i}`,
    caseId: c.id,
    referredBy: REFERRERS[i % 3],
    referredOn: offsetDate(-(2 + i * 2)),
    reason: REASONS[i % REASONS.length],
    recommended:
      c.product === "Asset Finance"
        ? "Collateral review"
        : ROUTES[i % ROUTES.length],
    status:
      i < 5
        ? "New"
        : i < 7
          ? "Under review"
          : i < 9
            ? "Authorized"
            : "Returned",
  }));
}

export const STAGES = [
  "Notice sent",
  "Response period",
  "Filed",
  "Hearing",
  "Judgment",
  "Execution",
];
export type LegalMatter = {
  id: string;
  caseId: string;
  stage: number;
  counsel: string;
  forum: string;
  nextDate: string;
  nextStep: string;
  claimed: number;
};
const FIRMS = [
  "Hashmi & Partners",
  "Cheema Legal Associates",
  "Rana Law Chambers",
];
export function initialMatters(): LegalMatter[] {
  return seriousCases()
    .slice(0, 6)
    .map((c, i) => ({
      id: `LEG-${700 + i}`,
      caseId: c.id,
      stage: [0, 1, 2, 3, 3, 4][i],
      counsel: FIRMS[i % 3],
      forum: i % 2 ? "Banking Court, Rawalpindi" : "Banking Court, Lahore",
      nextDate: offsetDate(4 + i * 5),
      nextStep: [
        "Await customer response",
        "Review customer reply",
        "First hearing date",
        "Evidence submission",
        "Arguments",
        "Execution petition",
      ][i],
      claimed: c.outstanding,
    }));
}

export type CollateralStatus =
  | "Under review"
  | "Repossession authorized"
  | "Repossessed"
  | "Sold"
  | "Released";
export type Collateral = {
  id: string;
  caseId: string;
  asset: string;
  registration: string;
  estimatedValue: number;
  status: CollateralStatus;
};
const ASSETS = [
  "Honda CD 70 motorcycle",
  "Suzuki GD 110 motorcycle",
  "Electric scooty (Yadea)",
  "Honda CG 125 motorcycle",
  "Unique 70cc motorcycle",
];
export function initialCollateral(): Collateral[] {
  return cases
    .filter((c) => c.product === "Asset Finance" && c.dpd > 45)
    .sort((a, b) => b.dpd - a.dpd)
    .map((c, i) => ({
      id: `COL-${800 + i}`,
      caseId: c.id,
      asset: ASSETS[i % ASSETS.length],
      registration: `SYN-REG-${String(2100 + i * 13)}`,
      estimatedValue:
        Math.round((c.outstanding * (0.7 + (i % 4) * 0.1)) / 1000) * 1000,
      status: (
        [
          "Under review",
          "Repossession authorized",
          "Under review",
          "Repossessed",
          "Under review",
          "Sold",
        ] as const
      )[i % 6],
    }));
}

export type Agency = {
  id: string;
  name: string;
  allocated: number;
  recovered: number;
  feePct: number;
  slaDays: number;
  status: "Active" | "Under review" | "Suspended";
};
export const agencies: Agency[] = [
  {
    id: "AG-1",
    name: "Meridian Recovery Services",
    allocated: 64,
    recovered: 22.4,
    feePct: 8,
    slaDays: 45,
    status: "Active",
  },
  {
    id: "AG-2",
    name: "Crescent Collections Ltd",
    allocated: 48,
    recovered: 14.1,
    feePct: 9,
    slaDays: 45,
    status: "Active",
  },
  {
    id: "AG-3",
    name: "Indus Field Recovery",
    allocated: 31,
    recovered: 7.6,
    feePct: 10,
    slaDays: 60,
    status: "Under review",
  },
  {
    id: "AG-4",
    name: "Northgate Agency",
    allocated: 12,
    recovered: 1.2,
    feePct: 10,
    slaDays: 60,
    status: "Suspended",
  },
];
