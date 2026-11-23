"use client";
import Link from "next/link";
import { useState } from "react";
import { PageHeader, QueryState } from "@/components/ui/shared";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { useGlobalHistory } from "@/lib/policy-strategy/hooks";
import type { HistoryEvent } from "@/lib/policy-strategy/types";
import { dayTime, label, shortId } from "./common";

const EVENTS = [
  "DRAFT_CREATED",
  "DRAFT_DELETED",
  "SUBMITTED",
  "APPROVED",
  "REJECTED",
  "ACTIVATED",
  "ROLLED_BACK",
  "RETIRED",
];

const columns: Column<HistoryEvent>[] = [
  {
    key: "when",
    header: "WHEN",
    sort: (a, b) => a.occurred_at.localeCompare(b.occurred_at),
    cell: (e) => dayTime(e.occurred_at),
  },
  {
    key: "policy",
    header: "POLICY",
    cell: (e) => (
      <Link
        className="ws-link-button"
        href={`/policy-strategy/policies/${e.policy_id}`}
      >
        {e.policy_code ?? shortId(e.policy_id)}
      </Link>
    ),
  },
  { key: "event", header: "EVENT", cell: (e) => label(e.event) },
  {
    key: "transition",
    header: "STATUS",
    cell: (e) => `${e.from_status ?? "—"} → ${e.to_status}`,
  },
  {
    key: "actor",
    header: "BY",
    cell: (e) => <span className="mono">{shortId(e.actor_id)}</span>,
  },
  { key: "comment", header: "COMMENT", cell: (e) => e.comment ?? "—" },
];

export function AuditPage() {
  const [event, setEvent] = useState("");
  const q = useGlobalHistory({ event, limit: 200 });
  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Audit & history"
        description="Policy creation, submissions, approvals, rejections, activations, rollbacks and version changes. The ledger is append-only."
      />
      <QueryState query={q}>
        <ListTable
          label="Policy history"
          rows={q.data?.items ?? []}
          columns={columns}
          rowKey={(e) => String(e.id)}
          searchText={(e) =>
            `${e.policy_code ?? ""} ${e.event} ${e.comment ?? ""}`
          }
          initialSort={{ key: "when", dir: "desc" }}
          toolbar={
            <select
              aria-label="Event filter"
              value={event}
              onChange={(e) => setEvent(e.target.value)}
            >
              <option value="">Event: All</option>
              {EVENTS.map((x) => (
                <option key={x} value={x}>
                  {label(x)}
                </option>
              ))}
            </select>
          }
        />
      </QueryState>
    </>
  );
}
