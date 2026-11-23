import { DEMO_TODAY, offsetDate } from "./format";

/**
 * Shared fictional collections portfolio used by the agent, supervisor, manager,
 * recovery, hardship, compliance and executive workspaces so every screen tells the same story.
 * Everything is synthetic: names are invented, identifiers are `SYN-…`, contacts use reserved ranges.
 */

export type Product = "Personal Loan" | "Credit Card" | "Asset Finance";
export type Bucket = "1-30" | "31-60" | "61-90" | "90+";
export type CaseStatus =
  "New" | "Working" | "PTP active" | "Escalated" | "Legal referral";
export type Priority = "Critical" | "High" | "Medium" | "Low";

export type Team = {
  id: string;
  name: string;
  region: string;
  supervisorId: string;
};
export type Agent = {
  id: string;
  name: string;
  teamId: string;
  capacity: number;
};
export type Supervisor = { id: string; name: string; teamId: string };

export type CollectionCase = {
  id: string;
  accountNumber: string;
  customer: string;
  customerRef: string;
  city: string;
  phone: string;
  email: string;
  product: Product;
  dpd: number;
  bucket: Bucket;
  overdue: number;
  outstanding: number;
  installment: number;
  lastPayment: string;
  lastContact: string;
  status: CaseStatus;
  priority: Priority;
  agentId: string;
  teamId: string;
  nextAction: string;
  nextActionDate: string;
};

export const teams: Team[] = [
  {
    id: "T-LHR",
    name: "Lahore Early Stage",
    region: "Punjab",
    supervisorId: "S-01",
  },
  {
    id: "T-RWP",
    name: "Rawalpindi Mid Stage",
    region: "Punjab",
    supervisorId: "S-02",
  },
  {
    id: "T-FSD",
    name: "Faisalabad Late Stage",
    region: "Punjab",
    supervisorId: "S-03",
  },
];

export const supervisors: Supervisor[] = [
  { id: "S-01", name: "Sana Malik", teamId: "T-LHR" },
  { id: "S-02", name: "Bilal Qureshi", teamId: "T-RWP" },
  { id: "S-03", name: "Hina Rafiq", teamId: "T-FSD" },
];

export const agents: Agent[] = [
  { id: "A-01", name: "Ayesha Siddiqui", teamId: "T-LHR", capacity: 14 },
  { id: "A-02", name: "Usman Tariq", teamId: "T-LHR", capacity: 14 },
  { id: "A-03", name: "Mariam Anwar", teamId: "T-LHR", capacity: 12 },
  { id: "A-04", name: "Hamza Javed", teamId: "T-RWP", capacity: 12 },
  { id: "A-05", name: "Zainab Farooq", teamId: "T-RWP", capacity: 12 },
  { id: "A-06", name: "Danish Iqbal", teamId: "T-RWP", capacity: 10 },
  { id: "A-07", name: "Rabia Nawaz", teamId: "T-FSD", capacity: 10 },
  { id: "A-08", name: "Faisal Mehmood", teamId: "T-FSD", capacity: 10 },
  { id: "A-09", name: "Kiran Aslam", teamId: "T-FSD", capacity: 12 },
];

/** The logged-in persona used by the agent workspace. */
export const CURRENT_AGENT_ID = "A-01";

/* -------------------------------------------------------------------------- */

