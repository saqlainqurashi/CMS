"use client";
import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  MessageSquareWarning,
  ShieldAlert,
  X,
} from "lucide-react";
import { Field, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { PolicyView } from "@/features/policy/policy-view";
import { ImpactSummary } from "@/features/policy/simulation";
import { Status } from "@/components/workspace/status";
import { TabSet } from "@/components/workspace/tabs";
import { DetailList, Timeline } from "@/components/workspace/timeline";
import { daysAgo, shortDate } from "@/lib/demo/format";
import type { Policy } from "@/lib/demo/policies";
import { APPROVER, isOwnPolicy } from "./data";

type Decision = "Approved" | "Rejected" | "Changes requested";
const RESULT: Record<Decision, string> = {
  Approved:
    "Approved. The policy would now become active (demo only — nothing changed).",
  Rejected: "Rejected. The author is notified with your comment (demo only).",
  "Changes requested":
    "Changes requested. The policy returns to the author as a draft (demo only).",
};

export function ReviewDetail({ policy }: { policy: Policy }) {
  const [decision, setDecision] = useState<Decision | null>(null);
  const [comment, setComment] = useState("");
  const own = isOwnPolicy(policy);
  const locked = own || decision !== null;

  const diff = (
    <Panel
      title="Proposed changes"
      description={`${policy.changes.length} differences against the active version`}
    >
      <div className="table-scroll">
        <table aria-label="Proposed changes">
          <thead>
            <tr>
              <th>AREA</th>
              <th>FIELD</th>
              <th>CURRENT</th>
              <th>PROPOSED</th>
            </tr>
          </thead>
          <tbody>
            {policy.changes.map((c) => (
              <tr key={c.field}>
                <td>{c.area}</td>
                <td>
                  <strong>{c.field}</strong>
                </td>
                <td>
                  <span className="ws-diff-old">{c.current}</span>
                </td>
                <td>
                  <span className="ws-diff-new">{c.proposed}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );

  return (
    <>
      <Link href="/policy-approver/reviews" className="ws-back">
        <ArrowLeft size={14} /> Back to review queue
      </Link>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            {policy.id} · {policy.version}
          </div>
          <h1>{policy.name}</h1>
          <p>{policy.summary}</p>
        </div>
        <div className="page-actions ws-actions">
          <Status value={policy.risk} />
          <Status
            value={decision ?? policy.status}
            tone={
              decision === "Approved" ? "green" : decision ? "red" : undefined
            }
          />
        </div>
      </div>
      {own && (
        <div className="ws-callout ws-callout-bad" role="alert">
          <ShieldAlert size={16} />
          <div>
            <strong>Separation of duties.</strong> You authored this policy, so
            you cannot approve or reject it. Another approver must review it.
          </div>
        </div>
      )}
      {decision && (
        <div className="ws-callout" role="status">
          <Check size={16} />
          <div>{RESULT[decision]}</div>
        </div>
      )}
      <div className="ws-grid-21">
        <TabSet
          label="Review sections"
          tabs={[
            {
              id: "changes",
              label: "Changes",
              count: policy.changes.length,
              content: diff,
            },
            {
              id: "impact",
              label: "Impact",
              content: <ImpactSummary policy={policy} />,
            },
            {
              id: "policy",
              label: "Full policy",
              content: <PolicyView policy={policy} />,
            },
            {
              id: "history",
              label: "History",
              content: (
                <Panel
                  title="Review history"
                  description="Earlier decisions on this policy"
                >
                  <div className="ws-pad">
                    {policy.reviews.length ? (
                      <Timeline
                        items={policy.reviews.map((r, i) => ({
                          id: String(i),
                          title: `${r.decision} by ${r.by}`,
                          detail: r.comment,
                          when: shortDate(r.on),
                          tone: r.decision === "Approved" ? "good" : "bad",
                        }))}
                      />
                    ) : (
                      <span className="ws-muted">
                        No earlier reviews. This is the first submission.
                      </span>
                    )}
                  </div>
                </Panel>
              ),
            },
          ]}
        />
        <div className="ws-stack">
          <Panel title="Your decision" description={`Reviewing as ${APPROVER}`}>
            <div className="ws-pad ws-form">
              <Field label="Comment">
                <textarea
                  value={comment}
                  disabled={locked}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Explain your decision for the author and the audit trail…"
                />
              </Field>
              <Button disabled={locked} onClick={() => setDecision("Approved")}>
                <Check size={16} /> Approve
              </Button>
              <Button
                variant="outline"
                disabled={locked}
                onClick={() => setDecision("Changes requested")}
              >
                <MessageSquareWarning size={16} /> Request changes
              </Button>
              <Button
                variant="destructive"
                disabled={locked}
                onClick={() => setDecision("Rejected")}
              >
                <X size={16} /> Reject
              </Button>
            </div>
          </Panel>
          <Panel title="Submission">
            <div className="ws-pad">
              <DetailList
                items={[
                  { label: "Author", value: policy.author },
                  {
                    label: "Submitted",
                    value: `${shortDate(policy.submittedOn!)} (${daysAgo(policy.submittedOn!)}d ago)`,
                  },
                  { label: "Scope", value: policy.scope },
                  {
                    label: "Cases affected",
                    value: policy.impact.casesAffected.toLocaleString("en-PK"),
                  },
                ]}
              />
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
