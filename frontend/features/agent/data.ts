import {
  CURRENT_AGENT_ID,
  DEMO_TODAY,
  casesOf,
  promises,
  type CollectionCase,
  type PromiseToPay,
} from "@/lib/demo/portfolio";

export const myCases = (): CollectionCase[] => casesOf(CURRENT_AGENT_ID);

export const myPromises = (): PromiseToPay[] => {
  const ids = new Set(myCases().map((c) => c.id));
  return promises.filter((p) => ids.has(p.caseId));
};

/** Month-to-date targets for the demo persona (static). */
export const targets = {
  collected: 3_180_000,
  target: 4_500_000,
  contacts: 142,
  contactTarget: 200,
  ptpKeptRate: 71,
};

export type TaskType = "Call" | "SMS" | "Visit" | "Review";
export type Task = {
  id: string;
  caseId: string;
  customer: string;
  title: string;
  due: string;
  type: TaskType;
  done: boolean;
};

const typeOf = (action: string): TaskType =>
  action.includes("SMS")
    ? "SMS"
    : action.includes("visit")
      ? "Visit"
      : action.includes("Verify") || action.includes("Offer")
        ? "Review"
        : "Call";

/** Tasks derived from each case's next action, so the task list and the case queue always agree. */
export function initialTasks(): Task[] {
  return myCases().map((c, i) => ({
    id: `TASK-${i + 1}`,
    caseId: c.id,
    customer: c.customer,
    title: c.nextAction,
    due: c.nextActionDate,
    type: typeOf(c.nextAction),
    done: c.nextActionDate < DEMO_TODAY && i % 3 === 0,
  }));
}

export const PRIORITY_RANK = {
  Critical: 0,
  High: 1,
  Medium: 2,
  Low: 3,
} as const;
