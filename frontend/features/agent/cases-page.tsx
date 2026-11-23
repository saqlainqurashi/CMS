"use client";
import { useRouter } from "next/navigation";
import { PageHeader, Panel } from "@/components/ui/shared";
import {
  ListTable,
  type Column,
  type TableFilter,
} from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { pkr, shortDate } from "@/lib/demo/format";
import { BUCKETS, type CollectionCase } from "@/lib/demo/portfolio";
import { PRIORITY_RANK, myCases } from "./data";

const rows = myCases();

const columns: Column<CollectionCase>[] = [
  {
    key: "customer",
    header: "CUSTOMER",
    sort: (a, b) => a.customer.localeCompare(b.customer),
    cell: (c) => (
      <div className="cell-stack">
        <strong>{c.customer}</strong>
        <small className="mono">{c.customerRef}</small>
      </div>
    ),
  },
  {
    key: "account",
    header: "ACCOUNT",
    cell: (c) => (
      <div className="cell-stack">
        <span className="mono">{c.accountNumber}</span>
        <small>{c.product}</small>
      </div>
    ),
  },
  {
    key: "dpd",
    header: "DPD",
    sort: (a, b) => a.dpd - b.dpd,
    cell: (c) => <span className="ws-num">{c.dpd}</span>,
  },
  {
    key: "overdue",
    header: "OVERDUE",
    align: "right",
    sort: (a, b) => a.overdue - b.overdue,
    cell: (c) => <span className="ws-num">{pkr(c.overdue)}</span>,
  },
  {
    key: "priority",
    header: "PRIORITY",
    sort: (a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority],
    cell: (c) => <Status value={c.priority} />,
  },
  { key: "status", header: "STATUS", cell: (c) => <Status value={c.status} /> },
  {
    key: "next",
    header: "NEXT ACTION",
    sort: (a, b) => a.nextActionDate.localeCompare(b.nextActionDate),
    cell: (c) => (
      <div className="cell-stack">
        <span>{c.nextAction}</span>
        <small>{shortDate(c.nextActionDate)}</small>
      </div>
    ),
  },
];

const filters: TableFilter<CollectionCase>[] = [
  {
    id: "bucket",
    label: "Bucket",
    options: BUCKETS,
    match: (c, v) => c.bucket === v,
  },
  {
    id: "product",
    label: "Product",
    options: ["Personal Loan", "Credit Card", "Asset Finance"],
    match: (c, v) => c.product === v,
  },
  {
    id: "status",
    label: "Status",
    options: ["New", "Working", "PTP active", "Escalated"],
    match: (c, v) => c.status === v,
  },
  {
    id: "priority",
    label: "Priority",
    options: ["Critical", "High", "Medium", "Low"],
    match: (c, v) => c.priority === v,
  },
];

const searchText = (c: CollectionCase) =>
  `${c.customer} ${c.accountNumber} ${c.customerRef} ${c.city}`;

export function CasesPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader
        eyebrow="MY COLLECTION DESK"
        title="My cases"
        description="Delinquent accounts assigned to you. Open a case to contact the customer and record the outcome."
      />
      <Panel
        title="Assigned cases"
        description={`${rows.length} accounts in your queue`}
      >
        <ListTable
          label="Assigned cases"
          rows={rows}
          columns={columns}
          rowKey={(c) => c.id}
          searchText={searchText}
          searchPlaceholder="Search customer, account or city…"
          filters={filters}
          initialSort={{ key: "priority", dir: "asc" }}
          onRowClick={(c) => router.push(`/agent/cases/${c.id}`)}
        />
      </Panel>
    </>
  );
}
