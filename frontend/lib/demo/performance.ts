/**
 * Shared fictional performance figures (PKR) used by the supervisor, manager and executive workspaces.
 * Static on purpose: the numbers are consistent across roles, not computed from the case sample.
 */

export type AgentPerformance = {
  collected: number;
  target: number;
  contactRate: number;
  ptpKeptRate: number;
  callsPerDay: number;
  cured: number;
};

export const agentPerformance: Record<string, AgentPerformance> = {
  "A-01": {
    collected: 3_180_000,
    target: 4_500_000,
    contactRate: 71,
    ptpKeptRate: 71,
    callsPerDay: 46,
    cured: 9,
  },
  "A-02": {
    collected: 4_020_000,
    target: 4_500_000,
    contactRate: 78,
    ptpKeptRate: 76,
    callsPerDay: 52,
    cured: 12,
  },
  "A-03": {
    collected: 2_460_000,
    target: 4_000_000,
    contactRate: 62,
    ptpKeptRate: 58,
    callsPerDay: 39,
    cured: 6,
  },
  "A-04": {
    collected: 3_540_000,
    target: 4_000_000,
    contactRate: 69,
    ptpKeptRate: 67,
    callsPerDay: 44,
    cured: 8,
  },
  "A-05": {
    collected: 3_910_000,
    target: 4_000_000,
    contactRate: 74,
    ptpKeptRate: 72,
    callsPerDay: 48,
    cured: 10,
  },
  "A-06": {
    collected: 2_980_000,
    target: 3_800_000,
    contactRate: 64,
    ptpKeptRate: 61,
    callsPerDay: 41,
    cured: 7,
  },
  "A-07": {
    collected: 3_300_000,
    target: 3_600_000,
    contactRate: 66,
    ptpKeptRate: 63,
    callsPerDay: 37,
    cured: 5,
  },
  "A-08": {
    collected: 2_750_000,
    target: 3_600_000,
    contactRate: 59,
    ptpKeptRate: 55,
    callsPerDay: 34,
    cured: 4,
  },
  "A-09": {
    collected: 3_050_000,
    target: 3_600_000,
    contactRate: 63,
    ptpKeptRate: 60,
    callsPerDay: 36,
    cured: 6,
  },
};

export const weekLabels = ["W40", "W41", "W42", "W43", "W44", "W45"];

/** Weekly collections per team (PKR). */
export const weeklyByTeam: Record<string, number[]> = {
  "T-LHR": [1_950_000, 2_120_000, 2_050_000, 2_380_000, 2_290_000, 2_540_000],
  "T-RWP": [1_720_000, 1_690_000, 1_910_000, 1_850_000, 2_040_000, 2_110_000],
  "T-FSD": [1_310_000, 1_420_000, 1_380_000, 1_560_000, 1_490_000, 1_640_000],
};

export const monthLabels = ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"];

/** Monthly recovery vs target for the whole portfolio (PKR). */
export const monthlyRecovery = {
  collected: [
    31_200_000, 33_900_000, 32_400_000, 35_800_000, 37_600_000, 36_100_000,
  ],
  target: [
    34_000_000, 34_000_000, 35_000_000, 35_000_000, 36_000_000, 38_000_000,
  ],
};

/** Share of the book that is delinquent / 90+, per month (%). */
export const monthlyDelinquency = {
  delinquentRate: [6.4, 6.1, 6.3, 5.9, 5.7, 5.6],
  dpd90Rate: [1.1, 1.2, 1.2, 1.1, 1.0, 0.9],
  cureRate: [21, 22, 20, 24, 25, 26],
};

/** Roll rates: % of accounts moving from the bucket on the left to the bucket on top next month. */
export const rollRates = [
  {
    from: "Current",
    to: { Current: 94.1, "1-30": 5.9, "31-60": 0, "61-90": 0, "90+": 0 },
  },
  {
    from: "1-30",
    to: { Current: 38.0, "1-30": 24.0, "31-60": 38.0, "61-90": 0, "90+": 0 },
  },
  {
    from: "31-60",
    to: { Current: 12.0, "1-30": 9.0, "31-60": 31.0, "61-90": 48.0, "90+": 0 },
  },
  {
    from: "61-90",
    to: { Current: 5.0, "1-30": 3.0, "31-60": 7.0, "61-90": 28.0, "90+": 57.0 },
  },
] as const;

export const productPerformance = [
  { product: "Personal Loan", recovery: 78, cure: 27, overdue: 612_000_000 },
  { product: "Credit Card", recovery: 71, cure: 31, overdue: 288_000_000 },
  { product: "Asset Finance", recovery: 82, cure: 24, overdue: 214_000_000 },
] as const;
