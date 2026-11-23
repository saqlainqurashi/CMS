"use client";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { PageHeader, Panel, Badge, QueryState } from "@/components/ui/shared";
import { Check, Loader2, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { delinquencyApi } from "@/features/delinquency/api";
import { policyApi } from "@/lib/policy-strategy/client";
import { collections } from "@/lib/collections/client";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Toaster, useToasts } from "@/components/ui/toast";

type Job = {
  id: string;
  action: string;
  summary: string;
  requested_by: string;
  status: "running" | "succeeded" | "failed" | "timeout";
  started_at: string;
  finished_at: string | null;
  exit_code: number | null;
  stage?: number | null;
  log?: string;
};
type SeedRun = {
  run_id: string;
  status: string;
  seed: number;
  as_of_date: string;
  created_at: string;
};

async function seedRequest<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(`/api/seed/${path}`, {
    method: body === undefined ? "GET" : "POST",
    credentials: "same-origin",
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  }).catch((error) => {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "Unable to reach the server. Check your connection.");
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.message ?? "The request could not be completed",
    );
  return data as T;
}

const STATUS: Record<Job["status"], { label: string; tone: string }> = {
  running: { label: "Running", tone: "amber" },
  succeeded: { label: "Completed", tone: "green" },
  failed: { label: "Failed", tone: "red" },
  timeout: { label: "Timed out", tone: "red" },
};
const SIZES = {
  small: "Small · 100 customers (seconds)",
  medium: "Medium · 1,000 customers (about a minute)",
  large: "Large · 10,000 customers (several minutes)",
};
const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString() : "—";

/** "small-n100-seed42-20261106" -> a readable name; anything unexpected is shown as-is. */
function describeRun(id: string) {
  const m =
    /^(small|medium|large|custom)-n(\d+)-seed(\d+)-(\d{4})(\d{2})(\d{2})$/.exec(
      id,
    );
  if (!m) return { name: id, detail: "", asOf: "", size: null, seed: null };
  const [, size, n, seed, y, mo, d] = m;
  return {
    size: (size in SIZES ? size : null) as keyof typeof SIZES | null,
    seed,
    name: `${size[0].toUpperCase()}${size.slice(1)} · ${Number(n).toLocaleString()} customers`,
    detail: `seed ${seed} · data as of ${d}/${mo}/${y}`,
    asOf: `${y}-${mo}-${d}`,
  };
}

function useJobs() {
  return useQuery({
    queryKey: ["seed", "jobs"],
    queryFn: ({ signal }) =>
      seedRequest<{ items: Job[] }>("jobs", undefined, signal),
    refetchInterval: (q) =>
      q.state.data?.items.some((j) => j.status === "running") ? 2000 : false,
    retry: false,
  });
}

// Order matches the stages of the full_setup job on the seed service.
const STEP_LABELS = [
  "Demo users",
  "Load data",
  "Product catalogue",
  "Sync delinquency",
  "Create cases",
  "Policy",
];
const NEXT_STEP = [
  "add the demo users",
  "load sample banking data",
  "load the product catalogue",
  "sync delinquency",
  "create collection cases",
  "add the policy",
];
const ACTION_STEP: Record<string, number> = {
  identity_seed: 0,
  banking_run: 1,
  products_seed: 2,
  delinquency_sync: 3,
  collections_bootstrap: 4,
  policies_seed: 5,
};

