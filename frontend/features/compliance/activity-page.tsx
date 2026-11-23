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
import { shortDateTime } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { initialActivity, type Activity } from "./data";

const rows = initialActivity();

export function ActivityPage() {
  const [reviewed, setReviewed] = useState<Set<string>>(new Set());
  const [id, setId] = useState<string | null>(null);
  const { flash, node } = useFlash();
  const sel = rows.find((r) => r.id === id) ?? null;
  const c = sel ? caseById(sel.caseId) : undefined;

  const columns: Column<Activity>[] = [
    {
      key: "when",
      header: "WHEN",
      sort: (a, b) => a.when.localeCompare(b.when),
      cell: (a) => <span className="nowrap">{shortDateTime(a.when)}</span>,
    },
    { key: "actor", header: "AGENT", cell: (a) => a.actor },
    {
      key: "case",
      header: "CUSTOMER",
      cell: (a) => {
        const x = caseById(a.caseId)!;
        return (
          <div className="cell-stack">
            <span>{x.customer}</span>
            <small className="mono">{x.accountNumber}</small>
          </div>
        );
      },
    },
    { key: "channel", header: "CHANNEL", cell: (a) => a.channel },
    { key: "outcome", header: "OUTCOME", cell: (a) => a.outcome },
    {
      key: "flags",
      header: "REVIEW",
      cell: (a) =>
        reviewed.has(a.id) ? (
          <Status value="Reviewed" tone="green" />
        ) : a.flags.length ? (
          <Status
            value={`${a.flags.length} flag${a.flags.length > 1 ? "s" : ""}`}
            tone="amber"
          />
        ) : (
          <Status value="Clean" tone="gray" />
        ),
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT OVERSIGHT"
        title="Activity review"
        description="Read-only log of customer contact. Mark activities reviewed or raise a finding; business records are never changed."
      />
      {node}
      <KpiGrid>
        <Kpi label="Activities" value={rows.length} icon="eye" />
        <Kpi
          label="Flagged"
          value={rows.filter((r) => r.flags.length).length}
          tone="warn"
        />
        <Kpi label="Reviewed" value={reviewed.size} tone="good" />
        <Kpi
          label="Outside permitted hours"
          value={
            rows.filter((r) => r.flags.includes("Outside permitted hours"))
              .length
          }
        />
      </KpiGrid>
      <Panel title="Collection activity" description="Most recent first">
        <ListTable
          label="Collection activity"
          rows={rows}
          columns={columns}
          rowKey={(r) => r.id}
          pageSize={12}
          searchText={(a) =>
            `${a.actor} ${caseById(a.caseId)?.customer} ${a.outcome} ${a.channel}`
          }
          searchPlaceholder="Search agent, customer or outcome…"
          filters={[
            {
              id: "review",
              label: "Review",
              options: ["Flagged", "Clean", "Reviewed"],
              match: (a, v) =>
                v === "Reviewed"
                  ? reviewed.has(a.id)
                  : v === "Flagged"
                    ? a.flags.length > 0 && !reviewed.has(a.id)
                    : a.flags.length === 0,
            },
            {
              id: "channel",
              label: "Channel",
              options: ["Call", "SMS", "Email", "Field visit"],
              match: (a, v) => a.channel === v,
            },
          ]}
          initialSort={{ key: "when", dir: "desc" }}
          onRowClick={(a) => setId(a.id)}
        />
      </Panel>
      <Drawer
        open={!!sel}
        onOpenChange={(o) => !o && setId(null)}
        title={sel ? `${sel.channel} · ${sel.outcome}` : ""}
        description={c ? `${c.customer} · ${c.accountNumber}` : ""}
        footer={
          sel ? (
            <>
              <Button
                variant="outline"
                onClick={() => {
                  flash("Finding raised (demo only — not saved).");
                  setId(null);
                }}
              >
                Raise finding
              </Button>
              <Button
                onClick={() => {
                  setReviewed((s) => new Set(s).add(sel.id));
                  flash("Marked as reviewed (demo only — not saved).");
                  setId(null);
                }}
              >
                Mark reviewed
              </Button>
            </>
          ) : undefined
        }
      >
        {sel && (
          <>
            {sel.flags.length > 0 ? (
              <div className="ws-callout ws-callout-warn">
                <div>
                  <strong>Flags:</strong> {sel.flags.join(" · ")}
                </div>
              </div>
            ) : (
              <div className="ws-callout">
                <div>No automated flags on this activity.</div>
              </div>
            )}
            <DetailList
              items={[
                { label: "When", value: shortDateTime(sel.when) },
                { label: "Agent", value: sel.actor },
                { label: "Channel", value: sel.channel },
                { label: "Outcome", value: sel.outcome },
              ]}
            />
            <Field label="Recorded note">
              <textarea readOnly value={sel.note || "(no note recorded)"} />
            </Field>
            <Field label="Reviewer comment">
              <textarea placeholder="Observations for the audit file…" />
            </Field>
          </>
        )}
      </Drawer>
    </>
  );
}
