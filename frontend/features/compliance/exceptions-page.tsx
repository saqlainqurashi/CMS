"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { useFlash } from "@/components/workspace/use-flash";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { initialExceptions, type ExceptionRow } from "./data";

const rows = initialExceptions();
const over = (e: ExceptionRow) => e.amount > e.limit;

export function ExceptionsPage() {
  const { flash, node } = useFlash();
  const columns: Column<ExceptionRow>[] = [
    {
      key: "id",
      header: "REF",
      cell: (e) => <span className="mono">{e.id}</span>,
    },
    {
      key: "kind",
      header: "EXCEPTION",
      cell: (e) => (
        <div className="cell-stack">
          <strong>{e.kind}</strong>
          <small>{e.reason}</small>
        </div>
      ),
    },
    {
      key: "cust",
      header: "CUSTOMER",
      cell: (e) => {
        const c = caseById(e.caseId)!;
        return (
          <div className="cell-stack">
            <span>{c.customer}</span>
            <small className="mono">{c.accountNumber}</small>
          </div>
        );
      },
    },
    {
      key: "amount",
      header: "AMOUNT",
      align: "right",
      sort: (a, b) => a.amount - b.amount,
      cell: (e) => (
        <span className="ws-num">{e.amount ? pkr(e.amount) : "—"}</span>
      ),
    },
    { key: "approver", header: "APPROVED BY", cell: (e) => e.approver },
    {
      key: "on",
      header: "DATE",
      sort: (a, b) => a.on.localeCompare(b.on),
      cell: (e) => shortDate(e.on),
    },
    {
      key: "auth",
      header: "AUTHORITY",
      cell: (e) => (
        <Status
          value={over(e) ? "Above limit" : "Within limit"}
          tone={over(e) ? "red" : "green"}
        />
      ),
    },
    {
      key: "act",
      header: "",
      align: "right",
      cell: (e) =>
        over(e) ? (
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              flash(`Finding raised for ${e.id} (demo only — not saved).`)
            }
          >
            Raise finding
          </Button>
        ) : null,
    },
  ];
  return (
    <>
      <PageHeader
        eyebrow="GOVERNANCE"
        title="Exceptions register"
        description="Every approved exception to normal collection rules, checked against the approver's authority limit."
      />
      {node}
      <KpiGrid>
        <Kpi label="Exceptions" value={rows.length} icon="flag" />
        <Kpi
          label="Value waived"
          value={pkr(rows.reduce((s, e) => s + e.amount, 0))}
          icon="wallet"
          tone="warn"
        />
        <Kpi
          label="Above approver limit"
          value={rows.filter(over).length}
          tone={rows.some(over) ? "bad" : "good"}
          icon="alert"
        />
      </KpiGrid>
      <Panel
        title="Register"
        description="Approver authority limit: PKR 25,000 per exception"
      >
        <ListTable
          label="Exceptions register"
          rows={rows}
          columns={columns}
          rowKey={(e) => e.id}
          searchText={(e) =>
            `${e.id} ${e.kind} ${e.approver} ${caseById(e.caseId)?.customer}`
          }
          searchPlaceholder="Search exceptions…"
          filters={[
            {
              id: "kind",
              label: "Type",
              options: [
                "Late fee waiver",
                "Settlement discount",
                "Promise date extension",
                "Contact pause",
              ],
              match: (e, v) => e.kind === v,
            },
            {
              id: "auth",
              label: "Authority",
              options: ["Above limit", "Within limit"],
              match: (e, v) => over(e) === (v === "Above limit"),
            },
          ]}
          initialSort={{ key: "on", dir: "desc" }}
        />
      </Panel>
    </>
  );
}
