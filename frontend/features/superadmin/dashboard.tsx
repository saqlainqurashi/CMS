"use client";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { useDashboard } from "@/lib/api/hooks";
import { useSummary } from "@/lib/collections/hooks";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Donut, HBars } from "@/components/workspace/charts";
import { buckets, delinquencyApi, pkr } from "@/features/delinquency/api";

const words = (v: string) =>
  v
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");

/** Each source is queried independently so one unavailable service never blanks the whole overview. */
function Unavailable({ error }: { error: Error | null }) {
  return (
    <p className="ws-pad" role="alert">
      {error instanceof ApiError && error.status === 403
        ? "Your IAM permissions do not cover this data source."
        : (error?.message ?? "This data source is unavailable.")}
    </p>
  );
}
const Loading = () => (
  <p className="ws-pad" role="status">
    Loading…
  </p>
);

function Section({
  title,
  description,
  loading,
  error,
  children,
}: {
  title: string;
  description: string;
  loading: boolean;
  error: Error | null;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={title} style={{ marginBottom: 24 }}>
      <h2 className="ws-section-title" style={{ margin: "24px 0 4px" }}>
        {title}
      </h2>
      <p className="ws-muted" style={{ margin: "0 0 12px" }}>
        {description}
      </p>
      {loading ? <Loading /> : error ? <Unavailable error={error} /> : children}
    </section>
  );
}

function IdentitySection() {
  const q = useDashboard();
  const d = q.data;
  return (
    <Section
      title="Identity & access"
      description="Users, roles, teams and pending access changes."
      loading={q.isPending}
      error={q.error}
    >
      {d && (
        <>
          <KpiGrid>
            <Kpi label="Total users" value={d.totalUsers} icon="users" />
            <Kpi
              label="Active users"
              value={d.activeUsers}
              icon="check"
              tone="good"
              hint={`${d.inactiveUsers} inactive`}
            />
            <Kpi label="Roles" value={d.totalRoles} icon="shield" />
            <Kpi label="Active teams" value={d.activeTeams} icon="team" />
            <Kpi
              label="Pending access requests"
              value={d.pendingRequests}
              icon="flag"
              tone={d.pendingRequests ? "warn" : "default"}
            />
          </KpiGrid>
          <Panel title="Users by status">
            <div className="ws-pad">
              <HBars
                items={d.statuses.map((s) => ({
                  label: words(s.status),
                  value: s.count,
                  display: String(s.count),
                }))}
              />
            </div>
          </Panel>
        </>
      )}
    </Section>
  );
}

function CollectionsSection() {
  const q = useSummary();
  const s = q.data;
  const count = (g: Record<string, { cases: number }>) =>
    Object.entries(g)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => ({ label: words(k), value: v.cases }));
  return (
    <Section
      title="Collections"
      description="Case volumes and workload across the portfolio."
      loading={q.isPending}
      error={q.error}
    >
      {s && (
        <>
          <KpiGrid>
            <Kpi
              label="Active cases"
              value={s.active_cases}
              icon="briefcase"
              hint={`${s.closed_cases} closed`}
            />
            <Kpi
              label="Overdue amount"
              value={pkr(s.overdue_amount)}
              icon="wallet"
              tone="warn"
            />
            <Kpi
              label="Unassigned"
              value={s.unassigned_cases}
              icon="flag"
              tone={s.unassigned_cases ? "warn" : "default"}
            />
            <Kpi
              label="Escalated"
              value={s.escalated_cases}
              icon="alert"
              tone={s.escalated_cases ? "bad" : "default"}
            />
            <Kpi
              label="Follow-ups due"
              value={s.followups_due}
              icon="tasks"
              hint={`${s.overdue_tasks} overdue tasks`}
              tone={s.followups_due ? "warn" : "default"}
            />
          </KpiGrid>
          <div className="ws-grid-2">
            <Panel title="Cases by status">
              <div className="ws-pad">
                {Object.keys(s.by_status).length ? (
                  <Donut
                    label="Cases by status"
                    center={String(s.active_cases + s.closed_cases)}
                    caption="cases"
                    segments={count(s.by_status)}
                  />
                ) : (
                  <p className="ws-muted">No cases.</p>
                )}
              </div>
            </Panel>
            <Panel title="Active cases by bucket">
              <div className="ws-pad">
                {Object.keys(s.by_bucket).length ? (
                  <HBars
                    items={count(s.by_bucket).map((i) => ({
                      ...i,
                      display: String(i.value),
                    }))}
                  />
                ) : (
                  <p className="ws-muted">No active cases.</p>
                )}
              </div>
            </Panel>
          </div>
        </>
      )}
    </Section>
  );
}

