"use client";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/shared";
import { useDefinitions } from "@/lib/policy-strategy/hooks";
import {
  ACTIONS,
  DESTINATIONS,
  FIELD_KINDS,
  OPERATORS,
  PRIORITIES,
  cleanOutcome,
  emptyRule,
  fromRows,
  showValue,
  toRows,
  type Rule,
  type Row,
} from "./rule-model";

/**
 * Structured rule editor. Rules are data: each condition is a field / operator / value row chosen from the service's allow-list (no
 * free-form expressions exist), combined with AND. Anything more elaborate (OR groups, parameters, allowed/restricted actions) is edited
 * as JSON per rule; the service validates both identically and reports every problem.
 */
export function RuleEditor({
  rules,
  onChange,
  disabled,
}: {
  rules: Rule[];
  onChange: (rules: Rule[]) => void;
  disabled?: boolean;
}) {
  const defs = useDefinitions();
  const set = (i: number, r: Rule) =>
    onChange(rules.map((x, j) => (j === i ? r : x)));
  return (
    <div className="ws-stack">
      {rules.map((r, i) => (
        <RuleCard
          key={i}
          rule={r}
          strategies={defs.data?.map((d) => d.code) ?? []}
          disabled={disabled}
          onChange={(nr) => set(i, nr)}
          onRemove={() => onChange(rules.filter((_, j) => j !== i))}
        />
      ))}
      {!disabled && (
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onChange([...rules, emptyRule(rules.length + 1)])}
          >
            <Plus size={14} /> Add rule
          </Button>
        </div>
      )}
    </div>
  );
}

