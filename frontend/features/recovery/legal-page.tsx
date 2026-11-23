"use client";
import { useState } from "react";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/workspace/drawer";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { Stepper } from "@/components/workspace/stepper";
import { DetailList } from "@/components/workspace/timeline";
import { useFlash } from "@/components/workspace/use-flash";
import { offsetDate, pkr, pkrCompact, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { STAGES, initialMatters, type LegalMatter } from "./data";

export function LegalPage() {
  const [items, setItems] = useState<LegalMatter[]>(initialMatters);
  const [id, setId] = useState<string | null>(null);
  const { flash, node } = useFlash();
  const sel = items.find((m) => m.id === id) ?? null;
  const c = sel ? caseById(sel.caseId) : undefined;

  const columns: Column<LegalMatter>[] = [
    {
      key: "id",
      header: "MATTER",
      cell: (m) => <span className="mono">{m.id}</span>,
    },
    {
      key: "customer",
      header: "CUSTOMER",
      cell: (m) => {
        const x = caseById(m.caseId)!;
        return (
          <div className="cell-stack">
            <strong>{x.customer}</strong>
            <small className="mono">{x.accountNumber}</small>
          </div>
        );
      },
    },
    {
      key: "stage",
      header: "STAGE",
      sort: (a, b) => a.stage - b.stage,
      cell: (m) => <Status value={STAGES[m.stage]} tone="blue" />,
    },
    {
      key: "forum",
      header: "FORUM / COUNSEL",
      cell: (m) => (
        <div className="cell-stack">
          <span>{m.forum}</span>
          <small>{m.counsel}</small>
        </div>
      ),
    },
    {
      key: "next",
      header: "NEXT DATE",
      sort: (a, b) => a.nextDate.localeCompare(b.nextDate),
      cell: (m) => (
        <div className="cell-stack">
          <span>{shortDate(m.nextDate)}</span>
          <small>{m.nextStep}</small>
        </div>
      ),
    },
    {
      key: "claimed",
      header: "CLAIMED",
      align: "right",
      sort: (a, b) => a.claimed - b.claimed,
      cell: (m) => <span className="ws-num">{pkr(m.claimed)}</span>,
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="RECOVERY"
        title="Legal proceedings"
        description="Track each matter through notice, filing, hearing, judgment and execution."
      />
      {node}
      <KpiGrid>
        <Kpi label="Active matters" value={items.length} icon="gavel" />
        <Kpi
          label="Amount claimed"
          value={pkrCompact(items.reduce((s, m) => s + m.claimed, 0))}
          icon="wallet"
          tone="warn"
        />
        <Kpi
          label="At hearing or later"
          value={items.filter((m) => m.stage >= 3).length}
        />
        <Kpi
          label="Next 7 days"
          value={items.filter((m) => m.nextDate <= offsetDate(7)).length}
          tone="warn"
          hint="Hearings and deadlines"
        />
      </KpiGrid>
      <Panel title="Matters" description="Select a matter to see its progress">
        <ListTable
          label="Legal matters"
          rows={items}
          columns={columns}
          rowKey={(m) => m.id}
          searchText={(m) =>
            `${m.id} ${caseById(m.caseId)?.customer} ${m.counsel} ${m.forum}`
          }
          searchPlaceholder="Search matters…"
          filters={[
            {
              id: "stage",
              label: "Stage",
              options: STAGES,
              match: (m, v) => STAGES[m.stage] === v,
            },
          ]}
          initialSort={{ key: "next", dir: "asc" }}
          onRowClick={(m) => setId(m.id)}
        />
      </Panel>
      <Drawer
        open={!!sel}
        onOpenChange={(o) => !o && setId(null)}
        title={sel ? `${sel.id} · ${c?.customer}` : ""}
        description={sel ? `${sel.forum} · ${sel.counsel}` : ""}
        footer={
          sel && sel.stage < STAGES.length - 1 ? (
            <Button
              onClick={() => {
                setItems((l) =>
                  l.map((m) =>
                    m.id === sel.id ? { ...m, stage: m.stage + 1 } : m,
                  ),
                );
                flash(
                  `Moved to “${STAGES[sel.stage + 1]}” (demo only — not saved).`,
                );
              }}
            >
              Advance to {STAGES[sel.stage + 1]}
            </Button>
          ) : undefined
        }
      >
        {sel && c && (
          <>
            <Stepper
              steps={STAGES}
              current={sel.stage}
              label="Legal proceeding stage"
            />
            <DetailList
              items={[
                { label: "Claimed", value: pkr(sel.claimed) },
                { label: "Next date", value: shortDate(sel.nextDate) },
                { label: "Next step", value: sel.nextStep },
                { label: "Days past due", value: c.dpd },
                { label: "Counsel", value: sel.counsel },
                { label: "Forum", value: sel.forum },
              ]}
            />
          </>
        )}
      </Drawer>
    </>
  );
}
