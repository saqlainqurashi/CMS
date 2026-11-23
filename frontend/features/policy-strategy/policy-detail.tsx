"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Field,
  Notice,
  PageHeader,
  Panel,
  QueryState,
} from "@/components/ui/shared";
import { Dialog } from "@/components/ui/dialog";
import { TabSet } from "@/components/workspace/tabs";
import { DetailList, Timeline } from "@/components/workspace/timeline";
import { policyApi } from "@/lib/policy-strategy/client";
import {
  useAudit,
  useHistory,
  usePolicy,
  usePolicyMutation,
  useVersion,
  useVersions,
} from "@/lib/policy-strategy/hooks";
import type {
  ValidationReport,
  VersionDetail,
} from "@/lib/policy-strategy/types";
import {
  ErrorDetails,
  StatusBadge,
  day,
  dayTime,
  describeCondition,
  isMaker,
  label,
  shortId,
  usePerms,
} from "./common";
import { RuleEditor } from "./rule-editor";
import { cleanOutcome, type Rule } from "./rule-model";
import {
  ConnectedScopeEditor,
  ScopeSummary,
  UnrestrictedNotice,
} from "./scope-editor";
import {
  draftToScope,
  isUnrestricted,
  normalizeScope,
  scopeToDraft,
  validateScopeDraft,
  type ScopeDraft,
} from "@/lib/policy-strategy/scope";

export function PolicyDetail({ id }: { id: string }) {
  const policy = usePolicy(id);
  const versions = useVersions(id);
  const [selected, setSelected] = useState<number>();
  const versionNo = selected ?? versions.data?.[0]?.version_no;
  const version = useVersion(id, versionNo);
  return (
    <>
      <Link className="ws-back" href="/policy-strategy/policies">
        <ArrowLeft size={14} /> All policies
      </Link>
      <QueryState query={policy}>
        <QueryState query={version}>
          {policy.data && version.data && versions.data && (
            <Body
              id={id}
              code={policy.data.policy_code}
              category={policy.data.category}
              v={version.data}
              versions={versions.data.map((x) => ({
                no: x.version_no,
                status: x.status,
              }))}
              onSelect={setSelected}
            />
          )}
        </QueryState>
      </QueryState>
    </>
  );
}

type Dlg =
  null | "reject" | "approve" | "activate" | "submit" | "rollback" | "delete";