/** Small deterministic PRNG (mulberry32) so the demo data never changes between renders. */
function rng(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const first = [
  "Ali",
  "Sara",
  "Imran",
  "Nida",
  "Kamran",
  "Fatima",
  "Tahir",
  "Hira",
  "Naveed",
  "Amna",
  "Salman",
  "Mehwish",
  "Adeel",
  "Sidra",
  "Waqas",
  "Bushra",
  "Rehan",
  "Komal",
  "Shahid",
  "Iqra",
  "Junaid",
  "Saba",
  "Arslan",
  "Maha",
];
const last = [
  "Khan",
  "Ahmed",
  "Butt",
  "Chaudhry",
  "Sheikh",
  "Mirza",
  "Gill",
  "Cheema",
  "Rana",
  "Baig",
  "Dar",
  "Awan",
  "Lodhi",
  "Niazi",
  "Malik",
  "Hashmi",
];
const cities = [
  "Lahore",
  "Rawalpindi",
  "Faisalabad",
  "Multan",
  "Gujranwala",
  "Sialkot",
  "Bahawalpur",
  "Sargodha",
];
const products: Product[] = ["Personal Loan", "Credit Card", "Asset Finance"];

export function bucketOf(dpd: number): Bucket {
  return dpd <= 30 ? "1-30" : dpd <= 60 ? "31-60" : dpd <= 90 ? "61-90" : "90+";
}

/** Bucket quotas for the 108 demo cases: most delinquency is shallow, a thin tail is severe. */
const QUOTAS: [Bucket, number][] = [
  ["1-30", 54],
  ["31-60", 27],
  ["61-90", 16],
  ["90+", 11],
];
const RANGES: Record<Bucket, [number, number]> = {
  "1-30": [1, 30],
  "31-60": [31, 60],
  "61-90": [61, 90],
  "90+": [91, 240],
};

function build(): CollectionCase[] {
  const r = rng(42);
  const pick = <T>(list: readonly T[]) => list[Math.floor(r() * list.length)];
  const plan = QUOTAS.flatMap(([bucket, n]) => Array<Bucket>(n).fill(bucket));
  for (let k = plan.length - 1; k > 0; k--) {
    const j = Math.floor(r() * (k + 1));
    [plan[k], plan[j]] = [plan[j], plan[k]];
  }
  const out: CollectionCase[] = [];
  for (let i = 1; i <= plan.length; i++) {
    const [lo, hi] = RANGES[plan[i - 1]];
    const dpd = lo + Math.floor(r() * (hi - lo + 1));
    const product = pick(products);
    const installment =
      product === "Credit Card"
        ? 9_000 + Math.floor(r() * 41_000)
        : product === "Asset Finance"
          ? 6_500 + Math.floor(r() * 12_000)
          : 14_000 + Math.floor(r() * 56_000);
    const missed = Math.max(1, Math.ceil(dpd / 30));
    const overdue =
      Math.round((installment * missed * (0.8 + r() * 0.3)) / 100) * 100;
    const outstanding = Math.round((overdue * (3 + r() * 9)) / 1000) * 1000;
    const priority: Priority =
      dpd > 90 || overdue > 300_000
        ? "Critical"
        : dpd > 60
          ? "High"
          : dpd > 30
            ? "Medium"
            : "Low";
    const status: CaseStatus =
      dpd > 120 && r() < 0.5
        ? "Legal referral"
        : dpd > 75 && r() < 0.4
          ? "Escalated"
          : r() < 0.28
            ? "PTP active"
            : r() < 0.35
              ? "New"
              : "Working";
    const team = teams[i % 3];
    const teamAgents = agents.filter((a) => a.teamId === team.id);
    const agent = teamAgents[Math.floor(i / 3) % teamAgents.length]; // even round-robin within the team
    const name = `${pick(first)} ${pick(last)}`;
    const nextDays = Math.floor(r() * 6) - 1;
    out.push({
      id: `CASE-${String(1000 + i)}`,
      accountNumber:
        product === "Credit Card"
          ? `CARD-${String(i).padStart(6, "0")}`
          : product === "Asset Finance"
            ? `AST-${String(i).padStart(6, "0")}`
            : `LOAN-${String(i).padStart(6, "0")}`,
      customer: name,
      customerRef: `SYN-ID-${String(310000 + i * 7)}`,
      city: pick(cities),
      phone: `+92-000-${String(1000000 + i * 137).slice(-7)}`,
      email: `${name.toLowerCase().replace(" ", ".")}@example.invalid`,
      product,
      dpd,
      bucket: bucketOf(dpd),
      overdue,
      outstanding: Math.max(outstanding, overdue),
      installment,
      lastPayment: offsetDate(-(dpd + 2 + Math.floor(r() * 25))),
      lastContact: offsetDate(-Math.floor(r() * 9)),
      status,
      priority,
      agentId: agent.id,
      teamId: team.id,
      nextAction: pick([
        "Call customer",
        "Follow up on promise",
        "Send reminder SMS",
        "Verify employment",
        "Field visit request",
        "Offer settlement option",
      ]),
      nextActionDate: offsetDate(nextDays),
    });
  }
  return out;
}

export const cases: CollectionCase[] = build();

export const caseById = (id: string) => cases.find((c) => c.id === id);
export const agentById = (id: string) => agents.find((a) => a.id === id);
export const teamById = (id: string) => teams.find((t) => t.id === id);
export const casesOf = (agentId: string) =>
  cases.filter((c) => c.agentId === agentId);

export const BUCKETS: Bucket[] = ["1-30", "31-60", "61-90", "90+"];

export function bucketTotals(list: CollectionCase[] = cases) {
  return BUCKETS.map((bucket) => {
    const rows = list.filter((c) => c.bucket === bucket);
    return {
      bucket,
      count: rows.length,
      overdue: rows.reduce((s, c) => s + c.overdue, 0),
    };
  });
}

/* ------------------------------ case history ------------------------------ */

export type Interaction = {
  id: string;
  when: string;
  channel: "Call" | "SMS" | "Email" | "Field visit";
  outcome: string;
  note: string;
  by: string;
};

const outcomes = [
  [
    "Call",
    "Promise to pay",
    "Customer acknowledged the arrears and committed to a payment date.",
  ],
  ["Call", "No answer", "Two attempts, no answer. Voicemail not available."],
  [
    "SMS",
    "Delivered",
    "Payment reminder delivered with the account reference.",
  ],
  [
    "Call",
    "Dispute raised",
    "Customer disputes the late fee; asked to share supporting evidence.",
  ],
  [
    "Call",
    "Reached – callback",
    "Customer requested a callback after salary credit.",
  ],
  ["Email", "Sent", "Statement of arrears emailed to the registered address."],
  [
    "Field visit",
    "Address confirmed",
    "Residence confirmed; customer not present, notice left.",
  ],
] as const;

/** Deterministic interaction history for a case (3–5 entries, newest first). */
export function interactionsFor(id: string): Interaction[] {
  const c = caseById(id);
  if (!c) return [];
  const r = rng(Number(id.slice(-4)));
  const count = 3 + Math.floor(r() * 3);
  const agent = agentById(c.agentId)?.name ?? "Agent";
  return Array.from({ length: count }, (_, i) => {
    const [channel, outcome, note] =
      outcomes[Math.floor(r() * outcomes.length)];
    return {
      id: `${id}-I${i + 1}`,
      when: `${offsetDate(-(i * 3 + Math.floor(r() * 3)))}T${String(9 + Math.floor(r() * 8)).padStart(2, "0")}:${r() < 0.5 ? "10" : "40"}:00+05:00`,
      channel,
      outcome,
      note,
      by: agent,
    };
  });
}

/* ------------------------------ promises to pay --------------------------- */

export type PromiseStatus = "Open" | "Kept" | "Broken" | "Due today";
export type PromiseToPay = {
  id: string;
  caseId: string;
  amount: number;
  dueDate: string;
  status: PromiseStatus;
  createdOn: string;
};

function buildPromises(): PromiseToPay[] {
  const r = rng(7);
  return cases
    .filter((c) => c.status === "PTP active" || r() < 0.22)
    .map((c, i) => {
      const dueOffset = Math.floor(r() * 12) - 5;
      const status: PromiseStatus =
        dueOffset < -2
          ? r() < 0.55
            ? "Kept"
            : "Broken"
          : dueOffset === 0
            ? "Due today"
            : dueOffset < 0
              ? r() < 0.5
                ? "Kept"
                : "Broken"
              : "Open";
      return {
        id: `PTP-${String(500 + i)}`,
        caseId: c.id,
        amount: Math.round((c.overdue * (0.4 + r() * 0.6)) / 500) * 500,
        dueDate: offsetDate(dueOffset),
        status,
        createdOn: offsetDate(dueOffset - 7 - Math.floor(r() * 5)),
      };
    });
}

export const promises: PromiseToPay[] = buildPromises();

export { DEMO_TODAY };
