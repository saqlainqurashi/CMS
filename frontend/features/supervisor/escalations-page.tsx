"use client";
import { useState } from "react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/workspace/drawer";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { DetailList } from "@/components/workspace/timeline";
import { useFlash } from "@/components/workspace/use-flash";
import { daysAgo, pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  initialEscalations,
  teamAgents,
  type Escalation,
  type EscalationStatus,
} from "./data";

export function EscalationsPage() {
  const [items, setItems] = useState<Escalation[]>(initialEscalations);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [assignee, setAssignee] = useState("");
  const { flash, node } = useFlash();
  const selected = items.find((e) => e.id === selectedId) ?? null;
  const selectedCase = selected ? caseById(selected.caseId) : undefined;

  const update = (id: string, status: EscalationStatus, message: string) => {
    setItems((l) => l.map((e) => (e.id === id ? { ...e, status } : e)));
    setSelectedId(null);
    flash(`${message} (demo only — not saved).`);
  };

  const columns: Column<Escalation>[] = [
    {
      key: "id",
      header: "REF",
      cell: (e) => <span className="mono">{e.id}</span>,
    },
    {
      key: "case",
      header: "CUSTOMER",
      cell: (e) => {
        const c = caseById(e.caseId)!;
        return (
          <div className="cell-stack">
            <strong>{c.customer}</strong>
            <small className="mono">{c.accountNumber}</small>
          </div>
        );
      },
    },
    { key: "type", header: "REASON", cell: (e) => e.type },
    { key: "by", header: "RAISED BY", cell: (e) => e.raisedBy },
    {
      key: "age",
      header: "AGE",
      sort: (a, b) => daysAgo(a.raisedOn) - daysAgo(b.raisedOn),
      cell: (e) => `${daysAgo(e.raisedOn)}d`,
    },
    {
      key: "status",
      header: "STATUS",
      cell: (e) => (
        <Status
          value={e.status}
          tone={
            e.status === "Open"
              ? "red"
              : e.status === "Resolved"
                ? "green"
                : "amber"
          }
        />
      ),
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="REVIEW"
        title="Escalations"
        description="Cases your agents have escalated. Review the context, then resolve, reassign or pass to the manager."
      />
      {node}
      <KpiGrid>
        <Kpi
          label="Open"
          value={items.filter((e) => e.status === "Open").length}
          tone="bad"
          icon="alert"
        />
        <Kpi
          label="In review"
          value={items.filter((e) => e.status === "In review").length}
          tone="warn"
        />
        <Kpi
          label="With manager"
          value={items.filter((e) => e.status === "With manager").length}
        />
        <Kpi
          label="Resolved"
          value={items.filter((e) => e.status === "Resolved").length}
          tone="good"
          icon="check"
        />
      </KpiGrid>
      <Panel title="Escalation queue" description="Select a row to review">
        <ListTable
          label="Escalations"
          rows={items}
          columns={columns}
          rowKey={(e) => e.id}
          searchText={(e) =>
            `${e.id} ${caseById(e.caseId)?.customer} ${e.type} ${e.raisedBy}`
          }
          searchPlaceholder="Search escalations…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: ["Open", "In review", "With manager", "Resolved"],
              match: (e, v) => e.status === v,
            },
            {
              id: "type",
              label: "Reason",
              options: [
                "Customer dispute",
                "Hardship claim",
                "Complaint",
                "Cannot contact",
                "Deep delinquency",
              ],
              match: (e, v) => e.type === v,
            },
          ]}
          onRowClick={(e) => {
            setSelectedId(e.id);
            setAssignee("");
          }}
        />
      </Panel>
      <Drawer
        open={!!selected}
        onOpenChange={(o) => !o && setSelectedId(null)}
        title={selected ? `${selected.id} · ${selected.type}` : ""}
        description={
          selectedCase
            ? `${selectedCase.customer} · ${selectedCase.accountNumber}`
            : ""
        }
        footer={
          selected && selected.status !== "Resolved" ? (
            <>
              <Button
                variant="outline"
                onClick={() =>
                  update(selected.id, "In review", "Marked in review")
                }
              >
                Mark in review
              </Button>
              <Button
                variant="outline"
                onClick={() =>
                  update(selected.id, "With manager", "Sent to manager")
                }
              >
                Send to manager
              </Button>
              <Button
                onClick={() =>
                  update(
                    selected.id,
                    "Resolved",
                    assignee
                      ? `Resolved and reassigned to ${assignee}`
                      : "Escalation resolved",
                  )
                }
              >
                Resolve
              </Button>
            </>
          ) : undefined
        }
      >
        {selected && selectedCase && (
          <>
            <div className="ws-callout ws-callout-warn">
              <div>
                <strong>Agent note · </strong>
                {selected.note}
              </div>
            </div>
            <DetailList
              items={[
                { label: "Raised by", value: selected.raisedBy },
                { label: "Raised on", value: shortDate(selected.raisedOn) },
                { label: "Days past due", value: selectedCase.dpd },
                { label: "Overdue", value: pkr(selectedCase.overdue) },
                { label: "Outstanding", value: pkr(selectedCase.outstanding) },
                {
                  label: "Priority",
                  value: <Status value={selectedCase.priority} />,
                },
              ]}
            />
            <Field label="Reassign to (optional)">
              <select
                value={assignee}
                onChange={(e) => setAssignee(e.target.value)}
              >
                <option value="">Keep current owner</option>
                {teamAgents.map((a) => (
                  <option key={a.id}>{a.name}</option>
                ))}
              </select>
            </Field>
            <Field label="Supervisor note">
              <textarea placeholder="Decision rationale…" />
            </Field>
          </>
        )}
      </Drawer>
    </>
  );
}
