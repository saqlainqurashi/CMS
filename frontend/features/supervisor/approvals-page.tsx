"use client";
import { useState } from "react";
import { Check, X } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { TabSet } from "@/components/workspace/tabs";
import { FormDialog } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  APPROVAL_LIMIT,
  initialExceptions,
  type ExceptionRequest,
} from "./data";

type Decision = { id: string; verdict: "Approved" | "Rejected" } | null;

export function ApprovalsPage() {
  const [items, setItems] = useState<ExceptionRequest[]>(initialExceptions);
  const [decision, setDecision] = useState<Decision>(null);
  const { flash, node } = useFlash();
  const pending = items.filter((e) => e.status === "Pending");
  const decided = items.filter((e) => e.status !== "Pending");

  const row = (e: ExceptionRequest) => {
    const c = caseById(e.caseId)!;
    const overLimit = e.amount > APPROVAL_LIMIT;
    return (
      <div className="ws-list-row" key={e.id}>
        <div>
          <strong>{e.kind}</strong> · {c.customer}{" "}
          <span className="mono ws-muted">{c.accountNumber}</span>
          <p>{e.reason}</p>
          <p>
            Requested by {e.requestedBy} · {shortDate(e.requestedOn)}
            {overLimit &&
              " · exceeds your approval limit — route to the manager"}
          </p>
        </div>
        <span
          className="ws-actions"
          style={{ alignItems: "center", flexShrink: 0 }}
        >
          {e.amount > 0 && <strong className="ws-num">{pkr(e.amount)}</strong>}
          {e.status === "Pending" ? (
            <>
              <Button
                size="sm"
                disabled={overLimit}
                onClick={() => setDecision({ id: e.id, verdict: "Approved" })}
              >
                <Check size={14} /> Approve
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setDecision({ id: e.id, verdict: "Rejected" })}
              >
                <X size={14} /> Reject
              </Button>
            </>
          ) : (
            <Status value={e.status} />
          )}
        </span>
      </div>
    );
  };

  return (
    <>
      <PageHeader
        eyebrow="REVIEW"
        title="Exception approvals"
        description={`Approve or reject agent exception requests within your authority (up to ${pkr(APPROVAL_LIMIT)}).`}
      />
      {node}
      <KpiGrid>
        <Kpi
          label="Pending"
          value={pending.length}
          tone="warn"
          icon="fileCheck"
        />
        <Kpi
          label="Approved"
          value={items.filter((e) => e.status === "Approved").length}
          tone="good"
        />
        <Kpi
          label="Rejected"
          value={items.filter((e) => e.status === "Rejected").length}
        />
        <Kpi
          label="Approval limit"
          value={pkr(APPROVAL_LIMIT)}
          hint="Per exception"
        />
      </KpiGrid>
      <TabSet
        label="Approval views"
        tabs={[
          {
            id: "pending",
            label: "Pending",
            count: pending.length,
            content: (
              <Panel title="Awaiting your decision">
                {pending.length ? (
                  pending.map(row)
                ) : (
                  <div className="ws-pad ws-muted">No pending requests.</div>
                )}
              </Panel>
            ),
          },
          {
            id: "decided",
            label: "Decided",
            count: decided.length,
            content: (
              <Panel title="Decision history">
                {decided.length ? (
                  decided.map(row)
                ) : (
                  <div className="ws-pad ws-muted">Nothing decided yet.</div>
                )}
              </Panel>
            ),
          },
        ]}
      />
      <FormDialog
        open={!!decision}
        onOpenChange={(o) => !o && setDecision(null)}
        title={
          decision?.verdict === "Approved"
            ? "Approve exception"
            : "Reject exception"
        }
        description="Your decision and comment are recorded against the request."
        submitLabel={decision?.verdict === "Approved" ? "Approve" : "Reject"}
        destructive={decision?.verdict === "Rejected"}
        onSubmit={() => {
          if (!decision) return;
          setItems((l) =>
            l.map((e) =>
              e.id === decision.id ? { ...e, status: decision.verdict } : e,
            ),
          );
          flash(
            `Request ${decision.verdict.toLowerCase()} (demo only — not saved).`,
          );
        }}
      >
        <Field label="Comment">
          <textarea name="comment" placeholder="Reason for your decision…" />
        </Field>
      </FormDialog>
    </>
  );
}
