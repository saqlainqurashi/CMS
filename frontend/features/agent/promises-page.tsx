"use client";
import { useState } from "react";
import Link from "next/link";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { pkr, shortDate } from "@/lib/demo/format";
import {
  caseById,
  type PromiseStatus,
  type PromiseToPay,
} from "@/lib/demo/portfolio";
import { myPromises } from "./data";

export function PromisesPage() {
  const [items, setItems] = useState<PromiseToPay[]>(myPromises);
  const mark = (id: string, status: PromiseStatus) =>
    setItems((l) => l.map((p) => (p.id === id ? { ...p, status } : p)));
  const decided = items.filter(
    (p) => p.status === "Kept" || p.status === "Broken",
  );
  const keptRate = decided.length
    ? Math.round(
        (decided.filter((p) => p.status === "Kept").length / decided.length) *
          100,
      )
    : 0;

  const columns: Column<PromiseToPay>[] = [
    {
      key: "customer",
      header: "CUSTOMER",
      cell: (p) => {
        const c = caseById(p.caseId)!;
        return (
          <div className="cell-stack">
            <Link className="ws-link-button" href={`/agent/cases/${c.id}`}>
              {c.customer}
            </Link>
            <small className="mono">{c.accountNumber}</small>
          </div>
        );
      },
    },
    {
      key: "amount",
      header: "PROMISED",
      align: "right",
      sort: (a, b) => a.amount - b.amount,
      cell: (p) => <span className="ws-num">{pkr(p.amount)}</span>,
    },
    {
      key: "due",
      header: "DUE DATE",
      sort: (a, b) => a.dueDate.localeCompare(b.dueDate),
      cell: (p) => shortDate(p.dueDate),
    },
    {
      key: "created",
      header: "REGISTERED",
      cell: (p) => shortDate(p.createdOn),
    },
    {
      key: "status",
      header: "STATUS",
      cell: (p) => <Status value={p.status} />,
    },
    {
      key: "action",
      header: "",
      align: "right",
      cell: (p) =>
        p.status === "Open" || p.status === "Due today" ? (
          <span className="ws-actions" style={{ justifyContent: "flex-end" }}>
            <Button
              size="sm"
              variant="outline"
              onClick={() => mark(p.id, "Kept")}
            >
              Mark kept
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => mark(p.id, "Broken")}
            >
              Mark broken
            </Button>
          </span>
        ) : null,
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="MY COLLECTION DESK"
        title="Promises to pay"
        description="Customer commitments on your cases. Update the outcome once the due date passes."
      />
      <KpiGrid>
        <Kpi
          label="Open promises"
          value={items.filter((p) => p.status === "Open").length}
          icon="handshake"
        />
        <Kpi
          label="Due today"
          value={items.filter((p) => p.status === "Due today").length}
          tone="warn"
          icon="alert"
        />
        <Kpi
          label="Kept rate"
          value={`${keptRate}%`}
          tone="good"
          icon="target"
          hint={`${decided.length} decided`}
        />
        <Kpi
          label="Broken"
          value={items.filter((p) => p.status === "Broken").length}
          tone="bad"
        />
      </KpiGrid>
      <Panel title="All promises" description="Newest due dates first">
        <ListTable
          label="Promises to pay"
          rows={items}
          columns={columns}
          rowKey={(p) => p.id}
          searchText={(p) =>
            `${caseById(p.caseId)?.customer} ${caseById(p.caseId)?.accountNumber}`
          }
          searchPlaceholder="Search customer or account…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: ["Open", "Due today", "Kept", "Broken"],
              match: (p, v) => p.status === v,
            },
          ]}
          initialSort={{ key: "due", dir: "desc" }}
          emptyMessage="No promises to pay on your cases."
        />
      </Panel>
    </>
  );
}
