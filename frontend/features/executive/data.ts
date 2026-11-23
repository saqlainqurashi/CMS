import {
  bucketTotals,
  cases,
  BUCKETS,
  type Product,
} from "@/lib/demo/portfolio";

export const EXEC = {
  name: "Omar Rehman",
  title: "Head of Retail Collections",
};

/** The seeded sample is a fraction of the full book; executive figures are scaled by this factor. */
export const BOOK_SCALE = 31;

export const PRODUCTS: Product[] = [
  "Personal Loan",
  "Credit Card",
  "Asset Finance",
];

/** Overdue balance (PKR) by bucket and product, scaled to the full book. */
export function bucketProductMatrix() {
  return BUCKETS.map((bucket) => ({
    bucket,
    values: PRODUCTS.map((p) =>
      cases
        .filter((c) => c.bucket === bucket && c.product === p)
        .reduce((s, c) => s + c.overdue * BOOK_SCALE, 0),
    ),
  }));
}

export const cityTotals = () =>
  Object.entries(
    cases.reduce<Record<string, number>>(
      (m, c) => ((m[c.city] = (m[c.city] ?? 0) + c.overdue * BOOK_SCALE), m),
      {},
    ),
  )
    .map(([city, value]) => ({ city, value }))
    .sort((a, b) => b.value - a.value);

export const bucketBook = () =>
  bucketTotals().map((b) => ({
    ...b,
    overdue: b.overdue * BOOK_SCALE,
    count: b.count * BOOK_SCALE,
  }));

export const channelEffectiveness = [
  { label: "Call", value: 41 },
  { label: "SMS reminder", value: 27 },
  { label: "Email", value: 12 },
  { label: "Letter", value: 9 },
  { label: "Field visit", value: 34 },
];

export type Report = {
  id: string;
  name: string;
  description: string;
  cadence: string;
  formats: string[];
  lastRun: string;
};
export const reports: Report[] = [
  {
    id: "R-1",
    name: "Monthly collections pack",
    description: "Collections vs target by team, product and bucket.",
    cadence: "Monthly",
    formats: ["PDF", "XLSX"],
    lastRun: "2026-11-01",
  },
  {
    id: "R-2",
    name: "Delinquency movement",
    description: "Roll rates, cures and new delinquency by month.",
    cadence: "Monthly",
    formats: ["PDF", "XLSX"],
    lastRun: "2026-11-01",
  },
  {
    id: "R-3",
    name: "Recovery by product",
    description: "Recovery and cure rates for loans, cards and asset finance.",
    cadence: "Monthly",
    formats: ["PDF"],
    lastRun: "2026-11-01",
  },
  {
    id: "R-4",
    name: "Early warning indicators",
    description: "Accounts likely to roll into 30+ DPD next month.",
    cadence: "Weekly",
    formats: ["XLSX"],
    lastRun: "2026-11-03",
  },
  {
    id: "R-5",
    name: "Board summary",
    description: "One-page portfolio quality summary for the board.",
    cadence: "Quarterly",
    formats: ["PDF"],
    lastRun: "2026-10-01",
  },
];
