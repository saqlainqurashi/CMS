"use client";
import { useState } from "react";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Drawer } from "@/components/workspace/drawer";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { Timeline } from "@/components/workspace/timeline";
import { shortDate } from "@/lib/demo/format";
import { policyById } from "@/lib/demo/policies";
import { approvalTrail, type TrailRow } from "./data";

const rows = approvalTrail();

const columns: Column<TrailRow>[] = [
  {
    key: "name",
    header: "POLICY",
    cell: (r) => (
      <div className="cell-stack">
        <strong>{r.name}</strong>
        <small className="mono">{r.id}</small>
      </div>
    ),
  },
  { key: "author", header: "AUTHOR", cell: (r) => r.author },
  { key: "approver", header: "APPROVER", cell: (r) => r.approver },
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
    cell: (r) => (r.decidedOn ? shortDate(r.decidedOn) : "—"),
  },
  {
    key: "mc",
    header: "MAKER–CHECKER",
    cell: (r) => (
      <Status
        value={r.makerChecker ? "Independent" : "Violation"}
        tone={r.makerChecker ? "green" : "red"}
      />
    ),
  },
  { key: "status", header: "STATUS", cell: (r) => <Status value={r.status} /> },
];

export function PoliciesPage() {
  const [id, setId] = useState<string | null>(null);
  const p = id ? policyById(id) : undefined;
  return (
    <>
      <PageHeader
        eyebrow="GOVERNANCE"
        title="Policy compliance & approval trails"
        description="Evidence that every active policy was authored, reviewed and approved by different people."
      />
      <KpiGrid>
        <Kpi label="Policies in scope" value={rows.length} icon="file" />
        <Kpi
          label="Independent approval"
          value={rows.filter((r) => r.makerChecker).length}
          tone="good"
          icon="check"
        />
        <Kpi
          label="Violations"
          value={rows.filter((r) => !r.makerChecker).length}
          tone={rows.some((r) => !r.makerChecker) ? "bad" : "good"}
        />
        <Kpi
          label="Awaiting approval"
          value={rows.filter((r) => r.status === "Pending approval").length}
          tone="warn"
        />
      </KpiGrid>
      <Panel
        title="Approval trail"
        description="Select a policy to see its full audit trail"
      >
        <ListTable
          label="Policy approval trail"
          rows={rows}
          columns={columns}
          rowKey={(r) => r.id}
          filters={[
            {
              id: "status",
              label: "Status",
              options: ["Active", "Pending approval", "Rejected"],
              match: (r, v) => r.status === v,
            },
          ]}
          onRowClick={(r) => setId(r.id)}
        />
      </Panel>
      <Drawer
        open={!!p}
        onOpenChange={(o) => !o && setId(null)}
        title={p?.name ?? ""}
        description={
          p ? `${p.id} · ${p.version} · authored by ${p.author}` : ""
        }
      >
        {p && (
          <Timeline
            items={[
              {
                id: "a",
                title: "Drafted",
                detail: `Authored by ${p.author}`,
                when: shortDate(p.updatedOn),
                tone: "info",
              },
              ...(p.submittedOn
                ? [
                    {
                      id: "s",
                      title: "Submitted for approval",
                      detail: `${p.changes.length} change(s) against the active version`,
                      when: shortDate(p.submittedOn),
                      tone: "info" as const,
                    },
                  ]
                : []),
              ...p.reviews.map((r, i) => ({
                id: `r${i}`,
                title: `${r.decision} by ${r.by}`,
                detail: r.comment,
                when: shortDate(r.on),
                tone: (r.decision === "Approved" ? "good" : "bad") as
                  "good" | "bad",
              })),
              ...(p.status === "Pending approval"
                ? [
                    {
                      id: "w",
                      title: "Awaiting independent review",
                      when: "Pending",
                      tone: "warn" as const,
                    },
                  ]
                : []),
            ]}
          />
        )}
      </Drawer>
    </>
  );
}
