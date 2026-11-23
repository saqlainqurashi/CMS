"use client";
import { useMemo, useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/workspace/charts";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { pkr } from "@/lib/demo/format";
import { type CollectionCase } from "@/lib/demo/portfolio";
import { teamAgents, teamCases } from "./data";

export function WorkloadPage() {
  const [owner, setOwner] = useState<Record<string, string>>({});
  const [target, setTarget] = useState<CollectionCase | null>(null);
  const { flash, node } = useFlash();
  const ownerOf = (c: CollectionCase) => owner[c.id] ?? c.agentId;
  const nameOf = (id: string) =>
    teamAgents.find((a) => a.id === id)?.name ?? id;

  const load = useMemo(
    () =>
      teamAgents.map((a) => {
        const mine = teamCases.filter(
          (c) => (owner[c.id] ?? c.agentId) === a.id,
        );
        return {
          agent: a,
          count: mine.length,
          overdue: mine.reduce((s, c) => s + c.overdue, 0),
        };
      }),
    [owner],
  );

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
      cell: (c) => <Status value={c.priority} />,
    },
    {
      key: "owner",
      header: "ASSIGNED TO",
      sort: (a, b) => nameOf(ownerOf(a)).localeCompare(nameOf(ownerOf(b))),
      cell: (c) => nameOf(ownerOf(c)),
    },
    {
      key: "act",
      header: "",
      align: "right",
      cell: (c) => (
        <Button size="sm" variant="outline" onClick={() => setTarget(c)}>
          <ArrowRightLeft size={14} /> Reassign
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="TEAM WORKSPACE"
        title="Workload & assignment"
        description="Balance cases across your agents. Reassignments apply to this demo session only."
      />
      {node}
      <div className="ws-grid-3">
        {load.map(({ agent, count, overdue }) => (
          <Panel
            key={agent.id}
            title={agent.name}
            description={`${count} of ${agent.capacity} cases`}
          >
            <div className="ws-pad ws-stack">
              <Progress
                value={count}
                max={agent.capacity}
                label={`${agent.name} capacity`}
                tone={
                  count > agent.capacity
                    ? "bad"
                    : count === agent.capacity
                      ? "warn"
                      : "good"
                }
              />
              <span className="ws-muted">
                {Math.round((count / agent.capacity) * 100)}% utilised ·{" "}
                {pkr(overdue)} overdue
              </span>
            </div>
          </Panel>
        ))}
      </div>
      <Panel title="Team cases" description={`${teamCases.length} accounts`}>
        <ListTable
          label="Team cases"
          rows={teamCases}
          columns={columns}
          rowKey={(c) => c.id}
          pageSize={8}
          searchText={(c) =>
            `${c.customer} ${c.accountNumber} ${nameOf(ownerOf(c))}`
          }
          searchPlaceholder="Search customer, account or agent…"
          filters={[
            {
              id: "agent",
              label: "Agent",
              options: teamAgents.map((a) => a.name),
              match: (c, v) => nameOf(ownerOf(c)) === v,
            },
            {
              id: "priority",
              label: "Priority",
              options: ["Critical", "High", "Medium", "Low"],
              match: (c, v) => c.priority === v,
            },
          ]}
          initialSort={{ key: "dpd", dir: "desc" }}
        />
      </Panel>
      <FormDialog
        open={!!target}
        onOpenChange={(o) => !o && setTarget(null)}
        title="Reassign case"
        description={
          target ? `${target.customer} · ${target.accountNumber}` : ""
        }
        submitLabel="Reassign"
        onSubmit={(d) => {
          if (!target) return;
          setOwner((m) => ({ ...m, [target.id]: str(d, "agent") }));
          flash(
            `Case reassigned to ${nameOf(str(d, "agent"))} (demo only — not saved).`,
          );
        }}
      >
        <Field label="New owner">
          <select
            name="agent"
            defaultValue={target ? ownerOf(target) : undefined}
            key={target?.id}
          >
            {teamAgents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Reason (optional)">
          <textarea name="reason" placeholder="e.g. balancing workload" />
        </Field>
      </FormDialog>
    </>
  );
}
