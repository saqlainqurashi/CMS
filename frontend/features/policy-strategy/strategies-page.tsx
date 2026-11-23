"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  Field,
  Notice,
  PageHeader,
  Panel,
  QueryState,
} from "@/components/ui/shared";
import { policyApi } from "@/lib/policy-strategy/client";
import { useDefinitions, usePolicyMutation } from "@/lib/policy-strategy/hooks";
import type { StrategyDefinition } from "@/lib/policy-strategy/types";
import { ErrorDetails, usePerms } from "./common";

/**
 * The strategy catalogue: the vocabulary policy rules may recommend (e.g. "Early-stage reminder"). It holds names, never thresholds.
 * A strategy can be renamed or retired; one that a draft, submitted, approved or active policy still recommends cannot be retired.
 */
export function StrategiesPage() {
  const { has } = usePerms();
  const query = useDefinitions(true);
  const [editing, setEditing] = useState<StrategyDefinition | "new" | null>(
    null,
  );
  const [message, setMessage] = useState("");
  const toggle = usePolicyMutation(
    ({ code, active }: { code: string; active: boolean }) =>
      policyApi.patchStrategy(code, { active }),
  );
  const canCreate = has("policy.create");
  const canEdit = has("policy.update_draft");
  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Strategies"
        description="The strategies policy rules can recommend. Rename or retire them here; retiring is blocked while a live or in-flight policy still uses one."
        actions={
          canCreate && (
            <Button onClick={() => setEditing("new")}>
              <Plus size={16} /> New strategy
            </Button>
          )
        }
      />
      <Notice message={message} error={toggle.error} />
      <ErrorDetails error={toggle.error} />
      <QueryState query={query}>
        <Panel
          title="Catalogue"
          description={`${query.data?.length ?? 0} strategies`}
        >
          {(query.data ?? []).length === 0 ? (
            <div className="ws-pad ws-muted">
              No strategies yet. Add one so rules have something to recommend.
            </div>
          ) : (
            (query.data ?? []).map((s) => (
              <div className="ws-list-row" key={s.code}>
                <div>
                  <strong>{s.name}</strong>{" "}
                  {!s.active && (
                    <span className="badge badge-gray">Retired</span>
                  )}
                  {s.synthetic && (
                    <span className="badge badge-amber">Synthetic</span>
                  )}
                  <p className="mono">{s.code}</p>
                  {s.description && <p className="ws-muted">{s.description}</p>}
                  <p className="ws-muted">
                    {s.used_by.length
                      ? `Used by ${s.used_by.join(", ")}`
                      : "Not used by any live or in-flight policy"}
                  </p>
                </div>
                <div className="ws-actions">
                  {canEdit && (
                    <>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setEditing(s)}
                      >
                        Edit
                      </Button>
                      <Button
                        variant={s.active ? "destructive" : "outline"}
                        size="sm"
                        disabled={
                          toggle.isPending || (s.active && s.used_by.length > 0)
                        }
                        title={
                          s.active && s.used_by.length
                            ? "Still used by a live or in-flight policy"
                            : undefined
                        }
                        onClick={() =>
                          toggle.mutate(
                            { code: s.code, active: !s.active },
                            {
                              onSuccess: () =>
                                setMessage(
                                  s.active
                                    ? `${s.name} retired.`
                                    : `${s.name} restored.`,
                                ),
                            },
                          )
                        }
                      >
                        {s.active ? "Retire" : "Restore"}
                      </Button>
                    </>
                  )}
                </div>
              </div>
            ))
          )}
        </Panel>
      </QueryState>
      {editing && (
        <StrategyDialog
          strategy={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onDone={(m) => {
            setMessage(m);
            setEditing(null);
          }}
        />
      )}
    </>
  );
}

function StrategyDialog({
  strategy,
  onClose,
  onDone,
}: {
  strategy: StrategyDefinition | null;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const save = usePolicyMutation(
    (f: { code: string; name: string; description: string }) =>
      strategy
        ? policyApi.patchStrategy(strategy.code, {
            name: f.name,
            description: f.description || null,
          })
        : policyApi.addStrategy({
            code: f.code,
            name: f.name,
            description: f.description || null,
          }),
  );
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={strategy ? "Edit strategy" : "New strategy"}
      description={
        strategy
          ? "The code cannot change because rules refer to it."
          : "A short code rules will use, and a name people read."
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          save.mutate(
            {
              code: String(f.get("code") ?? "").toUpperCase(),
              name: String(f.get("name")),
              description: String(f.get("description") ?? ""),
            },
            {
              onSuccess: () =>
                onDone(strategy ? "Strategy updated." : "Strategy added."),
            },
          );
        }}
      >
        <div className="dialog-body ws-form">
          <Field label="Code">
            <input
              name="code"
              required
              defaultValue={strategy?.code}
              disabled={!!strategy}
              pattern="[A-Za-z][A-Za-z0-9_]{1,63}"
              placeholder="EARLY_REMINDER"
            />
          </Field>
          <Field label="Name">
            <input
              name="name"
              required
              minLength={3}
              maxLength={120}
              defaultValue={strategy?.name}
            />
          </Field>
          <Field label="Description (optional)">
            <textarea
              name="description"
              rows={2}
              maxLength={1000}
              defaultValue={strategy?.description ?? ""}
            />
          </Field>
          <ErrorDetails error={save.error} />
        </div>
        <div className="dialog-footer">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
