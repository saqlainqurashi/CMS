"use client";
import { useState } from "react";
import { Download, Plus } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { shortDate } from "@/lib/demo/format";
import { reports as seed, type Report } from "./data";

export function ReportsPage() {
  const [items, setItems] = useState<Report[]>(seed);
  const [period, setPeriod] = useState("Nov 2026");
  const [open, setOpen] = useState(false);
  const { flash, node } = useFlash();
  return (
    <>
      <PageHeader
        eyebrow="REPORTING"
        title="Management reports"
        description="Standard management packs. Downloads are placeholders until report generation is connected."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus size={16} /> Request report
          </Button>
        }
      />
      {node}
      <Panel
        title="Report library"
        description="Choose a period, then download"
        action={
          <select
            aria-label="Reporting period"
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
          >
            <option>Nov 2026</option>
            <option>Oct 2026</option>
            <option>Sep 2026</option>
            <option>Q3 2026</option>
          </select>
        }
      >
        {items.map((r) => (
          <div className="ws-list-row" key={r.id}>
            <div>
              <strong>{r.name}</strong>
              <p>
                {r.description} · {r.cadence} · last run {shortDate(r.lastRun)}
              </p>
            </div>
            <span className="ws-actions">
              {r.formats.map((f) => (
                <Button
                  key={f}
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    flash(
                      `${r.name} (${period}, ${f}) — download is a demo placeholder.`,
                    )
                  }
                >
                  <Download size={14} /> {f}
                </Button>
              ))}
            </span>
          </div>
        ))}
      </Panel>
      <FormDialog
        open={open}
        onOpenChange={setOpen}
        title="Request a report"
        description="Ask the collections analytics team for a custom report."
        submitLabel="Send request"
        onSubmit={(d) => {
          setItems((l) => [
            ...l,
            {
              id: `R-${l.length + 1}`,
              name: str(d, "name") || "Custom report",
              description: str(d, "desc") || "Requested by the executive team.",
              cadence: "One-off",
              formats: ["PDF"],
              lastRun: "2026-11-08",
            },
          ]);
          flash("Report request added (demo only — nothing was sent).");
        }}
      >
        <Field label="Report name">
          <input name="name" placeholder="e.g. Cards early-warning detail" />
        </Field>
        <Field label="What should it show?">
          <textarea name="desc" />
        </Field>
      </FormDialog>
    </>
  );
}
