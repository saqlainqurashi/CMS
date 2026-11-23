"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Progress } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { initialPlans, type Plan, type PlanStatus } from "./data";

const rows = initialPlans();
const tone = (s: PlanStatus) =>
  s === "On track" || s === "Completed"
    ? "green"
    : s === "At risk"
      ? "amber"
      : "red";

const columns: Column<Plan>[] = [
  {
    key: "id",
    header: "PLAN",
    cell: (p) => <span className="mono">{p.id}</span>,
  },
  {
    key: "customer",
    header: "CUSTOMER",
    cell: (p) => {
      const c = caseById(p.caseId)!;
      return (
        <div className="cell-stack">
          <strong>{c.customer}</strong>
          <small className="mono">{c.accountNumber}</small>
        </div>
      );
    },
  },
  { key: "relief", header: "RELIEF", cell: (p) => p.relief },
  {
    key: "inst",
    header: "INSTALMENT",
    align: "right",
    cell: (p) => (
      <div className="cell-stack">
        <span className="ws-num">
          <strong>{pkr(p.newInstalment)}</strong>
        </span>
        <small className="ws-num">was {pkr(p.oldInstalment)}</small>
      </div>
    ),
  },
  {
    key: "progress",
    header: "PROGRESS",
    sort: (a, b) => a.paid / a.total - b.paid / b.total,
    cell: (p) => (
      <div
        style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 140 }}
      >
        <Progress
          value={p.paid}
          max={p.total}
          label={`${p.id} progress`}
          tone={
            p.status === "Defaulted"
              ? "bad"
              : p.status === "At risk"
                ? "warn"
                : "good"
          }
        />
        <span className="ws-num nowrap">
          {p.paid}/{p.total}
        </span>
      </div>
    ),
  },
  {
    key: "start",
    header: "STARTED",
    sort: (a, b) => a.startedOn.localeCompare(b.startedOn),
    cell: (p) => shortDate(p.startedOn),
  },
  {
    key: "status",
    header: "STATUS",
    cell: (p) => <Status value={p.status} tone={tone(p.status)} />,
  },
];

export function PlansPage() {
  return (
    <>
      <PageHeader
        eyebrow="HARDSHIP"
        title="Restructuring plans"
        description="Approved repayment plans and how each customer is keeping to them."
      />
      <KpiGrid>
        <Kpi label="Plans" value={rows.length} icon="transfer" />
        <Kpi
          label="On track"
          value={rows.filter((p) => p.status === "On track").length}
          tone="good"
        />
        <Kpi
          label="At risk"
          value={rows.filter((p) => p.status === "At risk").length}
          tone="warn"
        />
        <Kpi
          label="Defaulted"
          value={rows.filter((p) => p.status === "Defaulted").length}
          tone="bad"
        />
      </KpiGrid>
      <Panel title="All plans">
        <ListTable
          label="Restructuring plans"
          rows={rows}
          columns={columns}
          rowKey={(p) => p.id}
          searchText={(p) => `${p.id} ${caseById(p.caseId)?.customer}`}
          searchPlaceholder="Search plans…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: ["On track", "At risk", "Completed", "Defaulted"],
              match: (p, v) => p.status === v,
            },
          ]}
        />
      </Panel>
    </>
  );
}