/** Read-only progress bar across the three set-up steps; the cards below are where the work happens. */
function Stepper({
  states,
  running,
}: {
  states: StepState[];
  running: number;
}) {
  return (
    <ol
      aria-label="Set-up progress"
      style={{
        listStyle: "none",
        margin: "0 0 16px",
        padding: "16px 20px",
        display: "flex",
        alignItems: "flex-start",
        background: "#fff",
        border: "1px solid rgba(0,0,0,.08)",
        borderRadius: 10,
      }}
    >
      {STEP_LABELS.map((label, i) => {
        const done = states[i] === "done";
        const active =
          running === i || (running < 0 && states[i] === "current");
        const color = done ? "#2e7d32" : active ? "#1b3b8f" : "#9aa3b2";
        const caption = done
          ? "Done"
          : running === i
            ? "Running…"
            : active
              ? "You are here"
              : "Waiting";
        return (
          <li
            key={label}
            aria-current={active ? "step" : undefined}
            style={{
              display: "flex",
              alignItems: "flex-start",
              flex: i < STEP_LABELS.length - 1 ? 1 : "none",
              gap: 10,
            }}
          >
            <span style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <span
                aria-hidden
                style={{
                  width: 32,
                  height: 32,
                  borderRadius: 999,
                  display: "grid",
                  placeItems: "center",
                  flex: "none",
                  fontWeight: 700,
                  color: done || active ? "#fff" : "#6b7280",
                  background: done || active ? color : "#e5e7eb",
                  boxShadow: active ? "0 0 0 4px rgba(27,59,143,.18)" : "none",
                }}
              >
                {done ? (
                  <Check size={16} />
                ) : running === i ? (
                  <Loader2 className="spin" size={16} />
                ) : (
                  i + 1
                )}
              </span>
              <span style={{ display: "grid", lineHeight: 1.25 }}>
                <strong style={{ fontSize: 14 }}>{label}</strong>
                <small style={{ color }}>{caption}</small>
              </span>
            </span>
            {i < STEP_LABELS.length - 1 && (
              <span
                aria-hidden
                style={{
                  flex: 1,
                  height: 2,
                  margin: "15px 14px 0",
                  background: done ? "#2e7d32" : "#e5e7eb",
                }}
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}

function ImpactList({
  tone,
  title,
  items,
}: {
  tone: "remove" | "keep";
  title: string;
  items: string[];
}) {
  const remove = tone === "remove";
  const Icon = remove ? X : Check;
  const color = remove ? "#c62828" : "#2e7d32";
  return (
    <div
      style={{
        border: "1px solid rgba(0,0,0,.1)",
        borderTop: `3px solid ${color}`,
        borderRadius: 8,
        padding: "12px 14px",
        background: "#fafbfc",
      }}
    >
      <strong style={{ display: "block", marginBottom: 8, fontSize: 14 }}>
        {title}
      </strong>
      <ul
        style={{
          listStyle: "none",
          margin: 0,
          padding: 0,
          display: "grid",
          gap: 8,
        }}
      >
        {items.map((item) => (
          <li
            key={item}
            style={{ display: "flex", gap: 8, fontSize: 13, lineHeight: 1.35 }}
          >
            <Icon
              size={15}
              aria-hidden
              style={{ color, flex: "none", marginTop: 1 }}
            />
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

type StepState = "done" | "current" | "locked" | "upcoming";

export function DataSeedPage() {
  const client = useQueryClient();
  const jobs = useJobs();
  const runs = useQuery({
    queryKey: ["seed", "runs"],
    queryFn: ({ signal }) =>
      seedRequest<{ items: SeedRun[] }>("runs", undefined, signal),
    retry: false,
  });
  // Progress is detected from the real services, so the guide reflects what is actually loaded.
  const delinquency = useQuery({
    queryKey: ["seed", "probe", "delinquency"],
    queryFn: ({ signal }) => delinquencyApi.list({ limit: 1 }, signal),
    retry: false,
  });
  const productProbe = useQuery({
    queryKey: ["seed", "probe", "products"],
    queryFn: ({ signal }) => policyApi.productCategories(signal),
    retry: false,
  });
  const policyProbe = useQuery({
    queryKey: ["seed", "probe", "policies"],
    queryFn: ({ signal }) => policyApi.list({ limit: 1 }, signal),
    retry: false,
  });
  const cases = useQuery({
    queryKey: ["seed", "probe", "collections"],
    queryFn: ({ signal }) => collections.summary(signal),
    retry: false,
  });

  const config = useQuery({
    queryKey: ["seed", "config"],
    queryFn: ({ signal }) =>
      seedRequest<{ expected_run_id: string | null }>(
        "config",
        undefined,
        signal,
      ),
    retry: false,
  });
  const expected = config.data?.expected_run_id ?? null;
  const want = expected ? describeRun(expected) : null;

  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState<SeedRun | null>(null);
  const [confirm, setConfirm] = useState("");
  const [clearing, setClearing] = useState(false);
  const [clearConfirm, setClearConfirm] = useState("");
  const activityRef = useRef<HTMLDivElement>(null);
  const { toasts, push, dismiss } = useToasts();
  // The job started from this page: its result is announced as a toast instead of leaving a log panel behind.
  const [fresh, setFresh] = useState<string | null>(null);
  const notified = useRef(new Set<string>());

  const busy = !!jobs.data?.items.some((j) => j.status === "running");
  const start = useMutation({
    mutationFn: (b: { action: string; params: Record<string, unknown> }) =>
      seedRequest<Job>("jobs", b),
    onSuccess: (job) => {
      setError("");
      setSelected(job.id);
      setFresh(job.id);
      setDeleting(null);
      setConfirm("");
      setClearing(false);
      setClearConfirm("");
      client.invalidateQueries({ queryKey: ["seed"] });
      requestAnimationFrame(() =>
        activityRef.current?.scrollIntoView?.({
          behavior: "smooth",
          block: "start",
        }),
      );
    },
    onError: (e: Error) => setError(e.message),
  });
  const detail = useQuery({
    queryKey: ["seed", "job", selected],
    queryFn: ({ signal }) =>
      seedRequest<Job>(`jobs/${selected}`, undefined, signal),
    enabled: !!selected,
    refetchInterval: (q) => (q.state.data?.status === "running" ? 1500 : false),
    retry: false,
  });
  const finishedId =
    detail.data && detail.data.status !== "running" ? detail.data.id : null;
  const { refetch: refetchRuns } = runs;
  const { refetch: refetchDelinquency } = delinquency;
  const { refetch: refetchCases } = cases;
  const { refetch: refetchProducts } = productProbe;
  const { refetch: refetchPolicies } = policyProbe;
  const finishedJob = detail.data;
  useEffect(() => {
    if (
      finishedJob &&
      finishedJob.status !== "running" &&
      finishedJob.id === fresh &&
      !notified.current.has(finishedJob.id)
    ) {
      notified.current.add(finishedJob.id);
      if (finishedJob.status === "succeeded")
        push({ tone: "success", title: `${finishedJob.summary} — completed` });
      else
        push({
          tone: "error",
          title: `${finishedJob.summary} — ${STATUS[finishedJob.status].label.toLowerCase()}`,
          description: "See the task output on this page for details.",
        });
    }
    if (finishedId) {
      void refetchRuns();
      void refetchDelinquency();
      void refetchCases();
      void refetchProducts();
      void refetchPolicies();
    }
  }, [
    finishedId,
    finishedJob,
    fresh,
    push,
    refetchRuns,
    refetchDelinquency,
    refetchCases,
    refetchProducts,
    refetchPolicies,
  ]);

  const disabled = busy || start.isPending;
  const loaded = runs.data?.items ?? [];
  const finished = (action: string, param?: (j: Job) => boolean) =>
    !!jobs.data?.items.some(
      (j) =>
        j.action === action && j.status === "succeeded" && (!param || param(j)),
    );
  // Same order as the stages of the full_setup job. Demo users cannot be probed from here, so they count as done once the
  // seed service has reported adding them; everything else is read from the real services.
  const dones = [
    finished("identity_seed") || finished("full_setup"),
    loaded.length > 0,
    !!productProbe.data?.available && productProbe.data.categories.length > 0,
    (delinquency.data?.total ?? 0) > 0,
    cases.data ? cases.data.active_cases + cases.data.closed_cases > 0 : false,
    (policyProbe.data?.total ?? 0) > 0,
  ];
  const current = dones.findIndex((d) => !d); // -1 when everything is done
  const stateOf = (i: number): StepState =>
    dones[i]
      ? "done"
      : i === current
        ? "current"
        : i > current
          ? "locked"
          : "upcoming";
  const job =
    detail.data?.id === fresh && detail.data.status === "succeeded"
      ? undefined
      : detail.data;
  const stepCount = dones.filter(Boolean).length;
  // The data set the services are configured for is already loaded, so a full run skips the (slow) load.
  const alreadyLoaded = !!expected && loaded.some((r) => r.run_id === expected);
  const runningJob = jobs.data?.items.find((j) => j.status === "running");

  return (
    <>
      <Toaster toasts={toasts} onDismiss={dismiss} />
      <PageHeader
        eyebrow="OPERATIONS"
        title="Set up sample data"
        description="One button sets up everything. The page checks what is already in place and shows where the setup is."
      />

      <Stepper
        states={dones.map((_, i) => stateOf(i))}
        running={
          runningJob
            ? runningJob.action === "full_setup"
              ? (runningJob.stage ?? 0)
              : (ACTION_STEP[runningJob.action] ?? -1)
            : -1
        }
      />

      <div ref={activityRef}>
        {error && (
          <p className="ws-pad" role="alert">
            {error}
          </p>
        )}
        <p className="ws-pad" role="status" style={{ fontWeight: 600 }}>
          {runs.isPending
            ? "Checking what is already set up…"
            : current === -1
              ? "All 6 stages are done. The system is ready to use."
              : `Progress: ${stepCount} of ${dones.length} stages done. Next: ${NEXT_STEP[current]}.`}
        </p>
        {job && (
          <Panel
            title={job.summary}
            description={
              job.status === "running"
                ? "In progress. This page updates by itself; you can leave it open."
                : `Finished ${when(job.finished_at)}`
            }
            action={
              <span
                style={{ display: "inline-flex", gap: 8, alignItems: "center" }}
              >
                {job.status === "running" && (
                  <Loader2 className="spin" size={16} />
                )}
                <Badge tone={STATUS[job.status].tone}>
                  {STATUS[job.status].label}
                </Badge>
                {job.status !== "running" && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setSelected(null)}
                  >
                    Dismiss
                  </Button>
                )}
              </span>
            }
          >
            <pre
              className="ws-pad"
              aria-label="Task output"
              style={{
                whiteSpace: "pre-wrap",
                maxHeight: 260,
                overflow: "auto",
                margin: 0,
              }}
            >
              {job.log || "Starting…"}
            </pre>
          </Panel>
        )}
        {busy && !job && (
          <p className="ws-pad" role="status">
            A task is already running. Other actions are paused until it
            finishes.
          </p>
        )}
      </div>

      <Panel
        title="Run data seeding"
        description="One click sets everything up, in order. It is safe to run again."
        action={
          <Button
            disabled={disabled || !expected}
            onClick={() =>
              start.mutate({
                action: "full_setup",
                params: { skip_load: alreadyLoaded },
              })
            }
          >
            {busy && runningJob?.action === "full_setup" ? (
              <>
                <Loader2 className="spin" size={15} /> Running…
              </>
            ) : current === -1 ? (
              "Run again"
            ) : (
              "Run data seeding"
            )}
          </Button>
        }
      >
        <div className="ws-pad" style={{ display: "grid", gap: 12 }}>
          <ol style={{ margin: 0, paddingLeft: 20, display: "grid", gap: 6 }}>
            <li>
              <strong>Demo users.</strong> Fictional staff to sign in with, such
              as <code>agent001</code> and <code>manager001</code> (shared
              password <code>12345678</code>), plus the roles and permissions
              list.
            </li>
            <li>
              <strong>Load data.</strong> Creates fictional customers, accounts
              and overdue payments
              {alreadyLoaded ? " (already loaded, so this is skipped)" : ""}.
            </li>
            <li>
              <strong>Product catalogue.</strong> Loads the sample products. The
              product categories offered when choosing a policy&apos;s scope
              come from here.
            </li>
            <li>
              <strong>Sync delinquency.</strong> Works out which accounts are
              overdue, and by how much.
            </li>
            <li>
              <strong>Create cases.</strong> Sets up the routing rules and opens
              a case for every overdue account.
            </li>
            <li>
              <strong>Policy.</strong> One draft policy for the days-past-due
              stages (before due date, due date, 1–7, 8–30, 31–60, 61–90 and 90+
              DPD). It is a draft, so nothing is activated.
            </li>
          </ol>
          {want ? (
            <p className="ws-muted">
              Data set: <strong>{want.name}</strong>
              {want.detail ? ` (${want.detail})` : ""}, as set in{" "}
              <code>BANKING_RUN_ID</code>. It can take from a few seconds to a
              minute.
            </p>
          ) : config.isSuccess ? (
            <p role="alert" className="field-error">
              <code>BANKING_RUN_ID</code> is not set, so the seed service does
              not know which data set to set up. Add it to <code>.env</code> and
              restart the services.
            </p>
          ) : null}
          {current === -1 && (
            <p>
              <Link href="/superadmin">Go to the platform overview →</Link>
            </p>
          )}
        </div>
      </Panel>

      <Panel
        title="Start over"
        description="Remove all data and begin again from the start. Your own sign-in is kept."
        action={
          <Button
            variant="destructive"
            disabled={disabled}
            onClick={() => {
              setClearing(true);
              setClearConfirm("");
            }}
          >
            Clear database…
          </Button>
        }
      >
        <p className="ws-pad ws-muted">
          Use this to reset the system to a clean state before loading sample
          data again.
        </p>
      </Panel>

      <details style={{ marginTop: 8 }}>
        <summary style={{ cursor: "pointer", padding: "8px 0" }}>
          Manage loaded data and see past activity
        </summary>
        <Panel
          title="Banking data currently loaded"
          description="Check a data set for problems, or remove one you no longer need."
        >
          <QueryState query={runs}>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Data set</th>
                    <th>Status</th>
                    <th>Loaded on</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {loaded.length ? (
                    loaded.map((r) => {
                      const d = describeRun(r.run_id);
                      return (
                        <tr key={r.run_id}>
                          <td>
                            <strong>{d.name}</strong>
                            <div className="ws-muted">
                              {d.detail || r.run_id}
                            </div>
                          </td>
                          <td>{r.status}</td>
                          <td>{when(r.created_at)}</td>
                          <td style={{ whiteSpace: "nowrap" }}>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={disabled}
                              onClick={() =>
                                start.mutate({
                                  action: "validate_run",
                                  params: { run_id: r.run_id },
                                })
                              }
                            >
                              Check data
                            </Button>{" "}
                            <Button
                              size="sm"
                              variant="destructive"
                              disabled={disabled}
                              onClick={() => {
                                setDeleting(r);
                                setConfirm("");
                              }}
                            >
                              Delete…
                            </Button>
                          </td>
                        </tr>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={4}>
                        Nothing loaded yet. Start with step 1.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </QueryState>
        </Panel>
        <Panel
          title="Recent activity"
          description="Everything run since the seed service started."
        >
          <QueryState query={jobs}>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Result</th>
                    <th>Started</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {jobs.data?.items.length ? (
                    jobs.data.items.map((j) => (
                      <tr key={j.id}>
                        <td>{j.summary}</td>
                        <td>
                          <Badge tone={STATUS[j.status].tone}>
                            {STATUS[j.status].label}
                          </Badge>
                        </td>
                        <td>{when(j.started_at)}</td>
                        <td>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setSelected(j.id);
                              activityRef.current?.scrollIntoView?.({
                                behavior: "smooth",
                                block: "start",
                              });
                            }}
                          >
                            Show details
                          </Button>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={4}>Nothing has been run yet.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </QueryState>
        </Panel>
      </details>

      <Dialog
        open={clearing}
        onOpenChange={setClearing}
        title="Clear the whole database?"
        description="Resets the system to a clean state so you can start again from step 1."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            start.mutate({
              action: "clear_database",
              params: { confirm: clearConfirm },
            });
          }}
        >
          <div className="dialog-body" style={{ display: "grid", gap: 16 }}>
            <div
              role="note"
              style={{
                display: "flex",
                gap: 10,
                alignItems: "flex-start",
                padding: "12px 14px",
                background: "#fdecea",
                color: "#8a1c1c",
                border: "1px solid #f5c2c0",
                borderRadius: 8,
                fontSize: 14,
              }}
            >
              <TriangleAlert size={18} aria-hidden style={{ flex: "none" }} />
              <span>
                <strong>This cannot be undone.</strong> There is no backup;
                everything listed as removed is gone for good.
              </span>
            </div>
            <div
              style={{
                display: "grid",
                gap: 12,
                gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
              }}
            >
              <ImpactList
                tone="remove"
                title="Will be removed"
                items={[
                  "Banking data and policies",
                  "Delinquency results and collection cases",
                  "All other users, teams and access requests",
                  "The audit log",
                ]}
              />
              <ImpactList
                tone="keep"
                title="Will be kept"
                items={[
                  "Your super administrator account (you stay signed in)",
                  "The roles and permissions catalog",
                ]}
              />
            </div>
            <label className="field">
              <span>
                To confirm, type <strong>CLEAR</strong>
              </span>
              <input
                aria-label="Type CLEAR to confirm"
                value={clearConfirm}
                onChange={(e) => setClearConfirm(e.target.value)}
                autoComplete="off"
                placeholder="CLEAR"
              />
            </label>
          </div>
          <div className="dialog-footer">
            <Button
              type="button"
              variant="ghost"
              onClick={() => setClearing(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="destructive"
              disabled={clearConfirm !== "CLEAR" || disabled}
            >
              Clear database
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete this banking data?"
        description="This removes the data set and everything generated with it: customers, accounts, repayments and events. Other data sets and the access catalog are not affected. This cannot be undone."
      >
        {deleting && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              start.mutate({
                action: "delete_run",
                params: { run_id: deleting.run_id, confirm },
              });
            }}
          >
            <div className="dialog-body">
              <label className="field">
                <span>
                  To confirm, type <strong>{deleting.run_id}</strong>
                </span>
                <input
                  aria-label="Type the data set id to confirm"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  autoComplete="off"
                />
              </label>
            </div>
            <div className="dialog-footer">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setDeleting(null)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="destructive"
                disabled={confirm !== deleting.run_id || disabled}
              >
                Delete data set
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </>
  );
}
