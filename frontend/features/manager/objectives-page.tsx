"use client";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/workspace/charts";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { Status } from "@/components/workspace/status";
import { shortDate, offsetDate } from "@/lib/demo/format";
import { teams } from "@/lib/demo/portfolio";
import { initialObjectives, objectiveProgress, type Objective } from "./data";

const UNITS: Objective["unit"][] = ["%", "PKR M", "count"];

export function ObjectivesPage() {
  const [items, setItems] = useState<Objective[]>(initialObjectives);
  const [open, setOpen] = useState(false);
  const { flash, node } = useFlash();
  const fmt = (v: number, u: Objective["unit"]) =>
    u === "%" ? `${v}%` : u === "PKR M" ? `PKR ${v}M` : String(v);
  return (
    <>
      <PageHeader
        eyebrow="MANAGEMENT"
        title="Operational objectives"
        description="Targets the collection teams are working towards."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus size={16} /> Define objective
          </Button>
        }
      />
      {node}
      <div className="ws-grid-2">
        {items.map((o) => {
          const p = Math.round(objectiveProgress(o));
          return (
            <Panel
              key={o.id}
              title={o.title}
              description={`${o.metric} · ${o.owner} · due ${shortDate(o.due)}`}
              action={
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Archive ${o.title}`}
                  onClick={() => {
                    setItems((l) => l.filter((x) => x.id !== o.id));
                    flash("Objective archived (demo only — not saved).");
                  }}
                >
                  <Trash2 size={15} />
                </Button>
              }
            >
              <div className="ws-pad ws-stack">
                <div className="ws-list-row" style={{ padding: 0, border: 0 }}>
                  <span>
                    <strong style={{ fontSize: 22 }}>
                      {fmt(o.current, o.unit)}
                    </strong>{" "}
                    <span className="ws-muted">
                      {o.lowerIsBetter ? "target ≤" : "target"}{" "}
                      {fmt(o.target, o.unit)}
                    </span>
                  </span>
                  <Status
                    value={
                      p >= 90 ? "On track" : p >= 60 ? "At risk" : "Behind"
                    }
                    tone={p >= 90 ? "green" : p >= 60 ? "amber" : "red"}
                  />
                </div>
                <Progress
                  value={p}
                  label={`${o.title} progress`}
                  tone={p >= 90 ? "good" : p >= 60 ? "warn" : "bad"}
                />
              </div>
            </Panel>
          );
        })}
        {items.length === 0 && (
          <Panel title="No objectives">
            <div className="ws-pad ws-muted">
              Define an objective to start tracking.
            </div>
          </Panel>
        )}
      </div>
      <FormDialog
        open={open}
        onOpenChange={setOpen}
        title="Define objective"
        description="Set a target for one or all teams"
        submitLabel="Create objective"
        onSubmit={(d) => {
          setItems((l) => [
            ...l,
            {
              id: `OBJ-${l.length + 10}`,
              title: str(d, "title") || "New objective",
              metric: str(d, "metric") || "Metric",
              current: 0,
              target: Number(str(d, "target")) || 100,
              unit: (str(d, "unit") || "%") as Objective["unit"],
              owner: str(d, "owner") || "All teams",
              due: str(d, "due") || offsetDate(60),
            },
          ]);
          flash("Objective created (demo only — not saved).");
        }}
      >
        <Field label="Objective">
          <input name="title" placeholder="e.g. Reduce 61–90 DPD balances" />
        </Field>
        <div className="ws-form-2">
          <Field label="Metric">
            <input name="metric" placeholder="e.g. 61–90 share" />
          </Field>
          <Field label="Target">
            <div style={{ display: "flex", gap: 8 }}>
              <input name="target" type="number" style={{ flex: 1 }} />
              <select name="unit">
                {UNITS.map((u) => (
                  <option key={u}>{u}</option>
                ))}
              </select>
            </div>
          </Field>
        </div>
        <div className="ws-form-2">
          <Field label="Owner">
            <select name="owner">
              <option>All teams</option>
              {teams.map((t) => (
                <option key={t.id}>{t.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Due date">
            <input name="due" type="date" defaultValue={offsetDate(60)} />
          </Field>
        </div>
      </FormDialog>
    </>
  );
}
