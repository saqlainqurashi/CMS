"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  ArrowLeft,
  CalendarClock,
  ChevronsUp,
  Handshake,
  Lock,
  MessageSquarePlus,
  RefreshCw,
  RotateCcw,
  UserRoundPlus,
} from "lucide-react";
import { Notice, Panel, QueryState } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { useSession } from "@/app/providers";
import { ApiError } from "@/lib/api/error";
import { can } from "@/lib/auth/policy";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { TabSet } from "@/components/workspace/tabs";
import { DetailList, Timeline } from "@/components/workspace/timeline";
import { useCase, useCaseMutation, useHistory } from "@/lib/collections/hooks";
import type { CaseDetail } from "@/lib/collections/types";
import { Chip, day, dateTime, label, money } from "./common";
import { productLine } from "@/lib/products";
import {
  AssignDialog,
  CloseDialog,
  EscalateDialog,
  InteractionDialog,
  PtpDialog,
  ReopenDialog,
  TaskDialog,
  TaskDoneDialog,
} from "./forms";

import { CommunicationHistory } from "@/features/communications/workspace";
import { StrategyPanel } from "./strategy-panel";

type Dialog =
  | "assign"
  | "interaction"
  | "ptp"
  | "task"
  | "escalate"
  | "close"
  | "reopen"
  | null;

