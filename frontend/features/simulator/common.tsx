"use client";
import Link from "next/link";
import { Check, CircleDot, Circle, TriangleAlert } from "lucide-react";
import { Chip } from "@/features/collections/common";
import type { Flow } from "@/lib/simulator/api";

export const DEMO_BANNER =
  "Development / demo only. Fictional accounts and synthetic terms. This is the upstream bank (a stand-in for LMS/CBS), not the CMS.";

export function DemoBanner() {
  return (
    <div className="info-banner" role="note">
      {DEMO_BANNER}
    </div>
  );
}

export const STATUS_TONE: Record<string, string> = {
  PAID: "green",
  OVERDUE: "red",
  DUE: "amber",
  PARTIALLY_PAID: "amber",
  SCHEDULED: "gray",
  ACTIVE: "blue",
  INACTIVE: "gray",
  COMPLETED: "green",
  CURRENT: "green",
  POSTED: "green",
  PUBLISHED: "blue",
  DELINQUENCY_PROCESSED: "amber",
  COLLECTIONS_PROCESSED: "green",
  FAILED: "red",
  DEAD_LETTERED: "red",
};
export const SeededBadge = () => (
  <span
    className="badge badge-gray"
    title="Created by the data seeder. The simulator can show it but never change it."
  >
    Seeded · read-only
  </span>
);
export const StatusChip = ({ value }: { value: string }) => (
  <Chip value={value} tone={STATUS_TONE[value]} />
);

const STAGES = [
  "Committed",
  "Published to Kafka",
  "Delinquency processed",
  "Collections processed",
] as const;

/** Where a banking event really is, from backend-reported state only. Kafka accepting a message is NOT "processed". */
export function stageIndex(f: Flow): number {
  if (f.status === "COLLECTIONS_PROCESSED") return 3;
  if (f.status === "DELINQUENCY_PROCESSED") return 2;
  return 1; // PUBLISHED / FAILED / DEAD_LETTERED: broker accepted it, nothing downstream confirmed
}

export function FlowStages({ flow }: { flow: Flow }) {
  const reached = stageIndex(flow);
  const failed = flow.status === "FAILED" || flow.status === "DEAD_LETTERED";
  return (
    <ol className="flow-stages" aria-label={`Progress: ${flow.status}`}>
      {STAGES.map((name, i) => {
        const done = i <= reached && !(failed && i > 1);
        const current = failed && i === reached + 1;
        const Icon = current ? TriangleAlert : done ? Check : Circle;
        return (
          <li
            key={name}
            data-done={done}
            data-failed={current}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              marginRight: 12,
              fontSize: 12,
              color: current ? "#c62828" : done ? "#2e7d32" : "#8a909c",
            }}
          >
            <Icon size={13} aria-hidden /> {name}
          </li>
        );
      })}
    </ol>
  );
}

export function CaseLink({ id }: { id: string | null }) {
  return id ? (
    <Link className="ws-link-button" href={`/collections/cases/${id}`}>
      Open case
    </Link>
  ) : (
    <span className="ws-muted">—</span>
  );
}

export { CircleDot };
