"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/error";
import { PageHeader, Panel, Badge } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ColumnChart, LineChart } from "@/components/workspace/charts";
import { buckets, delinquencyApi, pkr, type History } from "./api";

function Feedback({
  loading,
  error,
  empty,
}: {
  loading: boolean;
  error: Error | null;
  empty?: boolean;
}) {
  if (loading)
    return (
      <p className="ws-pad" role="status">
        Loading banking records…
      </p>
    );
  if (error)
    return (
      <p className="ws-pad" role="alert">
        {error instanceof ApiError && error.status === 403
          ? "Access denied. Your IAM permissions or portfolio scope do not cover these records."
          : error.message}
      </p>
    );
  if (empty)
    return (
      <p className="ws-pad">
        No records available for this selection. A worker must synchronize the
        selected banking run before data appears.
      </p>
    );
  return null;
}
function Pagination({
  offset,
  total,
  setOffset,
}: {
  offset: number;
  total: number;
  setOffset: (n: number) => void;
}) {
  return (
    <div
      className="ws-pad"
      style={{ display: "flex", gap: 12, alignItems: "center" }}
    >
      <button
        disabled={offset === 0}
        onClick={() => setOffset(Math.max(0, offset - 50))}
      >
        Previous
      </button>
      <span>
        {total ? `${offset + 1}–${Math.min(offset + 50, total)}` : "0"} of{" "}
        {total}
      </span>
      <button
        disabled={offset + 50 >= total}
        onClick={() => setOffset(offset + 50)}
      >
        Next
      </button>
    </div>
  );
}
function DateRange({
  from,
  to,
  setFrom,
  setTo,
}: {
  from: string;
  to: string;
  setFrom: (v: string) => void;
  setTo: (v: string) => void;
}) {
  return (
    <div
      className="ws-pad"
      style={{ display: "flex", gap: 16, flexWrap: "wrap" }}
    >
      <label>
        From{" "}
        <input
          aria-label="From date"
          type="date"
          value={from}
          onChange={(e) => setFrom(e.target.value)}
        />
      </label>
      <label>
        To{" "}
        <input
          aria-label="To date"
          type="date"
          value={to}
          onChange={(e) => setTo(e.target.value)}
        />
      </label>
    </div>
  );
}
function useDates() {
  const anchor = useQuery({
    queryKey: ["delinquency", "anchor"],
    queryFn: ({ signal }) =>
      delinquencyApi.list(
        { delinquent: "false", sort: "effective_date", limit: 1 },
        signal,
      ),
    retry: false,
  });
  const latest = anchor.data?.items[0]?.snapshot.effective_date ?? "";
  const [fromInput, setFrom] = useState("");
  const [toInput, setTo] = useState("");
  // Derive the initial range from synchronized banking data, never the machine's current date.
  const to = toInput || latest;
  const from = fromInput || (to ? `${to.slice(0, 4)}-01-01` : "");
  return { anchor, from, to, setFrom, setTo };
}
export function DelinquencyDashboard() {
  const { anchor, from, to, setFrom, setTo } = useDates();
  const query = useQuery({
    queryKey: ["delinquency", "dashboard", from, to],
    queryFn: ({ signal }) => delinquencyApi.dashboard(from, to, signal),
    enabled: !!from && !!to,
    retry: false,
  });
  const d = query.data;
  return (
    <>
      <PageHeader
        eyebrow="BANKING OPERATIONS"
        title="Delinquency management"
        description="Observed delinquency from the synchronized banking run. Synthetic policies are development assumptions."
        actions={<Link href="/delinquency/accounts">View accounts →</Link>}
      />
      <DateRange {...{ from, to, setFrom, setTo }} />
      <Feedback
        loading={anchor.isPending || (!!to && query.isPending)}
        error={anchor.error ?? query.error}
        empty={!anchor.isPending && !anchor.data?.total}
      />
      {d && (
        <>
          <p className="ws-pad">
            Source: {d.source_context} · State dates: {d.oldest_state_date}–
            {d.latest_state_date}
          </p>
          <KpiGrid>
            <Kpi
              label="Delinquent accounts"
              value={String(d.delinquent_accounts)}
            />
            <Kpi label="Overdue exposure" value={pkr(d.overdue_exposure)} />
            <Kpi
              label="Eligible accounts"
              value={String(d.eligible_accounts)}
            />
            <Kpi
              label="Cure transitions in range"
              value={String(d.cured_accounts)}
            />
          </KpiGrid>
          <p className="ws-pad">
            New delinquency transitions in range: {d.new_delinquent_accounts}.{" "}
            <Link href="/delinquency/cures">View cure history →</Link>
          </p>
          <div className="ws-grid-2">
            <Panel
              title="Bucket distribution"
              description="Accounts in current synchronized state"
            >
              <div className="ws-pad">
                <ColumnChart
                  label="Account count by bucket"
                  data={d.buckets.map((b) => ({
                    label: b.bucket,
                    value: b.accounts,
                  }))}
                />
              </div>
            </Panel>
            <Panel
              title="Observed overdue exposure"
              description="Only accounts observed on each date are included; coverage may vary."
            >
              <div className="ws-pad">
                {d.observed_exposure_trend.length ? (
                  <LineChart
                    label="Observed overdue exposure"
                    labels={d.observed_exposure_trend.map(
                      (t) => t.effective_date,
                    )}
                    series={[
                      {
                        name: "PKR overdue",
                        values: d.observed_exposure_trend.map((t) =>
                          Number(t.overdue_amount),
                        ),
                      },
                    ]}
                    format={pkr}
                  />
                ) : (
                  <p>No observations in this date range.</p>
                )}
              </div>
            </Panel>
          </div>
          <Panel title="Delinquency by product">
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Accounts</th>
                    <th>Overdue</th>
                  </tr>
                </thead>
                <tbody>
                  {d.products.map((p) => (
                    <tr key={p.product}>
                      <td>{p.product}</td>
                      <td>{p.accounts}</td>
                      <td>{pkr(p.overdue_amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <Panel title="Observed bucket migrations">
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>From</th>
                    <th>To</th>
                    <th>Transitions</th>
                  </tr>
                </thead>
                <tbody>
                  {d.bucket_migrations.map((m) => (
                    <tr key={`${m.from_bucket}-${m.to_bucket}`}>
                      <td>{m.from_bucket}</td>
                      <td>{m.to_bucket}</td>
                      <td>{m.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!d.bucket_migrations.length && (
              <p className="ws-pad">
                No bucket migrations recorded in this range.
              </p>
            )}
          </Panel>
        </>
      )}
    </>
  );
}
export function DelinquentAccounts() {
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [offset, setOffset] = useState(0);
  const change = (key: string, value: string) => {
    setFilters({ ...filters, [key]: value });
    setOffset(0);
  };
  const query = useQuery({
    queryKey: ["delinquency", "accounts", filters, offset],
    queryFn: ({ signal }) =>
      delinquencyApi.list({ ...filters, limit: 50, offset }, signal),
    retry: false,
  });
  return (
    <>
      <PageHeader
        eyebrow="DELINQUENCY"
        title="Delinquent accounts"
        description="Server-filtered banking records within your IAM scope."
        actions={<Link href="/delinquency">Dashboard →</Link>}
      />
      <Panel title="Portfolio filters">
        <div
          className="ws-pad"
          style={{ display: "flex", gap: 16, flexWrap: "wrap" }}
        >
          <label>
            Bucket{" "}
            <select
              aria-label="Bucket"
              value={filters.bucket ?? ""}
              onChange={(e) => change("bucket", e.target.value)}
            >
              <option value="">All delinquent</option>
              {buckets
                .filter((b) => b !== "CURRENT")
                .map((b) => (
                  <option key={b}>{b}</option>
                ))}
            </select>
          </label>
          <label>
            Product{" "}
            <select
              aria-label="Product"
              value={filters.product ?? ""}
              onChange={(e) => change("product", e.target.value)}
            >
              <option value="">All products</option>
              {["PERSONAL_LOAN", "CREDIT_CARD", "ASSET_FINANCING"].map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
          <label>
            Branch{" "}
            <input
              aria-label="Branch"
              value={filters.branch ?? ""}
              onChange={(e) => change("branch", e.target.value)}
            />
          </label>
          <label>
            Risk{" "}
            <select
              aria-label="Risk band"
              value={filters.risk_band ?? ""}
              onChange={(e) => change("risk_band", e.target.value)}
            >
              <option value="">All bands</option>
              {["LOW", "MEDIUM", "HIGH", "VERY_HIGH"].map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </label>
          <label>
            Sort{" "}
            <select
              aria-label="Sort"
              value={filters.sort ?? "dpd"}
              onChange={(e) => change("sort", e.target.value)}
            >
              <option value="dpd">DPD descending</option>
              <option value="overdue_amount">Overdue descending</option>
              <option value="effective_date">Effective date descending</option>
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={filters.eligible === "true"}
              onChange={(e) =>
                change("eligible", e.target.checked ? "true" : "")
              }
            />{" "}
            Eligible only
          </label>
          <label>
            <input
              type="checkbox"
              checked={filters.worsening === "true"}
              onChange={(e) =>
                change("worsening", e.target.checked ? "true" : "")
              }
            />{" "}
            Worsening at latest observation
          </label>
        </div>
      </Panel>
      <Feedback
        loading={query.isPending}
        error={query.error}
        empty={query.data?.total === 0}
      />
      {query.data && (
        <Panel title="Account portfolio">
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Account / customer</th>
                  <th>Product / branch</th>
                  <th>DPD</th>
                  <th>Bucket</th>
                  <th>Overdue PKR</th>
                  <th>Eligible</th>
                  <th>As of</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map(({ snapshot: s }) => (
                  <tr key={s.account_id}>
                    <td>
                      <Link href={`/delinquency/accounts/${s.account_id}`}>
                        {s.account_id}
                      </Link>
                      <br />
                      {s.customer_ref}
                    </td>
                    <td>
                      {s.product}
                      <br />
                      {s.branch}
                    </td>
                    <td>{s.dpd}</td>
                    <td>
                      <Badge>{s.bucket}</Badge>
                    </td>
                    <td>{pkr(s.overdue_amount)}</td>
                    <td>{s.is_collection_eligible ? "Yes" : "No"}</td>
                    <td>{s.effective_date}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            offset={offset}
            total={query.data.total}
            setOffset={setOffset}
          />
        </Panel>
      )}
    </>
  );
}
function HistoryTable({ rows }: { rows: History[] }) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Effective date</th>
            <th>Change</th>
            <th>Previous → current DPD</th>
            <th>Previous → current bucket</th>
            <th>Overdue</th>
            <th>Recorded / cutoff</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((h) => (
            <tr key={h.id}>
              <td>{h.effective_date}</td>
              <td>
                {h.event_type}
                {!h.applied_to_current && " (history only)"}
              </td>
              <td>
                {h.previous?.dpd ?? "—"} → {h.snapshot.dpd}
              </td>
              <td>
                {h.previous?.bucket ?? "—"} → {h.snapshot.bucket}
              </td>
              <td>{pkr(h.snapshot.overdue_amount)}</td>
              <td>
                {h.processed_at}
                <br />
                {h.posting_cutoff}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function DelinquencyDetails({ id }: { id: string }) {
  const [offset, setOffset] = useState(0);
  const account = useQuery({
    queryKey: ["delinquency", id],
    queryFn: ({ signal }) => delinquencyApi.account(id, signal),
    retry: false,
  });
  const history = useQuery({
    queryKey: ["delinquency", id, "history", offset],
    queryFn: ({ signal }) => delinquencyApi.history(id, offset, signal),
    retry: false,
  });
  const s = account.data?.snapshot;
  const observations = [...(history.data?.items ?? [])].reverse();
  return (
    <>
      <PageHeader
        eyebrow="DELINQUENCY ACCOUNT"
        title={s?.customer_ref ?? "Account delinquency"}
        description={id}
        actions={<Link href="/delinquency/accounts">← Accounts</Link>}
      />
      <Feedback loading={account.isPending} error={account.error} />
      {s && (
        <>
          <KpiGrid>
            <Kpi label="DPD" value={String(s.dpd)} />
            <Kpi label="Overdue amount" value={pkr(s.overdue_amount)} />
            <Kpi
              label="Overdue obligations"
              value={String(s.overdue_obligation_count)}
            />
            <Kpi label="Bucket" value={s.bucket} />
          </KpiGrid>
          <Panel title="Source and eligibility">
            <div className="ws-pad">
              <p>
                {s.product} · {s.branch} · Risk: {s.risk_band ?? "Unavailable"}
              </p>
              <p>
                Collections eligible: {s.is_collection_eligible ? "Yes" : "No"}{" "}
                · Delinquency started: {s.delinquency_start_date ?? "—"} ·
                Oldest unpaid due: {s.oldest_unpaid_due_date ?? "—"}
              </p>
              <p>
                Business date: {s.effective_date} · Source: {s.source_system} ·
                Policy: {s.policy_version}
              </p>
            </div>
          </Panel>
        </>
      )}
      <Feedback
        loading={history.isPending}
        error={history.error}
        empty={history.data?.total === 0}
      />
      {history.data && (
        <>
          <div className="ws-grid-2">
            <Panel
              title="DPD history"
              description="Observations on the selected history page"
            >
              <div className="ws-pad">
                <LineChart
                  label="DPD history"
                  labels={observations.map(
                    (h, i) => `${h.effective_date} · ${i + 1}`,
                  )}
                  series={[
                    {
                      name: "DPD",
                      values: observations.map((h) => h.snapshot.dpd),
                    },
                  ]}
                />
              </div>
            </Panel>
            <Panel
              title="Overdue amount history"
              description="PKR observations on the selected history page"
            >
              <div className="ws-pad">
                <LineChart
                  label="Overdue history"
                  labels={observations.map(
                    (h, i) => `${h.effective_date} · ${i + 1}`,
                  )}
                  series={[
                    {
                      name: "Overdue",
                      values: observations.map((h) =>
                        Number(h.snapshot.overdue_amount),
                      ),
                    },
                  ]}
                  format={pkr}
                />
              </div>
            </Panel>
          </div>
          <Panel title="Account timeline">
            <HistoryTable rows={history.data.items} />
            <Pagination {...{ offset, setOffset }} total={history.data.total} />
          </Panel>
        </>
      )}
    </>
  );
}
export function CureHistory() {
  const { anchor, from, to, setFrom, setTo } = useDates();
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: ["delinquency", "cures", from, to, offset],
    queryFn: ({ signal }) => delinquencyApi.cures(from, to, offset, signal),
    enabled: !!from && !!to,
    retry: false,
  });
  return (
    <>
      <PageHeader
        eyebrow="DELINQUENCY"
        title="Cure history"
        description="Cure transitions preserve the previous bucket and DPD. Loan balances and collection cases remain owned by their services."
        actions={<Link href="/delinquency">Dashboard →</Link>}
      />
      <DateRange
        {...{ from, to }}
        setFrom={(v) => {
          setFrom(v);
          setOffset(0);
        }}
        setTo={(v) => {
          setTo(v);
          setOffset(0);
        }}
      />
      <Feedback
        loading={anchor.isPending || (!!to && query.isPending)}
        error={anchor.error ?? query.error}
        empty={
          !anchor.isPending && (!anchor.data?.total || query.data?.total === 0)
        }
      />
      {query.data && (
        <Panel title="Recorded cures">
          <HistoryTable rows={query.data.items} />
          <Pagination {...{ offset, setOffset }} total={query.data.total} />
        </Panel>
      )}
    </>
  );
}