export function CaseDetailView({ id }: { id: string }) {
  const query = useCase(id);
  const lostAccess =
    query.error instanceof ApiError && query.error.status === 403;
  return (
    <>
      <Link href="/collections/cases" className="ws-back">
        <ArrowLeft size={14} /> Back to work queues
      </Link>
      {lostAccess ? (
        <div className="error-state" role="alert">
          <Lock />
          <h3>You no longer have access to this case</h3>
          <p>
            It may have been reassigned or escalated to another team, or it is
            outside your IAM scope.
          </p>
          <Link className="btn btn-outline" href="/collections/cases">
            Back to work queues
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
  const [dialog, setDialog] = useState<Dialog>(null);
  const [done, setDone] = useState<{ id: string; title: string } | null>(null);
  const [message, setMessage] = useState("");
  const [confirmPayment, setConfirmPayment] = useState<string | null>(null);
  const history = useHistory(c.case_id, true);
  const mutate = useCaseMutation();
  const closed = c.status === "CLOSED";
  const ok = (m: string) => setMessage(m);
  const open = (d: Dialog) => () => {
    setMessage("");
    setDialog(d);
  };
  const on = (d: Dialog) => ({
    c,
    open: dialog === d,
    onOpenChange: (o: boolean) => !o && setDialog(null),
    onDone: ok,
  });
  const f = c.financial;
  const run = (
    path: string,
    body: unknown,
    text: string,
    method: "POST" | "PATCH" = "POST",
  ) => mutate.mutate({ path, body, method }, { onSuccess: () => ok(text) });
  const today = new Date().toISOString().slice(0, 10);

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
            <span className="mono">{c.customer.customer_ref}</span> · team{" "}
            {c.ownership.assigned_team_id ?? "—"}
          </p>
        </div>
        <div className="page-actions ws-actions">
          <Chip value={c.status} />
          <Chip value={c.priority} />
        </div>
      </div>
      <Notice message={message} error={mutate.error} />
      {closed && (
        <div className="ws-callout" role="status">
          <Lock size={16} />
          <div>
            Closed {day(c.closed_at)} ({label(c.closure_reason ?? "")}).{" "}
            {c.reopen_count > 0 && `Reopened ${c.reopen_count}×.`}
          </div>
        </div>
      )}
      {c.cure_detected_at && !closed && (
        <div className="ws-callout" role="status">
          <div>
            The bank reports the arrears cleared. Close the case as cured to
            finish.
          </div>
        </div>
      )}
      <div className="ws-actions" style={{ marginBottom: 20 }}>
        {!closed && can(session, "case.interaction.create") && (
          <Button onClick={open("interaction")}>
            <MessageSquarePlus size={16} /> Record interaction
          </Button>
        )}
        {!closed && can(session, "ptp.create") && (
          <Button variant="outline" onClick={open("ptp")}>
            <Handshake size={16} /> Promise to pay
          </Button>
        )}
        {!closed && can(session, "case.task.manage") && (
          <Button variant="outline" onClick={open("task")}>
            <CalendarClock size={16} /> Schedule follow-up
          </Button>
        )}
        {!closed && can(session, "case.assign") && (
          <Button variant="outline" onClick={open("assign")}>
            <UserRoundPlus size={16} /> Assign
          </Button>
        )}
        {!closed &&
          c.status !== "ESCALATED" &&
          can(session, "case.escalate") && (
            <Button variant="outline" onClick={open("escalate")}>
              <ChevronsUp size={16} /> Escalate
            </Button>
          )}
        {c.status === "ESCALATED" && can(session, "case.update") && (
          <Button
            variant="outline"
            disabled={mutate.isPending}
            onClick={() =>
              run(
                `cases/${c.case_id}`,
                { status: "IN_PROGRESS", reason: "Accepted escalation" },
                "Escalation accepted.",
                "PATCH",
              )
            }
          >
            Take over
          </Button>
        )}
        {!closed && can(session, "case.update") && (
          <Button
            variant="ghost"
            disabled={mutate.isPending}
            onClick={() =>
              run(
                `cases/${c.case_id}/reconcile`,
                {},
                "Refreshed from the bank's current state.",
              )
            }
          >
            <RefreshCw size={16} /> Refresh from bank
          </Button>
        )}
        {!closed && can(session, "case.close") && (
          <Button variant="destructive" onClick={open("close")}>
            Close case
          </Button>
        )}
        {closed && can(session, "case.reopen") && (
          <Button onClick={open("reopen")}>
            <RotateCcw size={16} /> Reopen
          </Button>
        )}
      </div>

      <KpiGrid>
        <Kpi
          label="Days past due"
          value={f.dpd}
          tone={f.dpd > 60 ? "bad" : f.dpd > 30 ? "warn" : "default"}
          hint={label(f.bucket)}
        />
        <Kpi
          label="Overdue"
          value={money(f.overdue_amount, c.account.currency)}
          icon="wallet"
          tone="warn"
          hint={`bank state as of ${day(f.financial_as_of)}`}
        />
        <Kpi
          label="Outstanding"
          value={money(f.outstanding_balance, c.account.currency)}
          icon="bank"
          hint={
            f.balance_as_of
              ? `balance as of ${day(f.balance_as_of)}`
              : "no balance snapshot"
          }
        />
        <Kpi
          label="Next follow-up"
          value={day(c.next_followup_at)}
          icon="tasks"
          hint={
            c.next_followup_at ? dateTime(c.next_followup_at) : "none scheduled"
          }
        />
        <Kpi
          label="Opened"
          value={day(c.opened_at)}
          hint={`${label(c.opening_source)} · policy ${c.policy_version}`}
        />
      </KpiGrid>

      {!closed && <StrategyPanel caseId={c.case_id} />}

      <div className="ws-grid-21">
        <TabSet
          label="Case details"
          tabs={[
            {
              id: "interactions",
              label: "Interactions",
              count: c.interactions.length,
              content: (
                <Panel title="Contact history" description="Newest first">
                  <div className="ws-pad">
                    {c.interactions.length === 0 ? (
                      <p className="ws-muted">No interactions recorded yet.</p>
                    ) : (
                      <Timeline
                        items={c.interactions.map((i) => ({
                          id: i.interaction_id,
                          title: `${label(i.channel)} · ${label(i.outcome)}`,
                          detail: i.notes ?? undefined,
                          when: dateTime(i.contacted_at),
                          meta: i.next_follow_up_at
                            ? `next ${dateTime(i.next_follow_up_at)}`
                            : undefined,
                          tone:
                            i.outcome === "PROMISE_OBTAINED"
                              ? "good"
                              : i.outcome === "AMOUNT_DISPUTED" ||
                                  i.outcome === "REFUSED_TO_PAY"
                                ? "bad"
                                : "info",
                        }))}
                      />
                    )}
                  </div>
                </Panel>
              ),
            },
            {
              id: "ptp",
              label: "Promises",
              count: c.ptps.length,
              content: (
                <Panel
                  title="Promises to pay"
                  description={
                    c.demo_payments_enabled
                      ? "Demo payment confirmation is available. Synthetic receipts update promises only; bank balances stay unchanged."
                      : "Outcome is evaluated from authoritative posted payments"
                  }
                >
                  {c.ptps.length === 0 ? (
                    <div className="ws-pad ws-muted">No promises yet.</div>
                  ) : (
                    c.ptps.map((p) => (
                      <div className="ws-list-row" key={p.ptp_id}>
                        <div>
                          <strong>
                            {money(p.promised_amount, c.account.currency)}
                          </strong>{" "}
                          by {day(p.promise_date)}
                          <p>
                            Paid so far{" "}
                            {money(p.fulfilled_amount, c.account.currency)}
                            {p.fulfillment_date
                              ? ` · fulfilled ${day(p.fulfillment_date)}`
                              : ""}
                            {p.status_reason
                              ? ` · ${label(p.status_reason)}`
                              : ""}
                            {p.evaluated_as_of
                              ? ` · evaluated as of ${day(p.evaluated_as_of)}`
                              : ""}
                          </p>
                        </div>
                        <span
                          className="ws-actions"
                          style={{ alignItems: "center" }}
                        >
                          <Chip value={p.status} />
                          {Number(p.demo_received_amount ?? 0) > 0 && (
                            <span>Demo payment received</span>
                          )}
                          {c.demo_payments_enabled &&
                            p.status === "ACTIVE" &&
                            !closed &&
                            can(session, "ptp.update") &&
                            (confirmPayment === p.ptp_id ? (
                              <span
                                role="group"
                                aria-label="Confirm demo payment"
                              >
                                <span>
                                  Record a synthetic payment for the remaining
                                  promised amount? Bank balances stay unchanged.
                                </span>
                                <Button
                                  size="sm"
                                  disabled={mutate.isPending}
                                  onClick={() => {
                                    mutate.mutate(
                                      {
                                        path: `ptps/${p.ptp_id}/demo-payment`,
                                        body: {},
                                        method: "POST",
                                      },
                                      {
                                        onSuccess: () => {
                                          setConfirmPayment(null);
                                          ok(
                                            "Demo payment received. Promise updated.",
                                          );
                                        },
                                      },
                                    );
                                  }}
                                >
                                  Yes, confirm demo payment
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  disabled={mutate.isPending}
                                  onClick={() => setConfirmPayment(null)}
                                >
                                  Cancel confirmation
                                </Button>
                              </span>
                            ) : (
                              <Button
                                size="sm"
                                disabled={mutate.isPending}
                                onClick={() => setConfirmPayment(p.ptp_id)}
                              >
                                Confirm payment received (demo)
                              </Button>
                            ))}
                          {p.status === "ACTIVE" &&
                            !closed &&
                            can(session, "ptp.update") && (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={mutate.isPending}
                                onClick={() =>
                                  run(
                                    `ptps/${p.ptp_id}`,
                                    { cancel_reason: "Cancelled by agent" },
                                    "Promise cancelled.",
                                    "PATCH",
                                  )
                                }
                              >
                                Cancel
                              </Button>
                            )}
                        </span>
                      </div>
                    ))
                  )}
                </Panel>
              ),
            },
            {
              id: "tasks",
              label: "Tasks",
              count: c.tasks.filter((t) => t.status === "PENDING").length,
              content: (
                <Panel title="Follow-up tasks">
                  {c.tasks.length === 0 ? (
                    <div className="ws-pad ws-muted">
                      No follow-ups scheduled.
                    </div>
                  ) : (
                    c.tasks.map((t) => (
                      <div className="ws-list-row" key={t.task_id}>
                        <div>
                          <strong
                            className={
                              t.status !== "PENDING" ? "ws-done" : undefined
                            }
                          >
                            {t.title}
                          </strong>
                          <p>
                            {label(t.task_type)} · due {dateTime(t.due_at)}
                            {t.is_overdue ? " · overdue" : ""}
                            {t.outcome ? ` · ${t.outcome}` : ""}
                          </p>
                        </div>
                        <span
                          className="ws-actions"
                          style={{ alignItems: "center" }}
                        >
                          <Chip
                            value={t.is_overdue ? "OVERDUE" : t.status}
                            tone={t.is_overdue ? "red" : undefined}
                          />
                          {t.status === "PENDING" &&
                            can(session, "case.task.manage") && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() =>
                                  setDone({ id: t.task_id, title: t.title })
                                }
                              >
                                Complete
                              </Button>
                            )}
                        </span>
                      </div>
                    ))
                  )}
                </Panel>
              ),
            },
            {
              id: "ownership",
              label: "Assignment & escalation",
              content: (
                <div className="ws-stack">
                  <Panel title="Assignment history">
                    <div className="ws-pad">
                      <Timeline
                        items={c.assignments.map((a) => ({
                          id: a.id,
                          title: label(a.assignment_type),
                          detail: a.reason ?? undefined,
                          when: dateTime(a.assigned_at),
                          meta: `${a.assigned_user_id ? (a.assigned_user_id === session.id ? "to you" : "to a user") : "to the team queue"}${a.assigned_team_id ? ` · ${a.assigned_team_id}` : ""}`,
                        }))}
                      />
                    </div>
                  </Panel>
                  <Panel title="Escalations">
                    {c.escalations.length === 0 ? (
                      <div className="ws-pad ws-muted">Never escalated.</div>
                    ) : (
                      <div className="ws-pad">
                        <Timeline
                          items={c.escalations.map((e) => ({
                            id: e.escalation_id,
                            title: `To ${label(e.destination_type)}`,
                            detail: e.reason,
                            when: dateTime(e.escalated_at),
                            meta: `${label(e.previous_status)} → ${label(e.resulting_status)}`,
                            tone: "warn",
                          }))}
                        />
                      </div>
                    )}
                  </Panel>
                </div>
              ),
            },
            {
              id: "communications",
              label: "Communications",
              content: <CommunicationHistory caseId={c.case_id} />,
            },
            {
              id: "history",
              label: "Audit history",
              content: (
                <Panel
                  title="Lifecycle & audit trail"
                  description="Append-only; who did what, when"
                >
                  <div className="ws-pad">
                    <QueryState query={history}>
                      {history.data && (
                        <Timeline
                          items={history.data.audit.map((a) => ({
                            id: String(a.id),
                            title: label(a.action.replace(".", " · ")),
                            detail:
                              a.outcome !== "SUCCESS"
                                ? `${label(a.outcome)}`
                                : undefined,
                            when: dateTime(a.occurred_at),
                            meta: `${a.actor_type.toLowerCase()}${a.source_event_id ? ` · event ${a.source_event_id}` : ""}`,
                            tone: a.outcome === "DENIED" ? "bad" : "info",
                          }))}
                        />
                      )}
                    </QueryState>
                  </div>
                </Panel>
              ),
            },
          ]}
        />
        <div className="ws-stack">
          <Panel title="Account">
            <div className="ws-pad">
              <DetailList
                items={[
                  {
                    label: "Account",
                    value: (
                      <span className="mono">{c.account.account_number}</span>
                    ),
                  },
                  {
                    label: "Product",
                    value: productLine(
                      c.account,
                      label(c.account.product_category),
                    ),
                  },
                  {
                    label: "Bank branch",
                    value: c.account.bank_branch_code ?? "—",
                  },
                  {
                    label: "Delinquency snapshot",
                    value: day(f.delinquency_snapshot_date),
                  },
                  { label: "Synced", value: dateTime(f.synced_at) },
                ]}
              />
            </div>
          </Panel>
          <Panel title="Ownership">
            <div className="ws-pad">
              <DetailList
                items={[
                  {
                    label: "Assigned to",
                    value: c.ownership.assigned_user_id
                      ? c.ownership.assigned_user_id === session.id
                        ? "You"
                        : "A team member"
                      : "Unassigned",
                  },
                  { label: "Team", value: c.ownership.assigned_team_id ?? "—" },
                  { label: "Branch", value: c.ownership.branch_id ?? "—" },
                  { label: "Region", value: c.ownership.region_id ?? "—" },
                  {
                    label: "Portfolio",
                    value: c.ownership.portfolio_id ?? "—",
                  },
                ]}
              />
            </div>
          </Panel>
        </div>
      </div>

      <AssignDialog {...on("assign")} />
      <InteractionDialog {...on("interaction")} />
      <PtpDialog {...on("ptp")} today={today} />
      <TaskDialog {...on("task")} />
      <EscalateDialog
        {...on("escalate")}
        onDone={() => router.push("/collections/cases")}
      />
      <CloseDialog {...on("close")} />
      <ReopenDialog {...on("reopen")} />
      {done && (
        <TaskDoneDialog
          taskId={done.id}
          title={done.title}
          open
          onOpenChange={(o) => !o && setDone(null)}
          onDone={ok}
        />
      )}
    </>
  );
}
