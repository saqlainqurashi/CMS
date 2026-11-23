"use client";
import { useRouter } from "next/navigation";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  initialRequests,
  type HardshipRequest,
  type RequestStatus,
} from "./data";

const rows = initialRequests();
const tone = (s: RequestStatus) =>
  s === "Approved"
    ? "green"
    : s === "Declined"
      ? "red"
      : s === "New"
        ? "blue"
        : "amber";

const columns: Column<HardshipRequest>[] = [
  {
    key: "id",
    header: "REF",
    cell: (r) => <span className="mono">{r.id}</span>,
  },
  {
    key: "customer",
    header: "CUSTOMER",
    cell: (r) => {
      const c = caseById(r.caseId)!;
      return (
        <div className="cell-stack">
          <strong>{c.customer}</strong>
          <small className="mono">{c.accountNumber}</small>
        </div>
      );
    },
  },
  { key: "reason", header: "REASON", cell: (r) => r.reason },
  { key: "relief", header: "RELIEF REQUESTED", cell: (r) => r.relief },
  {
    key: "dpd",
    header: "DPD",
    sort: (a, b) => caseById(a.caseId)!.dpd - caseById(b.caseId)!.dpd,
    cell: (r) => <span className="ws-num">{caseById(r.caseId)!.dpd}</span>,
  },
  {
    key: "overdue",
    header: "OVERDUE",
    align: "right",
    sort: (a, b) => caseById(a.caseId)!.overdue - caseById(b.caseId)!.overdue,
    cell: (r) => (
      <span className="ws-num">{pkr(caseById(r.caseId)!.overdue)}</span>
    ),
  },
  {
    key: "submitted",
    header: "SUBMITTED",
    sort: (a, b) => a.submittedOn.localeCompare(b.submittedOn),
    cell: (r) => shortDate(r.submittedOn),
  },
  {
    key: "status",
    header: "STATUS",
    cell: (r) => <Status value={r.status} tone={tone(r.status)} />,
  },
];

export function RequestsPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader
        eyebrow="HARDSHIP"
        title="Hardship requests"
        description="Customers asking for repayment relief. Open a request to assess affordability and build a plan."
      />
      <KpiGrid>
        <Kpi
          label="New"
          value={rows.filter((r) => r.status === "New").length}
          tone="warn"
        />
        <Kpi
          label="In review"
          value={rows.filter((r) => r.status === "In review").length}
        />
        <Kpi
          label="More info needed"
          value={rows.filter((r) => r.status === "More info needed").length}
        />
        <Kpi
          label="Decided"
          value={
            rows.filter(
              (r) => r.status === "Approved" || r.status === "Declined",
            ).length
          }
          tone="good"
        />
      </KpiGrid>
      <Panel title="All requests" description={`${rows.length} requests`}>
        <ListTable
          label="Hardship requests"
          rows={rows}
          columns={columns}
          rowKey={(r) => r.id}
          searchText={(r) =>
            `${r.id} ${caseById(r.caseId)?.customer} ${r.reason}`
          }
          searchPlaceholder="Search requests…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: [
                "New",
                "In review",
                "More info needed",
                "Approved",
                "Declined",
              ],
              match: (r, v) => r.status === v,
            },
            {
              id: "relief",
              label: "Relief",
              options: ["Reduce instalment", "Extend tenor", "Payment holiday"],
              match: (r, v) => r.relief === v,
            },
          ]}
          initialSort={{ key: "submitted", dir: "asc" }}
          onRowClick={(r) => router.push(`/hardship/requests/${r.id}`)}
        />
      </Panel>
    </>
  );
}
