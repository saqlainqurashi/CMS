"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { shortDate } from "@/lib/demo/format";
import { decisionHistory } from "@/lib/demo/policies";

type Row = (typeof decisionHistory)[number];

const columns: Column<Row>[] = [
  {
    key: "policy",
    header: "POLICY",
    sort: (a, b) => a.policyName.localeCompare(b.policyName),
    cell: (r) => (
      <div className="cell-stack">
        <strong>{r.policyName}</strong>
        <small className="mono">{r.policyId}</small>
      </div>
    ),
  },
  { key: "author", header: "AUTHOR", cell: (r) => r.author },
  {
    key: "decision",
    header: "DECISION",
    cell: (r) => (
      <Status
        value={r.decision}
        tone={
          r.decision === "Approved"
            ? "green"
            : r.decision === "Rejected"
              ? "red"
              : "amber"
        }
      />
    ),
  },
  {
    key: "on",
    header: "DECIDED",
    sort: (a, b) => a.on.localeCompare(b.on),
    cell: (r) => shortDate(r.on),
  },
  {
    key: "comment",
    header: "COMMENT",
    cell: (r) => <span className="ws-muted">{r.comment}</span>,
  },
];

export function HistoryPage() {
  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT REVIEW"
        title="Decision history"
        description="Your past approvals, rejections and change requests."
      />
      <Panel
        title="Decisions"
        description={`${decisionHistory.length} recorded`}
      >
        <ListTable
          label="Decision history"
          rows={decisionHistory}
          columns={columns}
          rowKey={(r) => `${r.policyId}-${r.on}`}
          searchText={(r) => `${r.policyName} ${r.policyId} ${r.comment}`}
          searchPlaceholder="Search decisions…"
          filters={[
            {
              id: "decision",
              label: "Decision",
              options: ["Approved", "Rejected", "Changes requested"],
              match: (r, v) => r.decision === v,
            },
          ]}
          initialSort={{ key: "on", dir: "desc" }}
        />
      </Panel>
    </>
  );
}
