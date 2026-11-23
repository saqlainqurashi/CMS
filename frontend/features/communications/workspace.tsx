"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/app/providers";
import { PageHeader, Panel, QueryState, Badge } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { can } from "@/lib/auth/policy";
import { collections } from "@/lib/collections/client";
import {
  commRequest,
  type Communication,
  type Template,
  type Page,
} from "./client";
import "./workspace.css";

const date = (value: string | null) =>
  value
    ? new Date(value).toLocaleString("en-GB", { timeZone: "Asia/Karachi" })
    : "—";
const pending = ["QUEUED", "SCHEDULED", "RETRY_SCHEDULED"];

export function CommunicationHistory({
  caseId,
  failed = false,
}: {
  caseId?: string;
  failed?: boolean;
}) {
  const session = useSession();
  const cache = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [status, setStatus] = useState(failed ? "FAILED" : "");
  const [channel, setChannel] = useState("");
  const [customer, setCustomer] = useState("");
  const params = new URLSearchParams({ limit: "25", offset: String(offset) });
  if (caseId) params.set("case_id", caseId);
  if (status) params.set("status", status);
  if (channel) params.set("channel", channel);
  if (customer) params.set("customer_ref", customer);
  const query = useQuery({
    queryKey: ["communications", caseId, offset, status, channel, customer],
    queryFn: () => commRequest<Page<Communication>>(`communications?${params}`),
  });
  const action = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) =>
      commRequest(`communications/${id}/${action}`, "POST", {}),
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: ["communications"] });
      void cache.invalidateQueries({ queryKey: ["communication-dashboard"] });
    },
  });
  const [detail, setDetail] = useState<string | null>(null);
  const history = useQuery({
    queryKey: ["communication-history", detail],
    queryFn: () =>
      commRequest<{
        items: {
          id: string;
          to_status: string;
          reason: string | null;
          occurred_at: string;
        }[];
      }>(`communications/${detail}/history`),
    enabled: !!detail,
  });
  return (
    <Panel
      title="Communication history"
      description="Sandbox outcomes are simulated. Provider acceptance does not establish delivery or customer contact."
    >
      <div className="comm-form-row">
        <label>
          Status
          <select
            aria-label="Delivery status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">All statuses</option>
            {[
              ...pending,
              "DISPATCHING",
              "ACCEPTED",
              "SENT",
              "DELIVERED",
              "FAILED",
              "SUPPRESSED",
              "CANCELLED",
            ].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Channel
          <select
            value={channel}
            onChange={(e) => {
              setChannel(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">All channels</option>
            <option>SMS</option>
            <option>EMAIL</option>
          </select>
        </label>
        <label>
          Customer reference
          <input
            value={customer}
            onChange={(e) => {
              setCustomer(e.target.value);
              setOffset(0);
            }}
          />
        </label>
        {caseId && can(session, "communication.create") && (
          <Link
            className="btn btn-outline"
            href={`/collections/communications?case=${encodeURIComponent(caseId)}`}
          >
            Compose for this case
          </Link>
        )}
      </div>
      {action.error && <p role="alert">{action.error.message}</p>}
      <QueryState query={query}>
        {query.data && (
          <>
            <div className="comm-table-scroll">
              <table className="comm-table">
                <thead>
                  <tr>
                    {[
                      "Case / customer",
                      "Channel / template",
                      "Status",
                      "Scheduled (Karachi)",
                      "Submitted / delivered",
                      "Failure / attempts",
                      "Actions",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {query.data.items.map((m) => (
                    <tr key={m.id}>
                      <td>
                        <Link href={`/collections/cases/${m.case_id}`}>
                          {m.case_id.slice(0, 8)}
                        </Link>
                        <br />
                        {m.customer_ref}
                      </td>
                      <td>
                        {m.channel}
                        <br />
                        {m.template_code}
                        <br />
                        <small>
                          {m.simulated ? "Simulated" : "External provider"}
                        </small>
                      </td>
                      <td>
                        <Badge>{m.status}</Badge>
                      </td>
                      <td>{date(m.scheduled_at)}</td>
                      <td>
                        {date(m.submitted_at)}
                        <br />
                        {date(m.delivered_at)}
                      </td>
                      <td>
                        {m.failure_code ?? "—"}
                        <br />
                        {m.attempt_count} attempts
                      </td>
                      <td>
                        <Button
                          variant="outline"
                          onClick={() => setDetail(m.id)}
                        >
                          History
                        </Button>
                        {pending.includes(m.status) &&
                          can(session, "communication.cancel") && (
                            <Button
                              disabled={action.isPending}
                              onClick={() =>
                                action.mutate({ id: m.id, action: "cancel" })
                              }
                            >
                              Cancel
                            </Button>
                          )}
                        {m.status === "FAILED" &&
                          can(session, "communication.retry") && (
                            <Button
                              disabled={action.isPending}
                              onClick={() =>
                                action.mutate({ id: m.id, action: "retry" })
                              }
                            >
                              Retry
                            </Button>
                          )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data.items.length === 0 && (
              <p className="ws-pad">No communications match these filters.</p>
            )}
            <div className="comm-form-row">
              <Button
                variant="outline"
                disabled={!offset}
                onClick={() => setOffset(Math.max(0, offset - 25))}
              >
                Previous
              </Button>
              <span>{query.data.total} authorized messages</span>
              <Button
                variant="outline"
                disabled={offset + 25 >= query.data.total}
                onClick={() => setOffset(offset + 25)}
              >
                Next
              </Button>
            </div>
          </>
        )}
      </QueryState>
      {detail && (
        <div className="ws-pad">
          <h3>Status history</h3>
          <QueryState query={history}>
            {history.data?.items.map((h) => (
              <p key={h.id}>
                {date(h.occurred_at)} · {h.to_status} · {h.reason ?? ""}
              </p>
            ))}
          </QueryState>
          <Button variant="outline" onClick={() => setDetail(null)}>
            Close history
          </Button>
        </div>
      )}
    </Panel>
  );
}

function ComposeForm() {
  const session = useSession();
  const cache = useQueryClient();
  const [caseId, setCaseId] = useState(() =>
    typeof window === "undefined"
      ? ""
      : (new URLSearchParams(window.location.search).get("case") ?? ""),
  );
  const [templateId, setTemplateId] = useState("");
  const [channel, setChannel] = useState("SMS");
  const [scheduled, setScheduled] = useState("");
  const [notificationRef, setNotificationRef] = useState("");
  const [ptpId, setPtpId] = useState("");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [receipt, setReceipt] = useState("");
  const cases = useQuery({
    queryKey: ["communication-cases"],
    queryFn: () => collections.cases({ view: "all", limit: 100, offset: 0 }),
  });
  const templates = useQuery({
    queryKey: ["communication-templates"],
    queryFn: () => commRequest<Page<Template>>("templates?limit=100"),
  });
  const selected = templates.data?.items.find((t) => t.id === templateId);
  const active = selected?.versions.find((v) => v.status === "ACTIVE");
  const body = {
    case_id: caseId,
    template_id: templateId,
    template_version: active?.version,
    channel,
    idempotency_key: key,
    notification_ref: notificationRef,
    scheduled_at: scheduled
      ? new Date(`${scheduled}:00+05:00`).toISOString()
      : null,
    ptp_id: ptpId || null,
  };
  const preview = useMutation({
    mutationFn: () =>
      commRequest<{
        content: { subject: string; body: string; html_body: string };
        eligible: boolean;
        reason_code: string | null;
        scheduled_at: string;
      }>("templates/preview", "POST", body),
  });
  const send = useMutation({
    mutationFn: () =>
      commRequest<Communication>("communications", "POST", body),
    onSuccess: (m) => {
      setReceipt(`Request ${m.id} is ${m.status}. Sandbox only.`);
      setKey(crypto.randomUUID());
      preview.reset();
      void cache.invalidateQueries({ queryKey: ["communications"] });
      void cache.invalidateQueries({ queryKey: ["communication-dashboard"] });
    },
  });
  const reset = () => {
    preview.reset();
    send.reset();
    setReceipt("");
  };
  if (!can(session, "communication.create"))
    return (
      <p className="ws-pad">
        Your IAM permissions do not allow composing communications.
      </p>
    );
  return (
    <Panel
      title="Compose communication"
      description="Choose an active approved version. Contact eligibility and current case state are checked again at dispatch."
    >
      <form
        className="comm-form"
        onSubmit={(e) => {
          e.preventDefault();
          preview.mutate();
        }}
        onChange={reset}
      >
        <label>
          Authorized case
          <select
            aria-label="Authorized case"
            required
            value={caseId}
            onChange={(e) => setCaseId(e.target.value)}
          >
            <option value="">Select a case</option>
            {cases.data?.items.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_number} · {c.customer.customer_ref}
              </option>
            ))}
          </select>
        </label>
        {(cases.error || templates.error) && (
          <p role="alert">{cases.error?.message ?? templates.error?.message}</p>
        )}
        <label>
          Channel
          <select
            value={channel}
            onChange={(e) => {
              setChannel(e.target.value);
              setTemplateId("");
            }}
          >
            <option>SMS</option>
            <option>EMAIL</option>
          </select>
        </label>
        <label>
          Approved template
          <select
            aria-label="Approved template"
            required
            value={templateId}
            onChange={(e) => setTemplateId(e.target.value)}
          >
            <option value="">Select a template</option>
            {templates.data?.items
              .filter(
                (t) =>
                  t.channel === channel &&
                  t.versions.some((v) => v.status === "ACTIVE"),
              )
              .map((t) => (
                <option value={t.id} key={t.id}>
                  {t.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Intended notification reference
          <input
            required
            maxLength={128}
            value={notificationRef}
            onChange={(e) => setNotificationRef(e.target.value)}
            placeholder="Shared reference across this customer's cases"
          />
        </label>
        <label>
          PTP ID (when required by template)
          <input value={ptpId} onChange={(e) => setPtpId(e.target.value)} />
        </label>
        {can(session, "communication.schedule") && (
          <label>
            Schedule in Asia/Karachi (optional)
            <input
              type="datetime-local"
              value={scheduled}
              onChange={(e) => setScheduled(e.target.value)}
            />
          </label>
        )}
        <p>
          Quiet-hour requests move to the next permitted contact window under
          the configured development policy.
        </p>
        <Button type="submit" disabled={preview.isPending || !active}>
          {preview.isPending
            ? "Checking eligibility…"
            : "Preview and check eligibility"}
        </Button>
        {(preview.error || send.error) && (
          <p role="alert">{preview.error?.message ?? send.error?.message}</p>
        )}
        {preview.data && (
          <div className="comm-preview">
            <h3>{preview.data.content.subject}</h3>
            <p>{preview.data.content.body}</p>
            <p>
              {preview.data.eligible
                ? "Eligible"
                : `Suppressed: ${preview.data.reason_code}`}{" "}
              · Scheduled: {date(preview.data.scheduled_at)}
            </p>
            <Button
              type="button"
              disabled={!preview.data.eligible || send.isPending}
              onClick={() => send.mutate()}
            >
              {send.isPending ? "Queueing…" : "Queue sandbox message"}
            </Button>
          </div>
        )}
        {receipt && <p role="status">{receipt}</p>}
      </form>
    </Panel>
  );
}

function Templates() {
  const session = useSession();
  const cache = useQueryClient();
  const query = useQuery({
    queryKey: ["communication-templates"],
    queryFn: () => commRequest<Page<Template>>("templates?limit=100"),
  });
  const [selected, setSelected] = useState<Template | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [channel, setChannel] = useState("SMS");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [html, setHtml] = useState("");
  const [variables, setVariables] = useState("account_masked,help_reference");
  const mutation = useMutation({
    mutationFn: ({
      path,
      method = "POST",
      body,
    }: {
      path: string;
      method?: string;
      body?: unknown;
    }) => commRequest(path, method, body ?? {}),
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: ["communication-templates"] });
    },
  });
  const edit = (t: Template) => {
    setSelected(t);
    setCode(t.code);
    setName(t.name);
    setChannel(t.channel);
    const v = t.versions[0];
    setSubject(v.subject);
    setBody(v.body);
    setHtml(v.html_body);
    setVariables(v.allowed_variables.join(","));
  };
  return (
    <Panel
      title="Template governance"
      description="Draft revisions require submission, independent approval and activation. Examples are synthetic development language."
    >
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      <QueryState query={query}>
        <div className="comm-template-list">
          {query.data?.items.map((t) => (
            <article key={t.id}>
              <h3>
                {t.name} · {t.channel}
              </h3>
              <p>{t.code}</p>
              {t.versions.map((v) => (
                <div key={v.id}>
                  <Badge>{v.status}</Badge> v{v.version}
                  <pre>{v.body}</pre>
                  <p>
                    Maker: {v.created_by} · Approver:{" "}
                    {v.approved_by ?? "Pending"}
                  </p>
                  {v.version === t.current_version && (
                    <div className="comm-form-row">
                      {v.status === "DRAFT" &&
                        can(session, "communication.template.manage") && (
                          <Button
                            disabled={mutation.isPending}
                            onClick={() =>
                              mutation.mutate({
                                path: `templates/${t.id}/submit`,
                              })
                            }
                          >
                            Submit
                          </Button>
                        )}
                      {can(session, "communication.template.approve") &&
                        ["PENDING_APPROVAL", "APPROVED", "ACTIVE"].includes(
                          v.status,
                        ) && (
                          <Button
                            disabled={mutation.isPending}
                            onClick={() =>
                              mutation.mutate({
                                path: `templates/${t.id}/${v.status === "PENDING_APPROVAL" ? "approve" : v.status === "APPROVED" ? "activate" : "deactivate"}`,
                              })
                            }
                          >
                            {v.status === "PENDING_APPROVAL"
                              ? "Approve"
                              : v.status === "APPROVED"
                                ? "Activate"
                                : "Deactivate"}
                          </Button>
                        )}
                    </div>
                  )}
                </div>
              ))}
              {can(session, "communication.template.manage") && (
                <Button variant="outline" onClick={() => edit(t)}>
                  Create revision
                </Button>
              )}
            </article>
          ))}
        </div>
        {query.data?.items.length === 0 && (
          <p className="ws-pad">
            No templates. Create a draft or run the development template seeder.
          </p>
        )}
      </QueryState>
      {can(session, "communication.template.manage") && (
        <form
          className="comm-form"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate({
              path: selected ? `templates/${selected.id}` : "templates",
              method: selected ? "PATCH" : "POST",
              body: {
                ...(selected
                  ? {}
                  : { code, name, channel, purpose: code, language: "en" }),
                subject,
                body,
                html_body: html,
                allowed_variables: variables
                  .split(",")
                  .map((v) => v.trim())
                  .filter(Boolean),
              },
            });
          }}
        >
          <h3>{selected ? `Revision of ${selected.code}` : "New template"}</h3>
          {!selected && (
            <>
              <label>
                Code
                <input
                  required
                  pattern="[A-Z][A-Z0-9_]{2,79}"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </label>
              <label>
                Name
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label>
                Channel
                <select
                  value={channel}
                  onChange={(e) => setChannel(e.target.value)}
                >
                  <option>SMS</option>
                  <option>EMAIL</option>
                </select>
              </label>
            </>
          )}
          <label>
            Subject
            <input
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
          </label>
          <label>
            Plain-text body
            <textarea
              required
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          <label>
            HTML body (formatting tags only)
            <textarea value={html} onChange={(e) => setHtml(e.target.value)} />
          </label>
          <label>
            Allowed variables, comma separated
            <input
              value={variables}
              onChange={(e) => setVariables(e.target.value)}
            />
          </label>
          <Button disabled={mutation.isPending}>Save draft</Button>
          {selected && (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setSelected(null);
                setCode("");
                setName("");
              }}
            >
              New template
            </Button>
          )}
        </form>
      )}
    </Panel>
  );
}

function Preferences() {
  const session = useSession();
  const [caseId, setCaseId] = useState("");
  const [channel, setChannel] = useState("SMS");
  const [address, setAddress] = useState("");
  const [source, setSource] = useState("");
  const [consent, setConsent] = useState(false);
  const [verified, setVerified] = useState(false);
  const [suppressed, setSuppressed] = useState(true);
  const [restriction, setRestriction] = useState("");
  const cases = useQuery({
    queryKey: ["communication-cases"],
    queryFn: () => collections.cases({ view: "all", limit: 100, offset: 0 }),
  });
  const selected = cases.data?.items.find((c) => c.case_id === caseId);
  const mutation = useMutation({
    mutationFn: () =>
      commRequest(
        `preferences/${encodeURIComponent(selected!.customer.customer_ref)}`,
        "PATCH",
        {
          case_id: caseId,
          channel,
          address,
          source,
          consent,
          verified,
          suppressed,
          restriction: restriction || null,
        },
      ),
  });
  if (!can(session, "communication.preferences.manage"))
    return (
      <p className="ws-pad">
        Verified contact maintenance requires a supervisor with the appropriate
        IAM case scope.
      </p>
    );
  return (
    <Panel
      title="Recipient eligibility"
      description="Record the source of verified contact and consent. Defaults suppress contact. Development records authorize sandbox delivery only."
    >
      <form
        className="comm-form"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <label>
          Authorized case
          <select
            aria-label="Authorized case"
            required
            value={caseId}
            onChange={(e) => setCaseId(e.target.value)}
          >
            <option value="">Select a case</option>
            {cases.data?.items.map((c) => (
              <option value={c.case_id} key={c.case_id}>
                {c.case_number} · {c.customer.customer_ref}
              </option>
            ))}
          </select>
        </label>
        <label>
          Channel
          <select value={channel} onChange={(e) => setChannel(e.target.value)}>
            <option>SMS</option>
            <option>EMAIL</option>
          </select>
        </label>
        <label>
          Verified recipient address
          <input
            required
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </label>
        <label>
          Verification / preference source
          <input
            required
            maxLength={100}
            value={source}
            onChange={(e) => setSource(e.target.value)}
          />
        </label>
        <label>
          <span>
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />{" "}
            Contact permission verified for this channel
          </span>
        </label>
        <label>
          <span>
            <input
              type="checkbox"
              checked={verified}
              onChange={(e) => setVerified(e.target.checked)}
            />{" "}
            Contact address verified
          </span>
        </label>
        <label>
          <span>
            <input
              type="checkbox"
              checked={suppressed}
              onChange={(e) => setSuppressed(e.target.checked)}
            />{" "}
            Suppress contact
          </span>
        </label>
        <label>
          Restriction (dispute, hardship, upstream restriction)
          <input
            maxLength={100}
            value={restriction}
            onChange={(e) => setRestriction(e.target.value)}
          />
        </label>
        <Button disabled={!selected || mutation.isPending}>
          Save eligibility
        </Button>
        {(cases.error || mutation.error) && (
          <p role="alert">{cases.error?.message ?? mutation.error?.message}</p>
        )}
        {mutation.isSuccess && (
          <p role="status">
            Eligibility updated. Queued messages will revalidate before
            dispatch.
          </p>
        )}
      </form>
    </Panel>
  );
}

export function CommunicationsWorkspace() {
  const session = useSession();
  const [tab, setTab] = useState("history");
  const stats = useQuery({
    queryKey: ["communication-dashboard"],
    queryFn: () =>
      commRequest<{
        requested: number;
        submitted: number;
        confirmed_deliveries: number;
        by_status: Record<string, number>;
        by_channel: Record<
          string,
          { requested: number; submitted: number; delivered: number }
        >;
        retry_count: number;
      }>("communications/dashboard"),
    enabled: can(session, "communication.report.read"),
  });
  return (
    <>
      <PageHeader
        eyebrow="COLLECT360 · COMMUNICATIONS"
        title="Communications"
        description="Customer messaging, delivery history and template governance"
      />
      <div className="comm-sandbox">
        Sandbox mode · No real SMS or email is sent. All submitted and delivery
        counts are simulated.
      </div>
      {can(session, "communication.report.read") && (
        <QueryState query={stats}>
          {stats.data && (
            <>
              <div className="comm-stats">
                {Object.entries({
                  Requested: stats.data.requested,
                  Pending: Object.entries(stats.data.by_status)
                    .filter(([s]) => pending.includes(s))
                    .reduce((sum, [, n]) => sum + n, 0),
                  Accepted: stats.data.by_status.ACCEPTED ?? 0,
                  Sent: stats.data.by_status.SENT ?? 0,
                  Delivered: stats.data.confirmed_deliveries,
                  Failed: stats.data.by_status.FAILED ?? 0,
                  Suppressed: stats.data.by_status.SUPPRESSED ?? 0,
                  Retries: stats.data.retry_count,
                }).map(([name, value]) => (
                  <div key={name}>
                    <span>{name}</span>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              <div className="comm-form-row">
                {Object.entries(stats.data.by_channel).map(([ch, v]) => (
                  <span key={ch}>
                    {ch}: {v.requested} requested · {v.submitted} accepted ·{" "}
                    {v.delivered} simulated deliveries
                  </span>
                ))}
              </div>
            </>
          )}
        </QueryState>
      )}
      <nav className="comm-form-row" aria-label="Communications views">
        {["history", "compose", "templates", "failures", "preferences"].map(
          (t) => (
            <Button
              key={t}
              variant={tab === t ? "default" : "outline"}
              onClick={() => setTab(t)}
            >
              {t[0].toUpperCase() + t.slice(1)}
            </Button>
          ),
        )}
      </nav>
      {tab === "history" && <CommunicationHistory />}
      {tab === "compose" && <ComposeForm />}
      {tab === "templates" && <Templates />}
      {tab === "preferences" && <Preferences />}
      {tab === "failures" && <CommunicationHistory key="failures" failed />}
    </>
  );
}