function DelinquencySection() {
  // The range is anchored on synchronized banking data, never the machine's clock.
  const anchor = useQuery({
    queryKey: ["delinquency", "anchor"],
    queryFn: ({ signal }) =>
      delinquencyApi.list(
        { delinquent: "false", sort: "effective_date", limit: 1 },
        signal,
      ),
    retry: false,
  });
  const to = anchor.data?.items[0]?.snapshot.effective_date ?? "";
  const from = to ? `${to.slice(0, 4)}-01-01` : "";
  const q = useQuery({
    queryKey: ["delinquency", "dashboard", from, to],
    queryFn: ({ signal }) => delinquencyApi.dashboard(from, to, signal),
    enabled: !!from && !!to,
    retry: false,
  });
  const d = q.data;
  const empty = !anchor.isPending && !anchor.error && !to;
  return (
    <Section
      title="Delinquency"
      description="Overdue exposure from the synchronized banking run."
      loading={anchor.isPending || (!!to && q.isPending)}
      error={anchor.error ?? q.error}
    >
      {empty && (
        <p className="ws-pad">No synchronized banking data is available yet.</p>
      )}
      {d && (
        <>
          <KpiGrid>
            {d.total_customers !== undefined && (
              <Kpi
                label="Customers"
                value={d.total_customers.toLocaleString()}
                icon="users"
                hint={`${(d.total_accounts ?? 0).toLocaleString()} accounts`}
              />
            )}
            <Kpi
              label="Delinquent accounts"
              value={d.delinquent_accounts}
              icon="alert"
            />
            <Kpi
              label="Overdue exposure"
              value={pkr(d.overdue_exposure)}
              icon="wallet"
              tone="warn"
            />
            <Kpi
              label="Collection-eligible"
              value={d.eligible_accounts}
              icon="check"
            />
            <Kpi
              label="New in range"
              value={d.new_delinquent_accounts}
              hint={`${d.cured_accounts} cured`}
              icon="flag"
            />
          </KpiGrid>
          <div className="ws-grid-2">
            <Panel
              title="Accounts by bucket"
              description={`State as of ${d.latest_state_date ?? "n/a"}`}
            >
              <div className="ws-pad">
                <HBars
                  items={[...d.buckets]
                    .sort(
                      (a, b) =>
                        buckets.indexOf(a.bucket) - buckets.indexOf(b.bucket),
                    )
                    .map((b) => ({
                      label: b.bucket,
                      value: b.accounts,
                      display: `${b.accounts} · ${pkr(b.overdue_amount)}`,
                    }))}
                />
              </div>
            </Panel>
            <Panel title="Overdue exposure by product">
              <div className="ws-pad">
                {d.products.length ? (
                  <HBars
                    items={d.products.map((p) => ({
                      label: p.product,
                      value: Number(p.overdue_amount),
                      display: `${p.accounts} · ${pkr(p.overdue_amount)}`,
                    }))}
                  />
                ) : (
                  <p className="ws-muted">No delinquent products.</p>
                )}
              </div>
            </Panel>
          </div>
        </>
      )}
    </Section>
  );
}

export function SuperAdminDashboard() {
  return (
    <>
      <PageHeader
        eyebrow="SUPER ADMINISTRATOR"
        title="Platform overview"
        description="High-level aggregated figures across identity, collections and delinquency. Read-only; no customer-level detail."
      />
      <IdentitySection />
      <CollectionsSection />
      <DelinquencySection />
    </>
  );
}
