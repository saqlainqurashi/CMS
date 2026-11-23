"use client";
import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Field, PageHeader, QueryState } from "@/components/ui/shared";
import { Dialog } from "@/components/ui/dialog";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { policyApi } from "@/lib/policy-strategy/client";
import { usePolicies, usePolicyMutation } from "@/lib/policy-strategy/hooks";
import type { PolicyItem } from "@/lib/policy-strategy/types";
import {
  CATEGORIES,
  ErrorDetails,
  StatusBadge,
  day,
  label,
  usePerms,
} from "./common";
import { RuleEditor } from "./rule-editor";
import { emptyRule, type Rule } from "./rule-model";
import { ConnectedScopeEditor } from "./scope-editor";
import {
  describeScope,
  draftToScope,
  scopeToDraft,
  validateScopeDraft,
  type ScopeDraft,
} from "@/lib/policy-strategy/scope";

const columns: Column<PolicyItem>[] = [
  {
    key: "name",
    header: "POLICY",
    sort: (a, b) => a.name.localeCompare(b.name),
    cell: (p) => (
      <div className="cell-stack">
        <strong>{p.name}</strong>
        <small className="mono">{p.policy_code}</small>
      </div>
    ),
  },
  { key: "category", header: "CATEGORY", cell: (p) => label(p.category) },
  {
    key: "version",
    header: "LATEST VERSION",
    cell: (p) => (
      <div className="cell-stack">
        <span>
          v{p.latest_version.version_no}{" "}
          <StatusBadge status={p.latest_version.status} />
        </span>
        <small>
          {p.active_version_no
            ? `Active: v${p.active_version_no}`
            : "Not active"}
        </small>
      </div>
    ),
  },
  {
    key: "effective",
    header: "EFFECTIVE",
    cell: (p) =>
      `${day(p.latest_version.effective_from)}${p.latest_version.effective_to ? ` – ${day(p.latest_version.effective_to)}` : ""}`,
  },
  {
    key: "updated",
    header: "UPDATED",
    sort: (a, b) =>
      a.latest_version.updated_at.localeCompare(b.latest_version.updated_at),
    cell: (p) => day(p.latest_version.updated_at),
  },
];

export function PoliciesPage() {
  const router = useRouter();
  const { has } = usePerms();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(
    useSearchParams().get("new") === "1" && has("policy.create"),
  );
  const q = usePolicies({ status, limit: 200 });
  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Policies"
        description="Every collection policy, its latest version and approval state. Active versions are immutable; changes are made in a new version."
        actions={
          has("policy.create") && (
            <Button onClick={() => setOpen(true)}>
              <Plus size={16} /> New policy
            </Button>
          )
        }
      />
      <QueryState query={q}>
        <ListTable
          label="Policies"
          rows={q.data?.items ?? []}
          columns={columns}
          rowKey={(p) => p.id}
          searchText={(p) => `${p.name} ${p.policy_code} ${p.category}`}
          searchPlaceholder="Search policies…"
          onRowClick={(p) => router.push(`/policy-strategy/policies/${p.id}`)}
          toolbar={
            <select
              aria-label="Status filter"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">Status: All</option>
              {[
                "DRAFT",
                "SUBMITTED",
                "APPROVED",
                "ACTIVE",
                "REJECTED",
                "RETIRED",
              ].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          }
          filters={[
            {
              id: "category",
              label: "Category",
              options: [...CATEGORIES],
              match: (p, v) => p.category === v,
            },
          ]}
        />
      </QueryState>
      {open && (
        <NewPolicy
          onClose={() => setOpen(false)}
          onCreated={(id) => router.push(`/policy-strategy/policies/${id}`)}
        />
      )}
    </>
  );
}

function NewPolicy({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [rules, setRules] = useState<Rule[]>([emptyRule(1)]);
  const [scope, setScope] = useState<ScopeDraft>(() => scopeToDraft({}));
  const [scopeError, setScopeError] = useState<string>();
  const create = usePolicyMutation((body: unknown) => policyApi.create(body));
  const payload = draftToScope(scope);
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="New policy"
      description="Creates version 1 as an editable draft. Nothing takes effect until an independent approver approves and activates it."
      wide
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const problem = validateScopeDraft(scope);
          setScopeError(problem);
          if (problem) return;
          const f = new FormData(e.currentTarget);
          create.mutate(
            {
              policy_code: String(f.get("code")).toUpperCase(),
              name: f.get("name"),
              description: f.get("description") || null,
              category: f.get("category"),
              effective_from: f.get("effective_from") || null,
              scope: payload,
              rules,
            },
            { onSuccess: (v) => onCreated(v.policy_id) },
          );
        }}
      >
        <div className="dialog-body ws-form">
          <section className="ws-form-section" aria-labelledby="np-info">
            <h3 id="np-info">1. Policy information</h3>
            <p className="ws-muted">
              The category says <strong>what decision</strong> this policy
              governs.
            </p>
            <div className="ws-form-2">
              <Field label="Policy code">
                <input
                  name="code"
                  required
                  placeholder="EARLY_STAGE_STRATEGY"
                  pattern="[A-Za-z][A-Za-z0-9_]{1,63}"
                />
              </Field>
              <Field label="Name">
                <input name="name" required minLength={3} maxLength={120} />
              </Field>
              <Field label="Category">
                <select name="category" defaultValue="STRATEGY_SELECTION">
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {label(c)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Effective from">
                <input name="effective_from" type="date" />
              </Field>
            </div>
            <Field label="Description">
              <textarea name="description" rows={2} maxLength={2000} />
            </Field>
          </section>
          <section className="ws-form-section" aria-labelledby="np-scope">
            <h3 id="np-scope">2. Policy scope</h3>
            <ConnectedScopeEditor
              value={scope}
              onChange={(v) => {
                setScope(v);
                setScopeError(undefined);
              }}
            />
            {scopeError && (
              <span className="field-error" role="alert">
                {scopeError}
              </span>
            )}
          </section>
          <section className="ws-form-section" aria-labelledby="np-rules">
            <h3 id="np-rules">3. Policy rules</h3>
            <p className="ws-muted">
              Rules say <strong>under what conditions</strong> the policy
              recommends an action for the accounts in scope.
            </p>
            <RuleEditor rules={rules} onChange={setRules} />
          </section>
          <section className="ws-form-section" aria-labelledby="np-submit">
            <h3 id="np-submit">4. Validation and submission</h3>
            <p className="ws-muted">
              <strong>Will apply to:</strong> {describeScope(payload)}. The
              draft is validated by the service when saved and again before it
              can be submitted for approval.
            </p>
            <ErrorDetails error={create.error} />
          </section>
        </div>
        <div className="dialog-footer">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create draft"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