function Body({
  id,
  code,
  category,
  v,
  versions,
  onSelect,
}: {
  id: string;
  code: string;
  category: string;
  v: VersionDetail;
  versions: { no: number; status: string }[];
  onSelect: (n: number) => void;
}) {
  const { has, userId } = usePerms();
  const router = useRouter();
  const maker = isMaker(v, userId);
  const [dlg, setDlg] = useState<Dlg>(null);
  const [message, setMessage] = useState("");
  const [report, setReport] = useState<ValidationReport>();
  const act = usePolicyMutation(
    ({
      action,
      body,
      params,
    }: {
      action: string;
      body: unknown;
      params?: object;
    }) => policyApi.action(id, action, body, params),
  );
  const validate = usePolicyMutation(() =>
    policyApi.validate(id, v.version_no),
  );
  const newVersion = usePolicyMutation(() => policyApi.newVersion(id, {}));
  const del = usePolicyMutation(() => policyApi.deleteDraft(id));
  const latest = versions[0]?.no === v.version_no;
  const hasDraft = versions.some((x) => x.status === "DRAFT");

  const run = (action: string, comment: string, params?: object) =>
    act.mutate(
      { action, body: { comment: comment || null }, params },
      {
        onSuccess: () => {
          setDlg(null);
          setMessage(`Done: ${action}.`);
        },
      },
    );

  return (
    <>
      <PageHeader
        eyebrow={`${label(category).toUpperCase()} · ${code}`}
        title={v.name}
        description={`Version ${v.version_no} · effective ${day(v.effective_from)}${v.effective_to ? ` to ${day(v.effective_to)}` : ""}${v.synthetic ? " · SYNTHETIC development fixture" : ""}`}
        actions={
          <div className="ws-actions">
            <StatusBadge status={v.status} />
            <select
              aria-label="Version"
              value={v.version_no}
              onChange={(e) => onSelect(Number(e.target.value))}
            >
              {versions.map((x) => (
                <option key={x.no} value={x.no}>
                  v{x.no} · {x.status}
                </option>
              ))}
            </select>
          </div>
        }
      />
      <Notice message={message} />
      <ErrorDetails error={act.error ?? del.error ?? newVersion.error} />
      {v.synthetic && (
        <div className="ws-callout ws-callout-warn">
          <div>
            Synthetic demo policy: not an approved Allied Bank policy. The
            service refuses to activate it in production.
          </div>
        </div>
      )}
      <div className="ws-actions" role="group" aria-label="Policy actions">
        {v.status === "DRAFT" && has("policy.simulate") && (
          <Button
            variant="outline"
            onClick={() => validate.mutate(undefined, { onSuccess: setReport })}
          >
            Validate
          </Button>
        )}
        {v.status === "DRAFT" && has("policy.submit") && (
          <Button onClick={() => setDlg("submit")}>Submit for approval</Button>
        )}
        {v.status === "DRAFT" && has("policy.delete_draft") && (
          <Button variant="destructive" onClick={() => setDlg("delete")}>
            {versions.length > 1 ? "Delete draft" : "Delete policy"}
          </Button>
        )}
        {v.status === "SUBMITTED" && has("policy.approve") && !maker && (
          <Button onClick={() => setDlg("approve")}>Approve</Button>
        )}
        {v.status === "SUBMITTED" && has("policy.reject") && !maker && (
          <Button variant="destructive" onClick={() => setDlg("reject")}>
            Reject
          </Button>
        )}
        {v.status === "SUBMITTED" &&
          maker &&
          (has("policy.approve") || has("policy.reject")) && (
            <span className="ws-muted">
              You authored or submitted this version, so a different approver
              must review it.
            </span>
          )}
        {v.status === "APPROVED" && has("policy.activate") && !maker && (
          <Button onClick={() => setDlg("activate")}>Activate</Button>
        )}
        {v.status === "RETIRED" &&
          v.approved_at &&
          has("policy.activate") &&
          !maker && (
            <Button variant="outline" onClick={() => setDlg("rollback")}>
              Roll back to this version
            </Button>
          )}
        {v.status !== "DRAFT" &&
          latest &&
          !hasDraft &&
          has("policy.create") && (
            <Button
              variant="outline"
              onClick={() =>
                newVersion.mutate(undefined, {
                  onSuccess: (nv) => onSelect(nv.version_no),
                })
              }
            >
              New draft version
            </Button>
          )}
      </div>
      {report && (
        <div className={`ws-callout ${report.valid ? "" : "ws-callout-bad"}`}>
          <div>
            <strong>{report.valid ? "Valid" : "Not valid"}</strong> ·{" "}
            {report.rule_count} rule(s)
            {[...report.errors, ...report.warnings].map((e, i) => (
              <p key={i}>
                {report.errors.includes(e as never) ? "Error" : "Warning"}:{" "}
                {e.message}
              </p>
            ))}
          </div>
        </div>
      )}
      {!(v.status === "DRAFT" && has("policy.update_draft")) && (
        <Panel
          title="Policy scope"
          description="Which accounts this policy applies to. Review this before approving or activating."
        >
          <div className="ws-pad ws-stack">
            <ScopeSummary scope={v.scope} />
            <UnrestrictedNotice scope={normalizeScope(v.scope)} />
          </div>
        </Panel>
      )}
      <TabSet
        label="Policy sections"
        tabs={[
          {
            id: "rules",
            label: "Rules",
            count: v.rules.length,
            content:
              v.status === "DRAFT" && has("policy.update_draft") ? (
                <DraftEditor
                  key={`${v.version_no}-${v.row_version}`}
                  id={id}
                  v={v}
                />
              ) : (
                <RulesTable v={v} />
              ),
          },
          { id: "overview", label: "Overview", content: <Overview v={v} /> },
          {
            id: "versions",
            label: "Versions",
            count: versions.length,
            content: (
              <VersionList
                versions={versions}
                current={v.version_no}
                onSelect={onSelect}
              />
            ),
          },
          ...(has("policy.view_audit")
            ? [
                {
                  id: "history",
                  label: "History & audit",
                  content: <HistoryTab id={id} />,
                },
              ]
            : []),
        ]}
      />
      {dlg === "delete" && (
        <Dialog
          open
          onOpenChange={(o) => !o && setDlg(null)}
          title={versions.length > 1 ? "Delete draft" : "Delete policy"}
          description={
            versions.length > 1
              ? "This removes the draft version and its rules. Earlier versions are not affected."
              : "This policy has never been submitted. Deleting it removes the draft and the policy; the audit trail keeps a record that it existed. This cannot be undone."
          }
        >
          <div className="dialog-footer">
            <Button variant="outline" onClick={() => setDlg(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={del.isPending}
              onClick={() =>
                del.mutate(undefined, {
                  onSuccess: () => {
                    setDlg(null);
                    if (versions.length > 1) onSelect(versions[1].no);
                    else router.push("/policy-strategy/policies");
                  },
                })
              }
            >
              {del.isPending
                ? "Deleting…"
                : versions.length > 1
                  ? "Delete draft"
                  : "Delete policy"}
            </Button>
          </div>
        </Dialog>
      )}
      {dlg && dlg !== "delete" && (
        <ReviewDialog
          kind={dlg}
          scope={v.scope}
          pending={act.isPending}
          onClose={() => setDlg(null)}
          onConfirm={(comment) =>
            dlg === "rollback"
              ? run("activate", comment, { version_no: v.version_no })
              : run(dlg === "approve" ? "approve" : dlg, comment)
          }
        />
      )}
    </>
  );
}

function ReviewDialog({
  kind,
  scope,
  pending,
  onClose,
  onConfirm,
}: {
  kind: Dlg;
  scope: unknown;
  pending: boolean;
  onClose: () => void;
  onConfirm: (c: string) => void;
}) {
  const [comment, setComment] = useState("");
  const [bankWide, setBankWide] = useState(false);
  const normalized = normalizeScope(scope);
  const unrestricted = isUnrestricted(normalized);
  /** A completely unrestricted scope is bank-wide: the maker must say so explicitly before it goes to an approver. */
  const needsConfirm = kind === "submit" && unrestricted;
  const showScope =
    kind === "submit" ||
    kind === "approve" ||
    kind === "activate" ||
    kind === "rollback";
  const must = kind === "reject";
  const text: Record<string, [string, string]> = {
    submit: [
      "Submit for approval",
      "The content is sealed. A different Policy Approver must review it.",
    ],
    approve: [
      "Approve policy",
      "Approval is recorded with your identity. Activation is a separate step.",
    ],
    reject: [
      "Reject policy",
      "A comment is required. The version stays as rejected history; edit a copy as a new draft.",
    ],
    activate: [
      "Activate policy",
      "The approved version starts governing decisions from its effective date.",
    ],
    rollback: [
      "Roll back to this version",
      "Re-activates a previously approved version; the current one is retired.",
    ],
  };
  const [title, desc] = text[kind as string] ?? ["", ""];
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={title}
      description={desc}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm(comment);
        }}
      >
        <div className="dialog-body ws-form">
          {showScope && (
            <div className="ws-stack">
              <strong>Applies to</strong>
              <ScopeSummary scope={normalized} />
              {unrestricted && <UnrestrictedNotice scope={normalized} />}
              {needsConfirm && (
                <label className="ws-check">
                  <input
                    type="checkbox"
                    checked={bankWide}
                    onChange={(e) => setBankWide(e.target.checked)}
                  />
                  I confirm this policy is meant to apply bank-wide.
                </label>
              )}
            </div>
          )}
          <Field
            label={must ? "Reviewer comment (required)" : "Comment (optional)"}
          >
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              rows={3}
              required={must}
              minLength={must ? 3 : undefined}
              maxLength={2000}
            />
          </Field>
        </div>
        <div className="dialog-footer">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={kind === "reject" ? "destructive" : "default"}
            disabled={pending || (needsConfirm && !bankWide)}
          >
            {pending ? "Working…" : title}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RulesTable({ v }: { v: VersionDetail }) {
  return (
    <Panel
      title="Rules"
      description="Evaluated by priority, then specificity. Equal precedence with different outcomes is refused before activation."
    >
      <div className="table-scroll">
        <table aria-label="Rules">
          <thead>
            <tr>
              <th>PRIORITY</th>
              <th>RULE</th>
              <th>WHEN</th>
              <th>RECOMMENDS</th>
            </tr>
          </thead>
          <tbody>
            {[...v.rules]
              .sort((a, b) => b.priority - a.priority)
              .map((r) => (
                <tr key={r.rule_code}>
                  <td className="ws-num">{r.priority}</td>
                  <td>
                    <strong>{r.name}</strong>
                    <br />
                    <small className="mono">{r.rule_code}</small>
                  </td>
                  <td className="mono">{describeCondition(r.condition)}</td>
                  <td className="mono">
                    {Object.entries(r.outcome)
                      .filter(([k]) => k !== "explanation")
                      .map(
                        ([k, x]) =>
                          `${k}=${typeof x === "object" ? JSON.stringify(x) : String(x)}`,
                      )
                      .join("; ")}
                  </td>
                </tr>
              ))}
            {v.fallback && (
              <tr>
                <td>—</td>
                <td>
                  <strong>Fallback</strong>
                </td>
                <td>No rule matched</td>
                <td className="mono">{JSON.stringify(v.fallback)}</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function DraftEditor({ id, v }: { id: string; v: VersionDetail }) {
  const toRule = (r: VersionDetail["rules"][number]): Rule => ({
    rule_code: r.rule_code,
    name: r.name,
    description: r.description ?? undefined,
    priority: r.priority,
    condition: r.condition,
    outcome: r.outcome,
    enabled: r.enabled,
    ...(r.effective_from ? { effective_from: r.effective_from } : {}),
    ...(r.effective_to ? { effective_to: r.effective_to } : {}),
  });
  const [rules, setRules] = useState<Rule[]>(v.rules.map(toRule));
  const [name, setName] = useState(v.name);
  const [description, setDescription] = useState(v.description ?? "");
  const [scope, setScope] = useState<ScopeDraft>(() => scopeToDraft(v.scope));
  const [scopeError, setScopeError] = useState<string>();
  const [from, setFrom] = useState(v.effective_from);
  const [to, setTo] = useState(v.effective_to ?? "");
  const save = usePolicyMutation(() =>
    policyApi.patchDraft(id, {
      expected_row_version: v.row_version,
      name,
      description: description.trim() || null,
      scope: draftToScope(scope),
      effective_from: from,
      ...(to ? { effective_to: to } : { clear_effective_to: true }),
      rules: rules.map((r) => ({
        ...r,
        outcome: cleanOutcome(r.outcome as Record<string, unknown>),
      })),
    }),
  );
  return (
    <Panel
      title="Edit draft"
      description="Saved changes bump the draft's revision; if someone else saved first you are told to reload."
    >
      <div className="ws-pad ws-stack">
        <div className="ws-form-2">
          <Field label="Name">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              minLength={3}
              maxLength={120}
            />
          </Field>
          <Field label="Effective from">
            <input
              type="date"
              value={from}
              onChange={(e) => setFrom(e.target.value)}
            />
          </Field>
          <Field label="Effective to (optional)">
            <input
              type="date"
              value={to}
              onChange={(e) => setTo(e.target.value)}
            />
          </Field>
        </div>
        <Field label="Description">
          <textarea
            rows={2}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </Field>
        <section className="ws-form-section" aria-labelledby="de-scope">
          <h3 id="de-scope">Policy scope</h3>
          <ConnectedScopeEditor
            value={scope}
            onChange={(next) => {
              setScope(next);
              setScopeError(undefined);
            }}
          />
          {scopeError && (
            <span className="field-error" role="alert">
              {scopeError}
            </span>
          )}
        </section>
        <section className="ws-form-section" aria-labelledby="de-rules">
          <h3 id="de-rules">Policy rules</h3>
          <RuleEditor rules={rules} onChange={setRules} />
        </section>
        <ErrorDetails error={save.error} />
        <div className="ws-actions">
          <Button
            onClick={() => {
              const problem = validateScopeDraft(scope);
              setScopeError(problem);
              if (!problem) save.mutate(undefined);
            }}
            disabled={save.isPending}
          >
            {save.isPending ? "Saving…" : "Save draft"}
          </Button>
          {save.isSuccess && (
            <span className="ws-muted">Saved (revision {v.row_version}).</span>
          )}
        </div>
      </div>
    </Panel>
  );
}

function Overview({ v }: { v: VersionDetail }) {
  return (
    <Panel
      title="Governance record"
      description="Identities come from verified IAM tokens; they are never typed in."
    >
      <div className="ws-pad">
        <DetailList
          items={[
            { label: "Status", value: <StatusBadge status={v.status} /> },
            { label: "Scope", value: <ScopeSummary scope={v.scope} /> },
            {
              label: "Created by",
              value: <span className="mono">{shortId(v.created_by)}</span>,
            },
            {
              label: "Submitted",
              value: v.submitted_at
                ? `${dayTime(v.submitted_at)} by ${shortId(v.submitted_by)}`
                : "—",
            },
            {
              label: "Approved",
              value: v.approved_at
                ? `${dayTime(v.approved_at)} by ${shortId(v.approved_by)}`
                : "—",
            },
            {
              label: "Rejected",
              value: v.rejected_at
                ? `${dayTime(v.rejected_at)} by ${shortId(v.rejected_by)}`
                : "—",
            },
            {
              label: "Activated",
              value: v.activated_at
                ? `${dayTime(v.activated_at)} by ${shortId(v.activated_by)}`
                : "—",
            },
            { label: "Reviewer comments", value: v.approval_comments ?? "—" },
            {
              label: "Content hash",
              value: (
                <span className="mono">
                  {v.content_hash ?? "sealed on submission"}
                </span>
              ),
            },
          ]}
        />
      </div>
    </Panel>
  );
}

function VersionList({
  versions,
  current,
  onSelect,
}: {
  versions: { no: number; status: string }[];
  current: number;
  onSelect: (n: number) => void;
}) {
  return (
    <Panel
      title="Version history"
      description="Versions are immutable once submitted."
    >
      {versions.map((x) => (
        <div className="ws-list-row" key={x.no}>
          <span>
            v{x.no}{" "}
            {x.no === current && <small className="ws-muted">(viewing)</small>}
          </span>
          <span className="ws-actions">
            <StatusBadge status={x.status as never} />
            <Button size="sm" variant="ghost" onClick={() => onSelect(x.no)}>
              Open
            </Button>
          </span>
        </div>
      ))}
    </Panel>
  );
}

function HistoryTab({ id }: { id: string }) {
  const h = useHistory(id, true);
  const a = useAudit(id, true);
  return (
    <div className="ws-grid-2">
      <Panel
        title="Approval ledger"
        description="Append-only record of submissions, decisions and activations"
      >
        <QueryState query={h}>
          <div className="ws-pad">
            <Timeline
              items={(h.data?.items ?? []).map((e) => ({
                id: String(e.id),
                when: dayTime(e.occurred_at),
                title: label(e.event),
                detail: e.comment ?? undefined,
                meta: `${e.from_status ?? "—"} → ${e.to_status} · ${shortId(e.actor_id)}`,
                tone:
                  e.event === "REJECTED"
                    ? "bad"
                    : e.event.includes("ACTIVAT") || e.event === "APPROVED"
                      ? "good"
                      : "info",
              }))}
            />
          </div>
        </QueryState>
      </Panel>
      <Panel title="Audit trail" description="Every action, including denials">
        <QueryState query={a}>
          <div className="ws-pad">
            <Timeline
              items={(a.data?.items ?? []).map((e) => ({
                id: String(e.id),
                when: dayTime(e.occurred_at),
                title: e.action,
                meta: `${e.outcome}${e.actor_ref ? ` · ${e.actor_ref}` : ""}`,
                tone:
                  e.outcome === "DENIED" || e.outcome === "FAILURE"
                    ? "bad"
                    : "info",
              }))}
            />
          </div>
        </QueryState>
      </Panel>
    </div>
  );
}
