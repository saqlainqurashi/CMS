import { agentPerformance } from "@/lib/demo/performance";
import { agents, supervisors, teams } from "@/lib/demo/portfolio";

export type TeamSummary = {
  id: string;
  name: string;
  supervisor: string;
  agents: number;
  collected: number;
  target: number;
  attainment: number;
};

/** Per-team rollup of the shared agent performance figures. */
export function teamSummaries(): TeamSummary[] {
  return teams.map((t) => {
    const members = agents.filter((a) => a.teamId === t.id);
    const collected = members.reduce(
      (s, a) => s + agentPerformance[a.id].collected,
      0,
    );
    const target = members.reduce(
      (s, a) => s + agentPerformance[a.id].target,
      0,
    );
    return {
      id: t.id,
      name: t.name,
      supervisor: supervisors.find((s) => s.id === t.supervisorId)!.name,
      agents: members.length,
      collected,
      target,
      attainment: Math.round((collected / target) * 100),
    };
  });
}

export type Objective = {
  id: string;
  title: string;
  metric: string;
  current: number;
  target: number;
  unit: "%" | "PKR M" | "count";
  /** True when a lower figure is better (e.g. 90+ share). */
  lowerIsBetter?: boolean;
  owner: string;
  due: string;
};

export const initialObjectives: Objective[] = [
  {
    id: "OBJ-1",
    title: "Reduce 90+ DPD share of the delinquent book",
    metric: "90+ share",
    current: 11,
    target: 8,
    unit: "%",
    lowerIsBetter: true,
    owner: "All teams",
    due: "2026-12-31",
  },
  {
    id: "OBJ-2",
    title: "Raise promise-to-pay kept rate",
    metric: "PTP kept rate",
    current: 68,
    target: 75,
    unit: "%",
    owner: "Lahore Early Stage",
    due: "2026-12-15",
  },
  {
    id: "OBJ-3",
    title: "Collect against the November target",
    metric: "Collections MTD",
    current: 36.1,
    target: 38,
    unit: "PKR M",
    owner: "All teams",
    due: "2026-11-30",
  },
  {
    id: "OBJ-4",
    title: "Contact every 31–60 DPD customer within 3 days",
    metric: "Contact within SLA",
    current: 83,
    target: 95,
    unit: "%",
    owner: "Rawalpindi Mid Stage",
    due: "2026-12-31",
  },
];

/** Progress 0–100 toward an objective, accounting for direction. */
export function objectiveProgress(
  o: Objective,
  baseline = o.lowerIsBetter ? o.current * 1.4 : 0,
) {
  if (o.lowerIsBetter)
    return Math.max(
      0,
      Math.min(100, ((baseline - o.current) / (baseline - o.target)) * 100),
    );
  return Math.max(0, Math.min(100, (o.current / o.target) * 100));
}