function RuleCard({
  rule,
  strategies,
  disabled,
  onChange,
  onRemove,
}: {
  rule: Rule;
  strategies: string[];
  disabled?: boolean;
  onChange: (r: Rule) => void;
  onRemove: () => void;
}) {
  const rows = toRows(rule.condition);
  const [advanced, setAdvanced] = useState(rows === null);
  const [json, setJson] = useState(JSON.stringify(rule, null, 2));
  const [jsonError, setJsonError] = useState("");
  const out = rule.outcome as Record<string, unknown>;
  const esc = (out.escalation ?? null) as {
    required?: boolean;
    destination?: string;
  } | null;
  const setOut = (patch: Record<string, unknown>) =>
    onChange({ ...rule, outcome: cleanOutcome({ ...out, ...patch }) });
  const setRows = (next: Row[]) =>
    onChange({ ...rule, condition: fromRows(next) });
  const num = (v: string) => (v === "" ? undefined : Number(v));

  return (
    <div className="panel ws-pad ws-stack" data-testid="rule-card">
      <div className="ws-form-2">
        <Field label="Rule code">
          <input
            value={rule.rule_code}
            disabled={disabled}
            onChange={(e) =>
              onChange({ ...rule, rule_code: e.target.value.toUpperCase() })
            }
          />
        </Field>
        <Field label="Name">
          <input
            value={rule.name}
            disabled={disabled}
            onChange={(e) => onChange({ ...rule, name: e.target.value })}
          />
        </Field>
        <Field label="Priority (higher wins)">
          <input
            type="number"
            min={0}
            max={10000}
            value={rule.priority}
            disabled={disabled}
            onChange={(e) =>
              onChange({ ...rule, priority: Number(e.target.value) })
            }
          />
        </Field>
      </div>
      {advanced ? (
        <>
          <Field label="Rule JSON">
            <textarea
              className="mono"
              rows={14}
              value={json}
              disabled={disabled}
              onChange={(e) => {
                setJson(e.target.value);
                try {
                  const parsed = JSON.parse(e.target.value);
                  setJsonError("");
                  onChange(parsed);
                } catch {
                  setJsonError("Not valid JSON yet");
                }
              }}
            />
          </Field>
          {jsonError && <span className="field-error">{jsonError}</span>}
        </>
      ) : (
        <>
          <strong>When all of these are true</strong>
          {(rows ?? []).map((row, i) => (
            <div className="ws-form-2" key={i}>
              <select
                aria-label="Field"
                value={row.field}
                disabled={disabled}
                onChange={(e) =>
                  setRows(
                    (rows ?? []).map((x, j) =>
                      j === i ? { ...x, field: e.target.value } : x,
                    ),
                  )
                }
              >
                {Object.keys(FIELD_KINDS).map((f) => (
                  <option key={f}>{f}</option>
                ))}
              </select>
              <select
                aria-label="Operator"
                value={row.op}
                disabled={disabled}
                onChange={(e) =>
                  setRows(
                    (rows ?? []).map((x, j) =>
                      j === i ? { ...x, op: e.target.value } : x,
                    ),
                  )
                }
              >
                {OPERATORS.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
              <input
                aria-label="Value"
                placeholder={
                  ["in", "not_in", "between"].includes(row.op)
                    ? "comma separated"
                    : "value"
                }
                value={row.value}
                disabled={disabled}
                onChange={(e) =>
                  setRows(
                    (rows ?? []).map((x, j) =>
                      j === i ? { ...x, value: e.target.value } : x,
                    ),
                  )
                }
              />
              {!disabled && (rows ?? []).length > 1 && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Remove condition"
                  onClick={() =>
                    setRows((rows ?? []).filter((_, j) => j !== i))
                  }
                >
                  <Trash2 size={14} />
                </Button>
              )}
            </div>
          ))}
          {!disabled && (
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  setRows([
                    ...(rows ?? []),
                    { field: "dpd", op: "gte", value: "1" },
                  ])
                }
              >
                <Plus size={14} /> Add condition
              </Button>
            </div>
          )}
          <strong>Then recommend</strong>
          <div className="ws-form-2">
            <Field label="Strategy">
              <select
                value={String(out.strategy_code ?? "")}
                disabled={disabled}
                onChange={(e) => setOut({ strategy_code: e.target.value })}
              >
                <option value="">—</option>
                {strategies.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </Field>
            <Field label="Action">
              <select
                value={String(out.recommended_action ?? "")}
                disabled={disabled}
                onChange={(e) => setOut({ recommended_action: e.target.value })}
              >
                <option value="">—</option>
                {ACTIONS.map((a) => (
                  <option key={a}>{a}</option>
                ))}
              </select>
            </Field>
            <Field label="Priority">
              <select
                value={String(out.recommended_priority ?? "")}
                disabled={disabled}
                onChange={(e) =>
                  setOut({ recommended_priority: e.target.value })
                }
              >
                <option value="">—</option>
                {PRIORITIES.map((a) => (
                  <option key={a}>{a}</option>
                ))}
              </select>
            </Field>
            <Field label="Eligible">
              <select
                value={out.eligible === undefined ? "" : String(out.eligible)}
                disabled={disabled}
                onChange={(e) =>
                  setOut({
                    eligible:
                      e.target.value === ""
                        ? undefined
                        : e.target.value === "true",
                  })
                }
              >
                <option value="">—</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            </Field>
            <Field label="Follow-up from (days)">
              <input
                type="number"
                min={0}
                value={String(out.follow_up_min_days ?? "")}
                disabled={disabled}
                onChange={(e) =>
                  setOut({ follow_up_min_days: num(e.target.value) })
                }
              />
            </Field>
            <Field label="Follow-up to (days)">
              <input
                type="number"
                min={0}
                value={String(out.follow_up_max_days ?? "")}
                disabled={disabled}
                onChange={(e) =>
                  setOut({ follow_up_max_days: num(e.target.value) })
                }
              />
            </Field>
            <Field label="Escalation destination">
              <select
                value={esc?.destination ?? ""}
                disabled={disabled}
                onChange={(e) =>
                  setOut({
                    escalation: e.target.value
                      ? { required: true, destination: e.target.value }
                      : undefined,
                  })
                }
              >
                <option value="">No escalation</option>
                {DESTINATIONS.map((a) => (
                  <option key={a}>{a}</option>
                ))}
              </select>
            </Field>
            <Field label="Reason codes">
              <input
                value={((out.reason_codes as string[] | undefined) ?? []).join(
                  ", ",
                )}
                disabled={disabled}
                placeholder="UPPER_SNAKE_CASE, comma separated"
                onChange={(e) =>
                  setOut({
                    reason_codes: e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
              />
            </Field>
          </div>
          <label className="ws-check">
            <input
              type="checkbox"
              checked={Boolean(out.manual_review)}
              disabled={disabled}
              onChange={(e) =>
                setOut({ manual_review: e.target.checked || undefined })
              }
            />
            Requires manual review
          </label>
          {Object.keys(out).some((k) =>
            ["parameters", "allowed_actions", "restricted_actions"].includes(k),
          ) && (
            <div className="ws-callout">
              <div>
                This rule also sets{" "}
                {Object.keys(out)
                  .filter((k) =>
                    [
                      "parameters",
                      "allowed_actions",
                      "restricted_actions",
                    ].includes(k),
                  )
                  .join(", ")}
                ; use JSON to change them.
              </div>
            </div>
          )}
        </>
      )}
      <div className="ws-actions">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => {
            setJson(JSON.stringify(rule, null, 2));
            setAdvanced(!advanced);
          }}
          disabled={!advanced && rows === null}
        >
          {advanced ? "Back to builder" : "Edit as JSON"}
        </Button>
        {!disabled && (
          <Button
            type="button"
            variant="destructive"
            size="sm"
            onClick={onRemove}
          >
            <Trash2 size={14} /> Remove rule
          </Button>
        )}
      </div>
      <small className="ws-muted mono">
        {showValue(JSON.stringify(rule.condition)).slice(0, 160)}
      </small>
    </div>
  );
}
