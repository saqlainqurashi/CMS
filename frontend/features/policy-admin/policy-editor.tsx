"use client";
import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  FlaskConical,
  Lock,
  Plus,
  Save,
  Send,
  Trash2,
} from "lucide-react";
import { Field, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { PolicyView } from "@/features/policy/policy-view";
import { ImpactSummary } from "@/features/policy/simulation";
import { FormDialog } from "@/components/workspace/form-dialog";
import { Status } from "@/components/workspace/status";
import { TabSet } from "@/components/workspace/tabs";
import { DetailList } from "@/components/workspace/timeline";
import { useFlash } from "@/components/workspace/use-flash";
import { shortDate } from "@/lib/demo/format";
import type {
  Channel,
  CommRule,
  DpdCondition,
  Policy,
  PolicyStatus,
  Strategy,
  Threshold,
} from "@/lib/demo/policies";

const ACTIONS = [
  "Send SMS reminder",
  "Assign to collection agent",
  "Escalate to supervisor",
  "Refer to recovery / legal",
  "Offer hardship review",
];
const CHANNELS: Channel[] = ["SMS", "Email", "Call", "Letter", "Field visit"];
const SCOPES = [
  "All products",
  "Personal Loan",
  "Credit Card",
  "Asset Finance",
] as const;
const FREQ = ["Daily", "Every 2 days", "Every 3 days", "Weekly"];

function patch<T extends { id: string }>(
  list: T[],
  id: string,
  change: Partial<T>,
) {
  return list.map((x) => (x.id === id ? { ...x, ...change } : x));
}

export function PolicyEditor({ policy }: { policy: Policy }) {
  const [status, setStatus] = useState<PolicyStatus>(policy.status);
  const [conditions, setConditions] = useState<DpdCondition[]>(
    policy.conditions,
  );
  const [strategies, setStrategies] = useState<Strategy[]>(policy.strategies);
  const [comms, setComms] = useState<CommRule[]>(policy.comms);
  const [thresholds, setThresholds] = useState<Threshold[]>(policy.thresholds);
  const [simulated, setSimulated] = useState(false);
  const [submit, setSubmit] = useState(false);
  const { flash, node } = useFlash();
  const editable = status === "Draft" || status === "Rejected";
  const live: Policy = {
    ...policy,
    status,
    conditions,
    strategies,
    comms,
    thresholds,
  };

  const remove = <T extends { id: string }>(
    set: React.Dispatch<React.SetStateAction<T[]>>,
    id: string,
  ) => (
    <Button
      size="icon"
      variant="ghost"
      aria-label="Remove row"
      disabled={!editable}
      onClick={() => set((l) => l.filter((x) => x.id !== id))}
    >
      <Trash2 size={15} />
    </Button>
  );

  const editor = (
    <TabSet
      label="Policy sections"
      tabs={[
        {
          id: "conditions",
          label: "DPD conditions",
          count: conditions.length,
          content: (
            <Panel
              title="DPD conditions"
              description="Define when each rule applies"
              action={
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!editable}
                  onClick={() =>
                    setConditions((l) => [
                      ...l,
                      {
                        id: `c${Date.now()}`,
                        name: "New rule",
                        minDpd: 1,
                        maxDpd: 30,
                        scope: "All products",
                        action: ACTIONS[0],
                      },
                    ])
                  }
                >
                  <Plus size={14} /> Add condition
                </Button>
              }
            >
              <div className="table-scroll">
                <table className="ws-edit" aria-label="DPD conditions">
                  <thead>
                    <tr>
                      <th>RULE</th>
                      <th>MIN DPD</th>
                      <th>MAX DPD</th>
                      <th>SCOPE</th>
                      <th>ACTION</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {conditions.map((c) => (
                      <tr key={c.id}>
                        <td>
                          <input
                            aria-label="Rule name"
                            disabled={!editable}
                            value={c.name}
                            onChange={(e) =>
                              setConditions((l) =>
                                patch(l, c.id, { name: e.target.value }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <input
                            aria-label="Minimum DPD"
                            type="number"
                            disabled={!editable}
                            value={c.minDpd}
                            onChange={(e) =>
                              setConditions((l) =>
                                patch(l, c.id, {
                                  minDpd: Number(e.target.value),
                                }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <input
                            aria-label="Maximum DPD"
                            type="number"
                            disabled={!editable}
                            value={c.maxDpd}
                            onChange={(e) =>
                              setConditions((l) =>
                                patch(l, c.id, {
                                  maxDpd: Number(e.target.value),
                                }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <select
                            aria-label="Scope"
                            disabled={!editable}
                            value={c.scope}
                            onChange={(e) =>
                              setConditions((l) =>
                                patch(l, c.id, {
                                  scope: e.target.value as Policy["scope"],
                                }),
                              )
                            }
                          >
                            {SCOPES.map((s) => (
                              <option key={s}>{s}</option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <select
                            aria-label="Action"
                            disabled={!editable}
                            value={c.action}
                            onChange={(e) =>
                              setConditions((l) =>
                                patch(l, c.id, { action: e.target.value }),
                              )
                            }
                          >
                            {ACTIONS.map((a) => (
                              <option key={a}>{a}</option>
                            ))}
                          </select>
                        </td>
                        <td>{remove(setConditions, c.id)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ),
        },
        {
          id: "strategies",
          label: "Strategies",
          count: strategies.length,
          content: (
            <Panel
              title="Collection strategies"
              description="Approach, channels and cadence per bucket"
            >
              <div className="table-scroll">
                <table className="ws-edit" aria-label="Strategies">
                  <thead>
                    <tr>
                      <th>BUCKET</th>
                      <th>APPROACH</th>
                      <th>CHANNELS</th>
                      <th>FREQUENCY</th>
                    </tr>
                  </thead>
                  <tbody>
                    {strategies.map((s) => (
                      <tr key={s.id}>
                        <td className="nowrap">{s.bucket} DPD</td>
                        <td>
                          <input
                            aria-label="Approach"
                            disabled={!editable}
                            value={s.approach}
                            onChange={(e) =>
                              setStrategies((l) =>
                                patch(l, s.id, { approach: e.target.value }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <div className="ws-chips">
                            {CHANNELS.map((ch) => (
                              <label key={ch}>
                                <input
                                  type="checkbox"
                                  disabled={!editable}
                                  checked={s.channels.includes(ch)}
                                  onChange={(e) =>
                                    setStrategies((l) =>
                                      patch(l, s.id, {
                                        channels: e.target.checked
                                          ? [...s.channels, ch]
                                          : s.channels.filter((x) => x !== ch),
                                      }),
                                    )
                                  }
                                />
                                {ch}
                              </label>
                            ))}
                          </div>
                        </td>
                        <td>
                          <select
                            aria-label="Frequency"
                            disabled={!editable}
                            value={s.frequency}
                            onChange={(e) =>
                              setStrategies((l) =>
                                patch(l, s.id, { frequency: e.target.value }),
                              )
                            }
                          >
                            {FREQ.map((f) => (
                              <option key={f}>{f}</option>
                            ))}
                          </select>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ),
        },
        {
          id: "comms",
          label: "Communication rules",
          count: comms.length,
          content: (
            <Panel
              title="Communication rules"
              description="Trigger, channel, template and contact limits"
              action={
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!editable}
                  onClick={() =>
                    setComms((l) => [
                      ...l,
                      {
                        id: `m${Date.now()}`,
                        trigger: "DPD = 15",
                        channel: "SMS",
                        template: "New template",
                        quietHours: "21:00–08:00",
                        maxPerWeek: 2,
                      },
                    ])
                  }
                >
                  <Plus size={14} /> Add rule
                </Button>
              }
            >
              <div className="table-scroll">
                <table className="ws-edit" aria-label="Communication rules">
                  <thead>
                    <tr>
                      <th>TRIGGER</th>
                      <th>CHANNEL</th>
                      <th>TEMPLATE</th>
                      <th>QUIET HOURS</th>
                      <th>MAX / WEEK</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {comms.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <input
                            aria-label="Trigger"
                            disabled={!editable}
                            value={m.trigger}
                            onChange={(e) =>
                              setComms((l) =>
                                patch(l, m.id, { trigger: e.target.value }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <select
                            aria-label="Channel"
                            disabled={!editable}
                            value={m.channel}
                            onChange={(e) =>
                              setComms((l) =>
                                patch(l, m.id, {
                                  channel: e.target.value as Channel,
                                }),
                              )
                            }
                          >
                            {CHANNELS.map((c) => (
                              <option key={c}>{c}</option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <input
                            aria-label="Template"
                            disabled={!editable}
                            value={m.template}
                            onChange={(e) =>
                              setComms((l) =>
                                patch(l, m.id, { template: e.target.value }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <input
                            aria-label="Quiet hours"
                            disabled={!editable}
                            value={m.quietHours}
                            onChange={(e) =>
                              setComms((l) =>
                                patch(l, m.id, { quietHours: e.target.value }),
                              )
                            }
                          />
                        </td>
                        <td>
                          <input
                            aria-label="Max per week"
                            type="number"
                            disabled={!editable}
                            value={m.maxPerWeek}
                            onChange={(e) =>
                              setComms((l) =>
                                patch(l, m.id, {
                                  maxPerWeek: Number(e.target.value),
                                }),
                              )
                            }
                          />
                        </td>
                        <td>{remove(setComms, m.id)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ),
        },
        {
          id: "thresholds",
          label: "Escalation thresholds",
          count: thresholds.length,
          content: (
            <Panel
              title="Escalation thresholds"
              description="Limits that trigger an escalation or priority change"
            >
              <div className="table-scroll">
                <table className="ws-edit" aria-label="Thresholds">
                  <thead>
                    <tr>
                      <th>THRESHOLD</th>
                      <th>VALUE</th>
                      <th>UNIT</th>
                      <th>ACTION</th>
                    </tr>
                  </thead>
                  <tbody>
                    {thresholds.map((t) => (
                      <tr key={t.id}>
                        <td>
                          <strong>{t.label}</strong>
                        </td>
                        <td>
                          <input
                            aria-label={`${t.label} value`}
                            type="number"
                            disabled={!editable}
                            value={t.value}
                            onChange={(e) =>
                              setThresholds((l) =>
                                patch(l, t.id, {
                                  value: Number(e.target.value),
                                }),
                              )
                            }
                          />
                        </td>
                        <td>{t.unit}</td>
                        <td>{t.action}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ),
        },
        {
          id: "simulate",
          label: "Simulation",
          content: (
            <div className="ws-stack">
              <Panel
                title="Impact simulation"
                description="Estimate the effect on a copy of the current portfolio before submitting"
                action={
                  <Button size="sm" onClick={() => setSimulated(true)}>
                    <FlaskConical size={14} /> Run simulation
                  </Button>
                }
              >
                <div className="ws-pad ws-muted">
                  {simulated
                    ? "Simulation complete. Results are fictional estimates for the demo."
                    : "Run a simulation to see cases affected, recovery and contact volume."}
                </div>
              </Panel>
              {simulated && <ImpactSummary policy={live} />}
            </div>
          ),
        },
      ]}
    />
  );

  return (
    <>
      <Link href="/policy-admin/policies" className="ws-back">
        <ArrowLeft size={14} /> Back to policies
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
          <Status value={status} />
          {editable && (
            <>
              <Button
                variant="outline"
                onClick={() => flash("Draft saved (demo only — not saved).")}
              >
                <Save size={16} /> Save draft
              </Button>
              <Button onClick={() => setSubmit(true)}>
                <Send size={16} /> Submit for approval
              </Button>
            </>
          )}
          {status === "Active" && (
            <Button
              variant="outline"
              onClick={() => {
                setStatus("Draft");
                flash("New draft version created from the active policy.");
              }}
            >
              Create new version
            </Button>
          )}
        </div>
      </div>
      {node}
      {!editable && (
        <div className="ws-callout ws-callout-warn" role="status">
          <Lock size={16} />
          <div>
            {status === "Pending approval"
              ? "This policy is awaiting approval and is locked. You cannot approve your own work."
              : status === "Active"
                ? "This policy is active and read-only. Create a new version to change it."
                : "This policy is read-only."}
          </div>
        </div>
      )}
      {status === "Rejected" && policy.reviews[0] && (
        <div className="ws-callout ws-callout-bad" role="status">
          <div>
            <strong>
              Returned by {policy.reviews[0].by} ·{" "}
              {shortDate(policy.reviews[0].on)}:{" "}
            </strong>
            {policy.reviews[0].comment}
          </div>
        </div>
      )}
      <Panel title="Policy details" className="ws-details">
        <div className="ws-pad">
          <DetailList
            items={[
              { label: "Scope", value: policy.scope },
              { label: "Author", value: policy.author },
              { label: "Last updated", value: shortDate(policy.updatedOn) },
              { label: "Risk rating", value: <Status value={policy.risk} /> },
            ]}
          />
        </div>
      </Panel>
      <div style={{ marginTop: 20 }}>
        {editable ? editor : <PolicyView policy={live} />}
      </div>
      <FormDialog
        open={submit}
        onOpenChange={setSubmit}
        title="Submit for approval"
        description="A Policy Approver will review the changes. The policy is locked while pending."
        submitLabel="Submit"
        onSubmit={() => {
          setStatus("Pending approval");
          flash("Submitted for approval (demo only — nothing was sent).");
        }}
      >
        <Field label="Summary of changes">
          <textarea name="note" placeholder="What changed and why?" />
        </Field>
        <div className="ws-callout">
          <div>
            Submitting does not activate the policy. Only an independent
            approver can do that.
          </div>
        </div>
      </FormDialog>
    </>
  );
}
