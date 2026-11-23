"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowLeft, Lock } from "lucide-react";
import { Notice, Panel, QueryState } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { useSession } from "@/app/providers";
import { ApiError } from "@/lib/api/error";
import { can } from "@/lib/auth/policy";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { TabSet } from "@/components/workspace/tabs";
import { DetailList, Timeline } from "@/components/workspace/timeline";
import { useCase, useCaseMutation } from "@/lib/collections/hooks";
import {
  DECISION_DONE,
  STATE_LABEL,
  bucketLabel,
  decisionBody,
  latestRecoveryEscalation,
  referralState,
  validateDecision,
  type Decision,
} from "@/lib/collections/recovery";
import type { CaseDetail } from "@/lib/collections/types";
import { productLine } from "@/lib/products";
import {
  Chip,
  dateTime,
  day,
  label,
  money,
} from "@/features/collections/common";

export function ReferralDossier({ id }: { id: string }) {
  const query = useCase(id);
  const lostAccess =
    query.error instanceof ApiError && query.error.status === 403;
  return (
    <>
      <Link href="/recovery-review/referrals" className="ws-back">
        <ArrowLeft size={14} /> Back to referrals
      </Link>
      {lostAccess ? (
        <div className="error-state" role="alert">
          <Lock />
          <h3>You no longer have access to this referral</h3>
          <p>
            It may have been returned to the collections team, or it is outside
            your IAM scope.
          </p>
          <Link className="btn btn-outline" href="/recovery-review/referrals">
            Back to referrals
          </Link>
        </div>
      ) : (
        <QueryState query={query}>
          {query.data && <Body c={query.data} />}
        </QueryState>
      )}
    </>
  );
}

