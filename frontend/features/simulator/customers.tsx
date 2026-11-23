"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Eye, Plus } from "lucide-react";
import {
  EmptyState,
  Notice,
  PageHeader,
  Panel,
  QueryState,
  SearchInput,
} from "@/components/ui/shared";
import { Pager } from "@/components/ui/pager";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  day,
  money,
  stamp,
  useCustomerAccounts,
  useCustomers,
  useReference,
  useSimMutation,
  type Customer,
} from "@/lib/simulator/api";
import { DemoBanner, SeededBadge, StatusChip } from "./common";
import { CaseStatus } from "./case-status";
import { SimulateOverdueDialog } from "./simulate-overdue";
import { NewAccount } from "./accounts";
import { TrailDialog } from "./trail";
import { groupShort } from "@/lib/products";

const PAGE = 10;

export function CustomersPage() {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [scope, setScope] = useState("all");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Customer | "new" | null>(null);
  const [viewing, setViewing] = useState<Customer | null>(null);
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [search]);
  const query = useCustomers({
    q: q || undefined,
    status: status || undefined,
    scope,
    limit: PAGE,
    offset: (page - 1) * PAGE,
  });
  const deactivate = useSimMutation<string>(
    (id) => `customers/${id}`,
    "DELETE",
  );
  return (
    <>
      <PageHeader
        eyebrow="BANKING SIMULATOR"
        title="Accounts"
        description="Fictional accounts of the simulated bank. Accounts are deactivated, never deleted, so financial history stays intact."
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus size={15} /> New account
          </Button>
        }
      />
      <DemoBanner />
      <Panel
        title="Account register"
        description={query.data ? `${query.data.total} accounts` : "Loading…"}
      >
        <div className="filter-toolbar">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search name or reference…"
          />
          <div className="filters">
            <select
              aria-label="Source"
              value={scope}
              onChange={(e) => {
                setScope(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">Source: All</option>
              <option value="sim">Created in simulator</option>
              <option value="seeded">Seeded (read-only)</option>
            </select>
            <select
              aria-label="Status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Status: All</option>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
            </select>
          </div>
        </div>
        <Notice error={deactivate.error} />
        <QueryState query={query}>
          {query.data &&
            (query.data.items.length ? (
              <>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>REFERENCE</th>
                        <th>NAME</th>
                        <th>CITY</th>
                        <th>BRANCH</th>
                        <th>STATUS</th>
                        <th aria-label="Actions" />
                      </tr>
                    </thead>
                    <tbody>
                      {query.data.items.map((c) => (
                        <tr key={c.customer_id}>
                          <td className="mono">{c.customer_ref}</td>
                          <td>
                            <strong>{c.full_name}</strong>{" "}
                            {c.seeded && <SeededBadge />}
                          </td>
                          <td>{c.city}</td>
                          <td>{c.branch_code}</td>
                          <td>
                            <StatusChip value={c.status} />
                          </td>
                          <td
                            style={{ textAlign: "right", whiteSpace: "nowrap" }}
                          >
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setViewing(c)}
                            >
                              View
                            </Button>
                            {!c.seeded && c.status === "ACTIVE" && (
                              <Button
                                size="sm"
                                variant="ghost"
                                title="Pick one of this account's loans and make it overdue"
                                onClick={() => setViewing(c)}
                              >
                                Simulate overdue
                              </Button>
                            )}
                            {!c.seeded && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setEditing(c)}
                              >
                                Edit
                              </Button>
                            )}
                            {!c.seeded && c.status === "ACTIVE" && (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={deactivate.isPending}
                                onClick={() => deactivate.mutate(c.customer_id)}
                              >
                                Deactivate
                              </Button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager
                  total={query.data.total}
                  page={page}
                  pageSize={PAGE}
                  onPage={setPage}
                  noun="accounts"
                />
              </>
            ) : (
              <EmptyState message="No simulated accounts yet. Create one to start a scenario." />
            ))}
        </QueryState>
      </Panel>
      {editing && (
        <CustomerForm
          customer={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      {viewing && (
        <CustomerDetail customer={viewing} onClose={() => setViewing(null)} />
      )}
    </>
  );
}

function CustomerForm({
  customer,
  onClose,
}: {
  customer: Customer | null;
  onClose: () => void;
}) {
  const ref = useReference();
  const [form, setForm] = useState({
    full_name: customer?.full_name ?? "",
    city: customer?.city ?? "Lahore",
    branch_code: customer?.branch_code ?? "",
    monthly_income: customer?.monthly_income ?? "100000",
  });
  const save = useSimMutation<Record<string, unknown>>(
    () => (customer ? `customers/${customer.customer_id}` : "customers"),
    customer ? "PATCH" : "POST",
  );
  const branch = form.branch_code || ref.data?.branches[0]?.branch_code || "";
  const valid =
    form.full_name.trim().length >= 2 &&
    form.city.trim().length >= 2 &&
    !!branch;
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={customer ? "Edit account" : "New account"}
      description="Fictional data only. Contact details are generated as non-routable placeholders."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(
            {
              ...form,
              branch_code: branch,
              monthly_income: String(form.monthly_income),
            },
            { onSuccess: onClose },
          );
        }}
      >
        <div className="dialog-body form-grid">
          <label className="field">
            <span>Full name</span>
            <input
              value={form.full_name}
              maxLength={120}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
            />
          </label>
          <label className="field">
            <span>City</span>
            <input
              value={form.city}
              maxLength={60}
              onChange={(e) => setForm({ ...form, city: e.target.value })}
            />
            <small className="field-help">
              City drives which collection team receives the case (Lahore →
              Lahore team).
            </small>
          </label>
          <label className="field" style={{ gridColumn: "1/-1" }}>
            <span>Branch</span>
            <select
              value={branch}
              onChange={(e) =>
                setForm({ ...form, branch_code: e.target.value })
              }
            >
              {ref.data?.branches.map((b) => (
                <option key={b.branch_code} value={b.branch_code}>
                  {b.branch_code} · {b.branch_name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Monthly income (PKR)</span>
            <input
              type="number"
              min={1}
              value={form.monthly_income}
              onChange={(e) =>
                setForm({ ...form, monthly_income: e.target.value })
              }
            />
          </label>
          <Notice error={save.error} />
        </div>
        <div className="dialog-footer">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={!valid || save.isPending}>
            {customer ? "Save changes" : "Create account"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function CustomerDetail({
  customer,
  onClose,
}: {
  customer: Customer;
  onClose: () => void;
}) {
  const accounts = useCustomerAccounts(customer.customer_id);
  const [overdueFor, setOverdueFor] = useState<string | null>(null);
  const [newLoan, setNewLoan] = useState(false);
  const [trailFor, setTrailFor] = useState<string | null>(null);
  const target = accounts.data?.items.find((a) => a.account_id === overdueFor);
  const trailTarget = accounts.data?.items.find(
    (a) => a.account_id === trailFor,
  );
  // One dialog at a time: the detail dialog steps aside while a child dialog is open and returns when it closes.
  const childOpen = newLoan || !!trailTarget || !!target;
  return (
    <>
      <Dialog
        open={!childOpen}
        onOpenChange={(o) => !o && onClose()}
        title={customer.full_name}
        description={`${customer.customer_ref} · account since ${day(customer.customer_since)}`}
        wide="xl"
      >
        <div className="dialog-body detail-grid">
          <div>
            <small>Identification (synthetic)</small>
            <strong className="mono">{customer.national_id_token}</strong>
          </div>
          <div>
            <small>Phone (placeholder)</small>
            <strong>{customer.phone_placeholder}</strong>
          </div>
          <div>
            <small>E-mail (placeholder)</small>
            <strong>{customer.email_placeholder}</strong>
          </div>
          <div>
            <small>City / branch</small>
            <strong>
              {customer.city} · {customer.branch_code}
            </strong>
          </div>
        </div>
        <div className="dialog-body" style={{ paddingTop: 0 }}>
          <h3 style={{ margin: "4px 0 10px", fontSize: 14 }}>
            Financing accounts
          </h3>
          <QueryState query={accounts}>
            {accounts.data &&
              (accounts.data.items.length ? (
                <table className="acct-table">
                  <thead>
                    <tr>
                      <th>ACCOUNT</th>
                      <th>PRODUCT</th>
                      <th>STATUS</th>
                      <th>OPENED</th>
                      <th>OUTSTANDING</th>
                      <th>OVERDUE</th>
                      <th>LAST PAYMENT</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {accounts.data.items.map((a) => {
                      const late =
                        a.status !== "CLOSED" && Number(a.overdue_amount) > 0;
                      return (
                        <tr
                          key={a.account_id}
                          className={late ? "is-late" : undefined}
                        >
                          <td data-label="Account" className="mono acct-nowrap">
                            {a.account_number}
                          </td>
                          <td data-label="Product">
                            <div className="acct-stack">
                              <span>
                                {a.product_family ?? a.product_name ?? "—"}
                              </span>
                              {groupShort(a.business_group) && (
                                <small className="ws-muted">
                                  {groupShort(a.business_group)}
                                </small>
                              )}
                            </div>
                          </td>
                          <td data-label="Status">
                            <div className="acct-stack">
                              {a.status === "CLOSED" ? (
                                <StatusChip value="COMPLETED" />
                              ) : late ? (
                                <>
                                  <StatusChip value="OVERDUE" />
                                  {a.overdue_since && (
                                    <small className="acct-since">
                                      since {day(a.overdue_since)}
                                      {a.overdue_days != null &&
                                        ` · ${a.overdue_days === 0 ? "from today" : `${a.overdue_days} day${a.overdue_days === 1 ? "" : "s"}`}`}
                                    </small>
                                  )}
                                  <CaseStatus accountId={a.account_id} />
                                </>
                              ) : (
                                <StatusChip value="ACTIVE" />
                              )}
                            </div>
                          </td>
                          <td data-label="Opened" className="acct-nowrap">
                            {day(a.opened_date)}
                          </td>
                          <td
                            data-label="Outstanding"
                            className="ws-num acct-nowrap"
                          >
                            {money(a.outstanding_balance)}
                          </td>
                          <td
                            data-label="Overdue"
                            className={`ws-num acct-nowrap${late ? " acct-late-amount" : ""}`}
                          >
                            {money(a.overdue_amount)}
                          </td>
                          <td data-label="Last payment">
                            {a.last_payment_at
                              ? stamp(a.last_payment_at)
                              : "No payment yet"}
                          </td>
                          <td data-label="" className="acct-actions">
                            <div className="acct-actions-inner">
                              <button
                                type="button"
                                className="icon-button"
                                title="View transaction trail"
                                aria-label={`View transaction trail for ${a.account_number}`}
                                onClick={() => setTrailFor(a.account_id)}
                              >
                                <Eye size={17} />
                              </button>
                              <Link
                                className="ws-link-button"
                                href={`/cbs/accounts/${a.account_id}`}
                                onClick={onClose}
                              >
                                Open
                              </Link>
                              {!a.seeded && a.status === "ACTIVE" && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setOverdueFor(a.account_id)}
                                >
                                  Simulate overdue
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <div className="empty-state">
                  <h3>No loan to make overdue</h3>
                  <p>
                    {customer.full_name} has no financing account yet. Create a
                    loan first, then come back to simulate an overdue.
                  </p>
                  {customer.status === "ACTIVE" && !customer.seeded && (
                    <Button onClick={() => setNewLoan(true)}>
                      <Plus size={15} /> Create a loan for this account
                    </Button>
                  )}
                </div>
              ))}
          </QueryState>
        </div>
      </Dialog>
      {newLoan && (
        <NewAccount
          customerId={customer.customer_id}
          onClose={() => setNewLoan(false)}
        />
      )}
      {trailTarget && (
        <TrailDialog
          accountId={trailTarget.account_id}
          accountNumber={trailTarget.account_number}
          customerName={customer.full_name}
          onClose={() => setTrailFor(null)}
        />
      )}
      {target && (
        <SimulateOverdueDialog
          accountId={target.account_id}
          accountNumber={target.account_number}
          customerName={customer.full_name}
          onClose={() => setOverdueFor(null)}
        />
      )}
    </>
  );
}
