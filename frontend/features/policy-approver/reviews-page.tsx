"use client";
import { useRouter } from "next/navigation";
import { PageHeader, Panel } from "@/components/ui/shared";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { daysAgo, num, shortDate } from "@/lib/demo/format";
import type { Policy } from "@/lib/demo/policies";
import { isOwnPolicy, pendingPolicies } from "./data";

const rows = pendingPolicies();

const columns: Column<Policy>[] = [
  {
    key: "name",
    header: "POLICY",
    sort: (a, b) => a.name.localeCompare(b.name),
    cell: (p) => (
      <div className="cell-stack">
        <strong>{p.name}</strong>
        <small className="mono">
          {p.id} · {p.version}
        </small>
      </div>
    ),
  },
  {
    key: "author",
    header: "AUTHOR",
    cell: (p) => (
      <span>
        {p.author}
        {isOwnPolicy(p) && (
          <>
            {" "}
            <Status value="You" tone="gray" />
          </>
        )}
      </span>
    ),
  },
  {
    key: "submitted",
    header: "SUBMITTED",
    sort: (a, b) => (a.submittedOn ?? "").localeCompare(b.submittedOn ?? ""),
    cell: (p) =>
      `${shortDate(p.submittedOn!)} · ${daysAgo(p.submittedOn!)}d ago`,
  },
  { key: "risk", header: "RISK", cell: (p) => <Status value={p.risk} /> },
  {
    key: "changes",
    header: "CHANGES",
    sort: (a, b) => a.changes.length - b.changes.length,
    cell: (p) => p.changes.length,
  },
  {
    key: "cases",
    header: "CASES AFFECTED",
    align: "right",
    sort: (a, b) => a.impact.casesAffected - b.impact.casesAffected,
    cell: (p) => <span className="ws-num">{num(p.impact.casesAffected)}</span>,
  },
];

export function ReviewsPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT REVIEW"
        title="Review queue"
        description="Policies submitted for approval. Select one to review the changes and decide."
      />
      <Panel title="Awaiting review" description={`${rows.length} policies`}>
        <ListTable
          label="Policies awaiting review"
          rows={rows}
          columns={columns}
          rowKey={(p) => p.id}
          filters={[
            {
              id: "risk",
              label: "Risk",
              options: ["High", "Medium", "Low"],
              match: (p, v) => p.risk === v,
            },
          ]}
          searchText={(p) => `${p.name} ${p.id} ${p.author}`}
          searchPlaceholder="Search policies…"
          initialSort={{ key: "submitted", dir: "asc" }}
          onRowClick={(p) => router.push(`/policy-approver/reviews/${p.id}`)}
        />
      </Panel>
    </>
  );
}
