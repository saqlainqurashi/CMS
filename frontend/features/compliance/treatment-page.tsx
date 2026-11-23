"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { TabSet } from "@/components/workspace/tabs";
import { DEMO_TODAY, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  initialComplaints,
  initialNotices,
  vulnerable,
  type Complaint,
  type Notice,
} from "./data";

const notices = initialNotices();
const complaints = initialComplaints();
const vuln = vulnerable();
const cust = (id: string) => {
  const c = caseById(id)!;
  return (
    <div className="cell-stack">
      <strong>{c.customer}</strong>
      <small className="mono">{c.accountNumber}</small>
    </div>
  );
};

const noticeCols: Column<Notice>[] = [
  {
    key: "id",
    header: "REF",
    cell: (n) => <span className="mono">{n.id}</span>,
  },
  { key: "cust", header: "CUSTOMER", cell: (n) => cust(n.caseId) },
  { key: "type", header: "NOTICE", cell: (n) => n.type },
  { key: "channel", header: "CHANNEL", cell: (n) => n.channel },
  {
    key: "sent",
    header: "SENT",
    sort: (a, b) => a.sentOn.localeCompare(b.sentOn),
    cell: (n) => shortDate(n.sentOn),
  },
  { key: "tpl", header: "TEMPLATE", cell: (n) => n.template },
  {
    key: "res",
    header: "RESULT",
    cell: (n) =>
      n.issue ? (
        <div className="cell-stack">
          <Status value="Issue" tone="amber" />
          <small>{n.issue}</small>
        </div>
      ) : (
        <Status value={n.delivered ? "Delivered" : "Sent"} />
      ),
  },
];
const complaintCols: Column<Complaint>[] = [
  {
    key: "id",
    header: "REF",
    cell: (c) => <span className="mono">{c.id}</span>,
  },
  { key: "cust", header: "CUSTOMER", cell: (c) => cust(c.caseId) },
  { key: "topic", header: "TOPIC", cell: (c) => c.topic },
  {
    key: "opened",
    header: "OPENED",
    sort: (a, b) => a.openedOn.localeCompare(b.openedOn),
    cell: (c) => shortDate(c.openedOn),
  },
  {
    key: "age",
    header: "SLA",
    cell: (c) => {
      const age = Math.round(
        (Date.parse(DEMO_TODAY) - Date.parse(c.openedOn)) / 86400000,
      );
      return c.status === "Resolved"
        ? "Met"
        : age > c.slaDays
          ? `Breached (${age}d)`
          : `${c.slaDays - age}d left`;
    },
  },
  {
    key: "status",
    header: "STATUS",
    cell: (c) => (
      <Status
        value={c.status}
        tone={
          c.status === "Resolved"
            ? "green"
            : c.status === "Open"
              ? "red"
              : "amber"
        }
      />
    ),
  },
];

export function TreatmentPage() {
  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT OVERSIGHT"
        title="Customer treatment & notices"
        description="Whether customers received the right notices and were treated fairly, including vulnerable customers and complaints."
      />
      <KpiGrid>
        <Kpi label="Notices sampled" value={notices.length} icon="scroll" />
        <Kpi
          label="Notice issues"
          value={notices.filter((n) => n.issue).length}
          tone="warn"
        />
        <Kpi
          label="Open complaints"
          value={complaints.filter((c) => c.status !== "Resolved").length}
          tone="bad"
          icon="flag"
        />
        <Kpi
          label="Vulnerable customers"
          value={vuln.length}
          hint={`${vuln.filter((v) => !v.handled).length} need a treatment plan`}
        />
      </KpiGrid>
      <TabSet
        label="Customer treatment"
        tabs={[
          {
            id: "notices",
            label: "Notices",
            count: notices.length,
            content: (
              <Panel title="Notices sent">
                <ListTable
                  label="Notices"
                  rows={notices}
                  columns={noticeCols}
                  rowKey={(n) => n.id}
                  searchText={(n) =>
                    `${n.id} ${n.type} ${caseById(n.caseId)?.customer}`
                  }
                  searchPlaceholder="Search notices…"
                  filters={[
                    {
                      id: "issue",
                      label: "Result",
                      options: ["Issue", "No issue"],
                      match: (n, v) => (v === "Issue") === !!n.issue,
                    },
                  ]}
                  initialSort={{ key: "sent", dir: "desc" }}
                />
              </Panel>
            ),
          },
          {
            id: "complaints",
            label: "Complaints",
            count: complaints.length,
            content: (
              <Panel title="Complaints">
                <ListTable
                  label="Complaints"
                  rows={complaints}
                  columns={complaintCols}
                  rowKey={(c) => c.id}
                  filters={[
                    {
                      id: "status",
                      label: "Status",
                      options: ["Open", "In review", "Resolved"],
                      match: (c, v) => c.status === v,
                    },
                  ]}
                />
              </Panel>
            ),
          },
          {
            id: "vulnerable",
            label: "Vulnerable customers",
            count: vuln.length,
            content: (
              <Panel
                title="Vulnerable customers"
                description="Accounts with a vulnerability indicator"
              >
                {vuln.map((v) => (
                  <div className="ws-list-row" key={v.caseId}>
                    <div>
                      {cust(v.caseId)}
                      <p>{v.indicator}</p>
                    </div>
                    <Status
                      value={
                        v.handled
                          ? "Treatment plan in place"
                          : "Needs treatment plan"
                      }
                      tone={v.handled ? "green" : "amber"}
                    />
                  </div>
                ))}
              </Panel>
            ),
          },
        ]}
      />
    </>
  );
}
