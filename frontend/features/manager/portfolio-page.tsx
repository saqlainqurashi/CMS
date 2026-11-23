"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import {
  ListTable,
  type Column,
  type TableFilter,
} from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { pkr, pkrCompact } from "@/lib/demo/format";
import {
  BUCKETS,
  agentById,
  bucketTotals,
  cases,
  teamById,
  type CollectionCase,
} from "@/lib/demo/portfolio";

const columns: Column<CollectionCase>[] = [
  {
    key: "customer",
    header: "CUSTOMER",
    sort: (a, b) => a.customer.localeCompare(b.customer),
    cell: (c) => (
      <div className="cell-stack">
        <strong>{c.customer}</strong>
        <small className="mono">{c.accountNumber}</small>
      </div>
    ),
  },
  { key: "product", header: "PRODUCT", cell: (c) => c.product },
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
    key: "outstanding",
    header: "OUTSTANDING",
    align: "right",
    sort: (a, b) => a.outstanding - b.outstanding,
    cell: (c) => <span className="ws-num">{pkr(c.outstanding)}</span>,
  },
  {
    key: "team",
    header: "TEAM / AGENT",
    cell: (c) => (
      <div className="cell-stack">
        <span>{teamById(c.teamId)?.name}</span>
        <small>{agentById(c.agentId)?.name}</small>
      </div>
    ),
  },
  { key: "status", header: "STATUS", cell: (c) => <Status value={c.status} /> },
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
    id: "team",
    label: "Team",
    options: [
      "Lahore Early Stage",
      "Rawalpindi Mid Stage",
      "Faisalabad Late Stage",
    ],
    match: (c, v) => teamById(c.teamId)?.name === v,
  },
  {
    id: "status",
    label: "Status",
    options: ["New", "Working", "PTP active", "Escalated", "Legal referral"],
    match: (c, v) => c.status === v,
  },
];

export function PortfolioPage() {
  const totals = bucketTotals();
  return (
    <>
      <PageHeader
        eyebrow="OPERATIONS WORKSPACE"
        title="Overdue portfolio"
        description="Every delinquent account in the demo portfolio. Filter by bucket, product, team or status."
      />
      <KpiGrid>
        {totals.map((b) => (
          <Kpi
            key={b.bucket}
            label={`${b.bucket} DPD`}
            value={b.count}
            hint={`${pkrCompact(b.overdue)} overdue`}
            tone={
              b.bucket === "90+"
                ? "bad"
                : b.bucket === "61-90"
                  ? "warn"
                  : "default"
            }
          />
        ))}
      </KpiGrid>
      <Panel
        title="Delinquent accounts"
        description={`${cases.length} accounts`}
      >
        <ListTable
          label="Overdue portfolio"
          rows={cases}
          columns={columns}
          rowKey={(c) => c.id}
          pageSize={12}
          filters={filters}
          searchText={(c) => `${c.customer} ${c.accountNumber} ${c.city}`}
          searchPlaceholder="Search customer, account or city…"
          initialSort={{ key: "overdue", dir: "desc" }}
        />
      </Panel>
    </>
  );
}
