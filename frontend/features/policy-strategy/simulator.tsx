"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { policyApi } from "@/lib/policy-strategy/client";
import {
  usePolicies,
  usePolicyMutation,
  useVersions,
} from "@/lib/policy-strategy/hooks";
import type { SimulationReport, Summary2 } from "@/lib/policy-strategy/types";
import { ErrorDetails, StatusBadge, label } from "./common";

const OUTCOMES = [
  "CUSTOMER_CONTACTED",
  "NO_ANSWER",
  "WRONG_NUMBER",
  "CALLBACK_REQUESTED",
  "PROMISE_OBTAINED",
  "AMOUNT_DISPUTED",
  "HARDSHIP_REPORTED",
  "REFUSED_TO_PAY",
  "LEFT_MESSAGE",
];
const list = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

export function Simulator() {
  const policies = usePolicies({ limit: 200 });
  const [policyId, setPolicyId] = useState("");
  const versions = useVersions(policyId);
  const [versionNo, setVersionNo] = useState("");
  const [compare, setCompare] = useState("");
  const [mode, setMode] = useState<"single" | "grid">("single");
  const [f, setF] = useState<Record<string, string>>({ dpd: "45" });
  const [grid, setGrid] = useState({ dpd: "10, 45, 95", product: "" });
  const [trace, setTrace] = useState(true);
  const set = (k: string, v: string) => setF({ ...f, [k]: v });
  const run = usePolicyMutation((body: unknown) => policyApi.simulate(body));

  const facts = () => {
    const out: Record<string, unknown> = {};
    for (const k of [
      "dpd",
      "contact_attempts",
      "failed_contact_attempts",
      "broken_ptp_count",
    ])
      if (f[k]) out[k] = Number(f[k]);
    for (const k of [
      "overdue_amount",
      "outstanding_balance",
      "product_category",
      "last_contact_outcome",
      "risk_class",
    ])
      if (f[k]) out[k] = f[k];
    if (f.hardship_indicator)
      out.hardship_indicator = f.hardship_indicator === "true";
    if (f.has_active_ptp) out.has_active_ptp = f.has_active_ptp === "true";
    return out;
  };
  const submit = () => {
    const body: Record<string, unknown> = {
      policy_id: policyId,
      include_trace: trace,
    };
    if (versionNo) body.version_no = Number(versionNo);
    if (compare === "active") body.compare_to_active = true;
    else if (compare) body.compare_version_no = Number(compare);
    if (mode === "single") body.cases = [facts()];
    else
      body.grid = {
        dpd: list(grid.dpd).map(Number),
        ...(grid.product ? { product_category: list(grid.product) } : {}),
      };
    run.mutate(body);
  };

  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Strategy simulator"
        description="Dry-run a draft, submitted, approved or active version against synthetic cases. Nothing is changed: no case, message, payment or escalation is created. Facts you leave blank are treated as unknown, never guessed."
      />
      <Panel title="Scenario">
        <div className="ws-pad ws-stack">
          <QueryState query={policies}>
            <div className="ws-form-2">
              <Field label="Policy">
                <select
                  value={policyId}
                  onChange={(e) => {
                    setPolicyId(e.target.value);
                    setVersionNo("");
                    setCompare("");
                  }}
                >
                  <option value="">Select a policy…</option>
                  {policies.data?.items.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.policy_code} — {p.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Version to simulate">
                <select
                  value={versionNo}
                  onChange={(e) => setVersionNo(e.target.value)}
                  disabled={!policyId}
                >
                  <option value="">Latest</option>
                  {versions.data?.map((v) => (
                    <option key={v.version_no} value={v.version_no}>
                      v{v.version_no} · {v.status}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Compare with">
                <select
                  value={compare}
                  onChange={(e) => setCompare(e.target.value)}
                  disabled={!policyId}
                >
                  <option value="">No comparison</option>
                  <option value="active">Active version</option>
                  {versions.data?.map((v) => (
                    <option key={v.version_no} value={v.version_no}>
                      v{v.version_no} · {v.status}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </QueryState>
          <div className="ws-actions" role="group" aria-label="Case input">
            <Button
              variant={mode === "single" ? "default" : "outline"}
              size="sm"
              onClick={() => setMode("single")}
            >
              One case
            </Button>
            <Button
              variant={mode === "grid" ? "default" : "outline"}
              size="sm"
              onClick={() => setMode("grid")}
            >
              Batch (grid)
            </Button>
          </div>
          {mode === "single" ? (
            <div className="ws-form-2">
              <Field label="DPD">
                <input
                  type="number"
                  min={0}
                  value={f.dpd ?? ""}
                  onChange={(e) => set("dpd", e.target.value)}
                />
              </Field>
              <Field label="Overdue amount">
                <input
                  inputMode="decimal"
                  placeholder="e.g. 1500.00"
                  value={f.overdue_amount ?? ""}
                  onChange={(e) => set("overdue_amount", e.target.value)}
                />
              </Field>
              <Field label="Outstanding balance">
                <input
                  inputMode="decimal"
                  value={f.outstanding_balance ?? ""}
                  onChange={(e) => set("outstanding_balance", e.target.value)}
                />
              </Field>
              <Field label="Product category">
                <input
                  placeholder="PERSONAL_LOAN"
                  value={f.product_category ?? ""}
                  onChange={(e) => set("product_category", e.target.value)}
                />
              </Field>
              <Field label="Contact attempts">
                <input
                  type="number"
                  min={0}
                  value={f.contact_attempts ?? ""}
                  onChange={(e) => set("contact_attempts", e.target.value)}
                />
              </Field>
              <Field label="Failed contact attempts">
                <input
                  type="number"
                  min={0}
                  value={f.failed_contact_attempts ?? ""}
                  onChange={(e) =>
                    set("failed_contact_attempts", e.target.value)
                  }
                />
              </Field>
              <Field label="Broken PTPs">
                <input
                  type="number"
                  min={0}
                  value={f.broken_ptp_count ?? ""}
                  onChange={(e) => set("broken_ptp_count", e.target.value)}
                />
              </Field>
              <Field label="Last contact outcome">
                <select
                  value={f.last_contact_outcome ?? ""}
                  onChange={(e) => set("last_contact_outcome", e.target.value)}
                >
                  <option value="">Unknown</option>
                  {OUTCOMES.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
              </Field>
              <Field label="Hardship indicator">
                <select
                  value={f.hardship_indicator ?? ""}
                  onChange={(e) => set("hardship_indicator", e.target.value)}
                >
                  <option value="">Unknown</option>
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </select>
              </Field>
              <Field label="Active PTP">
                <select
                  value={f.has_active_ptp ?? ""}
                  onChange={(e) => set("has_active_ptp", e.target.value)}
                >
                  <option value="">Unknown</option>
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </select>
              </Field>
            </div>
          ) : (
            <div className="ws-form-2">
              <Field label="DPD values (comma separated)">
                <input
                  value={grid.dpd}
                  onChange={(e) => setGrid({ ...grid, dpd: e.target.value })}
                />
              </Field>
              <Field label="Product categories (optional)">
                <input
                  value={grid.product}
                  placeholder="PERSONAL_LOAN, CREDIT_CARD"
                  onChange={(e) =>
                    setGrid({ ...grid, product: e.target.value })
                  }
                />
              </Field>
            </div>
          )}
          <label className="ws-check">
            <input
              type="checkbox"
              checked={trace}
              onChange={(e) => setTrace(e.target.checked)}
            />
            Show which conditions matched
          </label>
          <ErrorDetails error={run.error} />
          <div>
            <Button onClick={submit} disabled={!policyId || run.isPending}>
              {run.isPending ? "Simulating…" : "Run simulation"}
            </Button>
          </div>
        </div>
      </Panel>
      {run.data && <Report r={run.data} />}
    </>
  );
}

function Dist({ title, d }: { title: string; d: Record<string, number> }) {
  const entries = Object.entries(d);
  return (
    <div>
      <strong>{title}</strong>
      {entries.length === 0 ? (
        <p className="ws-muted">—</p>
      ) : (
        entries.map(([k, n]) => (
          <div className="ws-list-row" key={k}>
            <span>{label(k)}</span>
            <strong className="ws-num">{n}</strong>
          </div>
        ))
      )}
    </div>
  );
}

function Distributions({ s }: { s: Summary2 }) {
  return (
    <div className="ws-grid-3">
      <Dist title="Outcome status" d={s.status_counts} />
      <Dist title="Strategy" d={s.strategy_distribution} />
      <Dist title="Priority" d={s.priority_distribution} />
      <Dist title="Action" d={s.action_distribution} />
      <Dist title="Matched rule" d={s.matched_rule_breakdown} />
      <Dist
        title="Escalation"
        d={{
          recommended: s.escalation_counts.recommended,
          not_recommended: s.escalation_counts.not_recommended,
        }}
      />
    </div>
  );
}

function Report({ r }: { r: SimulationReport }) {
  const results = r.results as (SimulationReport["results"][number] & {
    trace?: {
      rule_code: string;
      result: string;
      conditions: {
        field: string;
        op: string;
        expected: unknown;
        actual: unknown;
        result: string;
      }[];
    }[];
  })[];
  return (
    <>
      <Panel
        title={`Result · ${r.policy_code} v${r.version_no}`}
        description={`${r.case_count} synthetic case(s) · business date ${r.business_date} · simulation ${r.simulation_id.slice(0, 8)}`}
        action={<StatusBadge status={r.version_status as never} />}
      >
        <div className="ws-pad ws-stack">
          {!r.validation.valid && (
            <div className="ws-callout ws-callout-bad">
              <div>
                This version has validation errors:{" "}
                {r.validation.errors.map((e) => e.message).join("; ")}
              </div>
            </div>
          )}
          <Distributions s={r.summary} />
        </div>
      </Panel>
      {r.comparison && (
        <Panel
          title={`Comparison with v${r.comparison.compared_version_no}`}
          description={`${r.comparison.changed_count} of ${r.case_count} outcomes change`}
        >
          <div className="ws-pad ws-stack">
            {r.comparison.changes.length === 0 ? (
              <p className="ws-muted">No outcome changes for these cases.</p>
            ) : (
              r.comparison.changes.map((c) => (
                <div className="ws-callout" key={c.index}>
                  <div>
                    <strong>Case {c.index + 1}</strong>{" "}
                    <span className="mono">{JSON.stringify(c.input)}</span>
                    <p>{c.explanation}</p>
                  </div>
                </div>
              ))
            )}
          </div>
        </Panel>
      )}
      <Panel
        title="Cases"
        description="Recommended strategy and the explanation for each case"
      >
        <div className="table-scroll">
          <table aria-label="Simulation results">
            <thead>
              <tr>
                <th>#</th>
                <th>INPUT</th>
                <th>STATUS</th>
                <th>STRATEGY / ACTION</th>
                <th>PRIORITY</th>
                <th>WHY</th>
              </tr>
            </thead>
            <tbody>
              {results.map((c) => (
                <tr key={c.index}>
                  <td>{c.index + 1}</td>
                  <td className="mono">{JSON.stringify(c.input)}</td>
                  <td>{label(c.status)}</td>
                  <td>
                    {[c.strategy_code, c.recommended_action]
                      .filter(Boolean)
                      .join(" / ") || "—"}
                    {c.escalation_required ? " · escalate" : ""}
                  </td>
                  <td>{c.recommended_priority ?? "—"}</td>
                  <td>
                    {c.explanation}
                    {c.missing_fields.length > 0 && (
                      <small> (needs: {c.missing_fields.join(", ")})</small>
                    )}
                    {c.trace && (
                      <details>
                        <summary>Conditions</summary>
                        {c.trace.map((t) => (
                          <div key={t.rule_code}>
                            <strong>{t.rule_code}</strong> — {t.result}
                            <ul>
                              {t.conditions.map((x, i) => (
                                <li key={i} className="mono">
                                  {x.field} {x.op} {JSON.stringify(x.expected)}{" "}
                                  (actual{" "}
                                  {x.actual === null
                                    ? "unknown"
                                    : JSON.stringify(x.actual)}
                                  ) → {x.result}
                                </li>
                              ))}
                            </ul>
                          </div>
                        ))}
                      </details>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