function Body({ c }: { c: CaseDetail }) {
  const session = useSession();
  const router = useRouter();
  const mutate = useCaseMutation();
  const [note, setNote] = useState("");
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [message, setMessage] = useState("");
  const state = referralState(c.status);
  const esc = latestRecoveryEscalation(c.escalations);
  const mayDecide = can(session, "recovery.review");
  const f = c.financial;

  function decide(decision: Decision) {
    const bad = validateDecision(note);
    setProblem(bad);
    if (bad) return;
    mutate.mutate(
      {
        path: `cases/${c.case_id}/recovery-review`,
        body: decisionBody(decision, note),
        method: "POST",
      },
      {
        onSuccess: () => {
          setNote("");
          setAsking(false);
          setMessage(DECISION_DONE[decision]);
          if (decision === "RETURN")
            router.replace("/recovery-review/referrals"); // it left this officer's portfolio
        },
      },
    );
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            {c.case_number} · {c.account.account_number}
          </div>
          <h1>{c.customer.display_name}</h1>
          <p>
            {productLine(c.account, label(c.account.product_category))} ·{" "}
            <span className="mono">{c.customer.customer_ref}</span> · from team{" "}
            {esc?.from_team_id ?? "—"}
          </p>
        </div>
        <div className="page-actions ws-actions">
          {state && (
            <span className="badge badge-amber">{STATE_LABEL[state]}</span>
          )}
          <Chip value={c.priority} />
        </div>
      </div>
      <Notice message={message} error={mutate.error} />
      <KpiGrid>
        <Kpi
          label="Overdue amount"
          value={money(f.overdue_amount)}
          icon="wallet"
          tone="warn"
        />
        <Kpi
          label="Days past due"
          value={f.dpd}
          icon="alert"
          hint={bucketLabel(f.bucket)}
        />
        <Kpi
          label="Outstanding"
          value={
            f.outstanding_balance == null ? "n/a" : money(f.outstanding_balance)
          }
          icon="bank"
          hint={f.balance_as_of ? `as of ${day(f.balance_as_of)}` : undefined}
        />
      </KpiGrid>
      <Panel
        title="Why this was referred"
        description={
          esc
            ? `${label(esc.destination_type)} · ${dateTime(esc.escalated_at)}`
            : undefined
        }
      >
        <div className="ws-pad">{esc?.reason ?? "No reason was recorded."}</div>
      </Panel>
      {mayDecide && state && (
        <Panel
          title="Your decision"
          description={
            state === "AWAITING"
              ? "Accept the referral to take the case on, or return it to collections. A note is required and is audited. This starts no legal or recovery action."
              : "You accepted this referral. You can still return it to collections with a note."
          }
        >
          <div className="ws-pad ws-stack">
            <div className="field">
              <label htmlFor="note">Note (required)</label>
              <textarea
                id="note"
                value={note}
                rows={3}
                maxLength={400}
                onChange={(e) => setNote(e.target.value)}
                aria-invalid={!!problem}
                aria-describedby={problem ? "note-error" : undefined}
              />
              {problem && (
                <span className="field-error" id="note-error" role="alert">
                  {problem}
                </span>
              )}
            </div>
            {asking ? (
              <div className="ws-callout ws-callout-warn" role="alert">
                <div>
                  <strong>Return this case to the collections team?</strong> You
                  lose access to it and the team queue gets it back.
                  <div className="ws-actions" style={{ marginTop: 10 }}>
                    <Button
                      variant="destructive"
                      disabled={mutate.isPending}
                      onClick={() => decide("RETURN")}
                    >
                      {mutate.isPending ? "Working…" : "Yes, return it"}
                    </Button>
                    <Button
                      variant="outline"
                      disabled={mutate.isPending}
                      onClick={() => setAsking(false)}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="ws-actions">
                {state === "AWAITING" && (
                  <Button
                    disabled={mutate.isPending}
                    onClick={() => decide("ACCEPT")}
                  >
                    {mutate.isPending ? "Working…" : "Accept referral"}
                  </Button>
                )}
                <Button
                  variant="outline"
                  disabled={mutate.isPending}
                  onClick={() => setAsking(true)}
                >
                  Return to collections
                </Button>
              </div>
            )}
          </div>
        </Panel>
      )}
      {!mayDecide && (
        <div className="ws-callout" role="status">
          <div>You can read this referral but not decide it.</div>
        </div>
      )}
      <TabSet
        label="Referral file"
        tabs={[
          {
            id: "history",
            label: "Collections history",
            count: c.interactions.length,
            content:
              c.interactions.length === 0 ? (
                <div className="ws-pad ws-muted">
                  No customer contact was recorded.
                </div>
              ) : (
                <div className="ws-pad">
                  <Timeline
                    items={c.interactions.map((i) => ({
                      id: i.interaction_id,
                      when: dateTime(i.contacted_at),
                      title: `${label(i.channel)} · ${label(i.outcome)}`,
                      detail: i.notes ?? undefined,
                    }))}
                  />
                </div>
              ),
          },
          {
            id: "ptps",
            label: "Promises",
            count: c.ptps.length,
            content:
              c.ptps.length === 0 ? (
                <div className="ws-pad ws-muted">
                  The customer made no promise to pay.
                </div>
              ) : (
                <div className="ws-pad">
                  <DetailList
                    items={c.ptps.map((p) => ({
                      label: `${money(p.promised_amount)} due ${day(p.promise_date)}`,
                      value: <Chip value={p.status} />,
                    }))}
                  />
                </div>
              ),
          },
          {
            id: "escalations",
            label: "Escalations",
            count: c.escalations.length,
            content: (
              <div className="ws-pad">
                <Timeline
                  items={c.escalations.map((e) => ({
                    id: e.escalation_id,
                    when: dateTime(e.escalated_at),
                    title: `${label(e.destination_type)}${e.from_team_id ? ` · from ${e.from_team_id}` : ""}`,
                    detail: e.reason,
                  }))}
                />
              </div>
            ),
          },
        ]}
      />
    </>
  );
}
