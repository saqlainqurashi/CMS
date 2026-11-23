/** Formatting helpers for the fictional demo data. Pure and deterministic (fixed locale and time zone). */

/** The demo's "today". Fixed so server and client render identically (no hydration drift). */
export const DEMO_TODAY = "2026-11-08";

const pkrFull = new Intl.NumberFormat("en-PK", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-PK", {
  maximumFractionDigits: 1,
  notation: "compact",
});
const dateFmt = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  year: "numeric",
});
const dateTimeFmt = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

export const pkr = (value: number) => `PKR ${pkrFull.format(value)}`;
export const pkrCompact = (value: number) => `PKR ${compact.format(value)}`;
export const num = (value: number) => value.toLocaleString("en-PK");
export const pct = (value: number, digits = 1) => `${value.toFixed(digits)}%`;
export const shortDate = (iso: string) => dateFmt.format(new Date(iso));
export const shortDateTime = (iso: string) => dateTimeFmt.format(new Date(iso));

/** Days between an ISO date and the demo "today" (positive = in the past). */
export function daysAgo(iso: string) {
  return Math.round(
    (Date.parse(DEMO_TODAY) - Date.parse(iso.slice(0, 10))) / 86_400_000,
  );
}

/** Adds (or subtracts) days to the demo today and returns an ISO date. */
export function offsetDate(days: number, from = DEMO_TODAY) {
  return new Date(Date.parse(from) + days * 86_400_000)
    .toISOString()
    .slice(0, 10);
}
