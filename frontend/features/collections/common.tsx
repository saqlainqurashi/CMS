import type { CaseStatus, Priority } from "@/lib/collections/types";

export const label = (value: string) =>
  value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (c) => c.toUpperCase());

const TONES: Record<string, string> = {
  OPEN: "blue",
  IN_PROGRESS: "blue",
  ESCALATED: "red",
  CLOSED: "gray",
  CRITICAL: "red",
  HIGH: "red",
  MEDIUM: "amber",
  LOW: "gray",
  ACTIVE: "blue",
  KEPT: "green",
  PARTIALLY_KEPT: "amber",
  BROKEN: "red",
  CANCELLED: "gray",
  PENDING: "amber",
  COMPLETED: "green",
};

export function Chip({
  value,
  tone,
}: {
  value: CaseStatus | Priority | string;
  tone?: string;
}) {
  return (
    <span className={`badge badge-${tone ?? TONES[value] ?? "gray"}`}>
      <span className="status-dot" aria-hidden />
      {label(value)}
    </span>
  );
}

export const CHANNELS = [
  "CALL_OUTBOUND",
  "CALL_INBOUND",
  "SMS",
  "EMAIL",
  "FIELD_VISIT",
  "BRANCH_VISIT",
  "LETTER",
  "OTHER",
] as const;
export const OUTCOMES = [
  "CUSTOMER_CONTACTED",
  "NO_ANSWER",
  "WRONG_NUMBER",
  "CALLBACK_REQUESTED",
  "PROMISE_OBTAINED",
  "AMOUNT_DISPUTED",
  "HARDSHIP_REPORTED",
  "ESCALATION_REQUESTED",
  "REFUSED_TO_PAY",
  "LEFT_MESSAGE",
] as const;
export const TASK_TYPES = [
  "FOLLOW_UP",
  "CALL_BACK",
  "FIELD_VISIT",
  "VERIFY_PAYMENT",
  "DOCUMENT_REQUEST",
  "OTHER",
] as const;
export const DESTINATIONS = [
  "COLLECTION_SUPERVISOR",
  "COLLECTION_MANAGER",
  "RECOVERY_LEGAL",
  "OTHER",
] as const;
export const CLOSURE_REASONS = [
  "CURED",
  "NO_LONGER_ELIGIBLE",
  "ACCOUNT_CLOSED",
  "RESTRUCTURED",
] as const;
export const BUCKETS = [
  "DPD_1_30",
  "DPD_31_60",
  "DPD_61_90",
  "DPD_90_PLUS",
] as const;
export const PRODUCTS = [
  "PERSONAL_LOAN",
  "CREDIT_CARD",
  "ASSET_FINANCING",
] as const;

export const money = (value: string | null, currency = "PKR") =>
  value === null
    ? "—"
    : `${currency} ${Number(value).toLocaleString("en-PK", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;

const fmt = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  year: "numeric",
});
const fmtTime = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
export const day = (iso: string | null) =>
  iso ? fmt.format(new Date(iso)) : "—";
export const dateTime = (iso: string | null) =>
  iso ? fmtTime.format(new Date(iso)) : "—";

/** `<input type="datetime-local">` value -> ISO string with the browser's offset. */
export const localToIso = (value: string | undefined) =>
  value ? new Date(value).toISOString() : undefined;
