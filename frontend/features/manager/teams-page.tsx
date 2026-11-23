"use client";
import { useState } from "react";
import { MessageSquare } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/workspace/charts";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { FormDialog } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { pkrCompact } from "@/lib/demo/format";
import {
  agentPerformance,
  type AgentPerformance,
} from "@/lib/demo/performance";
import { agents, teamById, type Agent } from "@/lib/demo/portfolio";
import { teamSummaries } from "./data";

type Row = Agent & AgentPerformance;
const rows: Row[] = agents.map((a) => ({ ...a, ...agentPerformance[a.id] }));
const pc = (r: Row) => Math.round((r.collected / r.target) * 100);

export function TeamsPage() {
  const [to, setTo] = useState<string | null>(null);
  const { flash, node } = useFlash();
  const summaries = teamSummaries();
  const columns: Column<Row>[] = [
    {
      key: "name",
      header: "AGENT",
      sort: (a, b) => a.name.localeCompare(b.name),
      cell: (r) => (
        <div className="cell-stack">
          <strong>{r.name}</strong>
          <small>{teamById(r.teamId)?.name}</small>
        </div>
      ),
    },
    {
      key: "collected",
      header: "COLLECTED",
      align: "right",
      sort: (a, b) => a.collected - b.collected,
      cell: (r) => <span className="ws-num">{pkrCompact(r.collected)}</span>,
    },
    {
      key: "att",
      header: "ATTAINMENT",
      sort: (a, b) => pc(a) - pc(b),
      cell: (r) => (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Progress
            value={pc(r)}
            label={`${r.name} attainment`}
            tone={pc(r) >= 90 ? "good" : pc(r) >= 65 ? "warn" : "bad"}
          />
          <span className="ws-num">{pc(r)}%</span>
        </div>
      ),
    },
    {
      key: "contact",
      header: "CONTACT RATE",
      sort: (a, b) => a.contactRate - b.contactRate,
      cell: (r) => `${r.contactRate}%`,
    },
    {
      key: "ptp",
      header: "PTP KEPT",
      sort: (a, b) => a.ptpKeptRate - b.ptpKeptRate,
      cell: (r) => `${r.ptpKeptRate}%`,
    },
    {
      key: "cured",
      header: "CURED",
      sort: (a, b) => a.cured - b.cured,
      cell: (r) => r.cured,
    },
  ];
  return (
    <>
      <PageHeader
        eyebrow="MANAGEMENT"
        title="Supervisors & teams"
        description="Oversee supervisors and compare team and agent results."
      />
      {node}
      <div className="ws-grid-3">
        {summaries.map((t) => (
          <Panel
            key={t.id}
            title={t.name}
            description={`Supervisor · ${t.supervisor}`}
            action={
              <Button
                size="sm"
                variant="outline"
                onClick={() => setTo(t.supervisor)}
              >
                <MessageSquare size={14} /> Message
              </Button>
            }
          >
            <div className="ws-pad ws-stack">
              <div>
                <strong style={{ fontSize: 22 }}>
                  {pkrCompact(t.collected)}
                </strong>{" "}
                <span className="ws-muted">of {pkrCompact(t.target)}</span>
              </div>
              <Progress
                value={t.attainment}
                label={`${t.name} attainment`}
                tone={
                  t.attainment >= 90
                    ? "good"
                    : t.attainment >= 75
                      ? "warn"
                      : "bad"
                }
              />
              <span className="ws-muted">
                {t.attainment}% attainment · {t.agents} agents
              </span>
            </div>
          </Panel>
        ))}
      </div>
      <Panel title="All agents" description="Month-to-date performance">
        <ListTable
          label="Agents"
          rows={rows}
          columns={columns}
          rowKey={(r) => r.id}
          pageSize={9}
          searchText={(r) => r.name}
          searchPlaceholder="Search agent…"
          filters={[
            {
              id: "team",
              label: "Team",
              options: summaries.map((t) => t.name),
              match: (r, v) => teamById(r.teamId)?.name === v,
            },
          ]}
          initialSort={{ key: "att", dir: "desc" }}
        />
      </Panel>
      <FormDialog
        open={!!to}
        onOpenChange={(o) => !o && setTo(null)}
        title="Message supervisor"
        description={to ?? ""}
        submitLabel="Send"
        onSubmit={() => flash(`Message sent to ${to} (demo only — not sent).`)}
      >
        <Field label="Subject">
          <input
            name="subject"
            placeholder="e.g. Review of late-stage workload"
          />
        </Field>
        <Field label="Message">
          <textarea name="body" />
        </Field>
      </FormDialog>
    </>
  );
}
