"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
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
  useAccounts,
  useCustomers,
  useReference,
  useSimMutation,
  type AccountDetail,
} from "@/lib/simulator/api";
import { DemoBanner, SeededBadge, StatusChip } from "./common";
import { AddProductDialog } from "./products";
import { BUSINESS_GROUPS, GROUP_ORDER, groupShort } from "@/lib/products";

const PAGE = 10;

export function AccountsPage() {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [search]);
  const [scope, setScope] = useState("all");
  const query = useAccounts({
    q: q || undefined,
    scope,
    limit: PAGE,
    offset: (page - 1) * PAGE,
  });
  return (
    <>
      <PageHeader
        eyebrow="BANKING SIMULATOR"
        title="Loans & accounts"
        description="Financing accounts with generated repayment schedules. Balances and overdue amounts are derived from schedule and posted payments."
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus size={15} /> New account
          </Button>
        }
      />
      <DemoBanner />
      <Panel
        title="Financing accounts"
        description={query.data ? `${query.data.total} accounts` : "Loading…"}
      >
        <div className="filter-toolbar">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search account or account holder…"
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
          </div>
        </div>
        <QueryState query={query}>
          {query.data &&
            (query.data.items.length ? (
              <>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>ACCOUNT</th>
                        <th>ACCOUNT HOLDER</th>
                        <th>PRODUCT</th>
                        <th>OUTSTANDING</th>
                        <th>OVERDUE</th>
                        <th>NEXT DUE</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {query.data.items.map((a) => (
                        <tr key={a.account_id}>
                          <td className="mono">
                            {a.account_number} {a.seeded && <SeededBadge />}{" "}
                            {a.status === "CLOSED" && (
                              <StatusChip value="COMPLETED" />
                            )}
                          </td>
                          <td>
                            <strong>{a.customer_name}</strong>
                            <br />
                            <small className="mono">{a.customer_ref}</small>
                          </td>
                          <td>
                            <strong>
                              {a.product_family ??
                                a.product_name ??
                                a.product_code}
                            </strong>
                            <br />
                            <small className="mono">
                              {a.product_code}
                              {groupShort(a.business_group)
                                ? ` · ${groupShort(a.business_group)}`
                                : ""}
                            </small>
                          </td>
                          <td className="ws-num">
                            {money(a.outstanding_balance)}
                          </td>
                          <td
                            className="ws-num"
                            style={{
                              color:
                                Number(a.overdue_amount) > 0
                                  ? "#c62828"
                                  : undefined,
                            }}
                          >
                            {money(a.overdue_amount)}
                          </td>
                          <td>
                            {a.next_due_date
                              ? `${day(a.next_due_date)} · ${money(a.next_due_amount)}`
                              : "—"}
                          </td>
                          <td>
                            <Link
                              className="ws-link-button"
                              href={`/cbs/accounts/${a.account_id}`}
                            >
                              Repayment simulator
                            </Link>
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
              <EmptyState message="No financing accounts yet. Create one for a simulated account." />
            ))}
        </QueryState>
      </Panel>
      {creating && <NewAccount onClose={() => setCreating(false)} />}
    </>
  );
}

export function NewAccount({
  onClose,
  customerId,
}: {
  onClose: () => void;
  customerId?: string;
}) {
  const router = useRouter();
  const ref = useReference();
  const customers = useCustomers({ status: "ACTIVE", limit: 100, offset: 0 });
  const [f, setF] = useState({
    customer_id: customerId ?? "",
    product_code: "",
    principal: "120000",
    term_months: "6",
    annual_rate_pct: "12",
    first_due_in_days: "30",
    timing: "upcoming" as "upcoming" | "overdue",
    overdue_days: "45",
  });
  const [addingProduct, setAddingProduct] = useState(false);
  const create = useSimMutation<Record<string, unknown>, AccountDetail>(
    () => "accounts",
  );
  const customer = f.customer_id || customers.data?.items[0]?.customer_id || "";
  const product = f.product_code || ref.data?.products[0]?.product_code || "";
  return (
    <>
      <Dialog
        open
        onOpenChange={(o) => !o && onClose()}
        title="New financing account"
        description="Synthetic demonstration terms; not a real bank product. Credit cards are not simulated in this release."
        wide
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate(
              {
                customer_id: customer,
                product_code: product,
                principal: f.principal,
                term_months: Number(f.term_months),
                annual_rate_pct: f.annual_rate_pct,
                ...(f.timing === "overdue"
                  ? { overdue_days: Number(f.overdue_days) }
                  : { first_due_in_days: Number(f.first_due_in_days) }),
              },
              {
                onSuccess: (a) => {
                  // Close first: a dialog left open would be restored, stuck, when the user comes back to this page.
                  onClose();
                  if (!customerId) router.push(`/cbs/accounts/${a.account_id}`);
                },
              },
            );
          }}
        >
          <div className="dialog-body form-grid">
            <label className="field">
              <span>Account</span>
              <select
                value={customer}
                onChange={(e) => setF({ ...f, customer_id: e.target.value })}
              >
                {customers.data?.items.map((c) => (
                  <option key={c.customer_id} value={c.customer_id}>
                    {c.customer_ref} · {c.full_name}
                  </option>
                ))}
              </select>
            </label>
            <div className="field">
              <label>
                <span>Product</span>
                <select
                  value={product}
                  onChange={(e) => setF({ ...f, product_code: e.target.value })}
                >
                  {[...GROUP_ORDER, "OTHER"].map((g) => {
                    const list = (ref.data?.products ?? []).filter((p) =>
                      g === "OTHER"
                        ? !p.business_group ||
                          !(p.business_group in BUSINESS_GROUPS)
                        : p.business_group === g,
                    );
                    if (!list.length) return null;
                    return (
                      <optgroup
                        key={g}
                        label={
                          g === "OTHER" ? "Other" : BUSINESS_GROUPS[g].name
                        }
                      >
                        {list.map((p) => (
                          <option key={p.product_code} value={p.product_code}>
                            {p.family ?? p.product_name} (
                            {p.method.replaceAll("_", " ").toLowerCase()})
                          </option>
                        ))}
                      </optgroup>
                    );
                  })}
                </select>
              </label>
              <button
                type="button"
                className="ws-link-button"
                style={{
                  marginTop: 6,
                  display: "inline-flex",
                  gap: 4,
                  alignItems: "center",
                }}
                onClick={() => setAddingProduct(true)}
              >
                <Plus size={14} /> Add more products
              </button>
            </div>
            <label className="field">
              <span>Principal (PKR)</span>
              <input
                type="number"
                min={1000}
                value={f.principal}
                onChange={(e) => setF({ ...f, principal: e.target.value })}
              />
            </label>
            <label className="field">
              <span>Term (monthly installments)</span>
              <input
                type="number"
                min={1}
                max={120}
                value={f.term_months}
                onChange={(e) => setF({ ...f, term_months: e.target.value })}
              />
            </label>
            <label className="field">
              <span>Annual markup rate %</span>
              <input
                type="number"
                min={0}
                max={60}
                step="0.1"
                value={f.annual_rate_pct}
                onChange={(e) =>
                  setF({ ...f, annual_rate_pct: e.target.value })
                }
              />
            </label>
            <label className="field">
              <span>Repayment status at creation</span>
              <select
                value={f.timing}
                onChange={(e) =>
                  setF({
                    ...f,
                    timing: e.target.value as "upcoming" | "overdue",
                  })
                }
              >
                <option value="upcoming">
                  Current: first installment is upcoming
                </option>
                <option value="overdue">
                  Overdue: back-dated, installments already missed
                </option>
              </select>
              <small className="field-help">
                Overdue loans are what the CMS picks up: the bank reports the
                missed installments and Collections opens a case.
              </small>
            </label>
            {f.timing === "overdue" ? (
              <label className="field">
                <span>First installment overdue by (days)</span>
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={f.overdue_days}
                  onChange={(e) => setF({ ...f, overdue_days: e.target.value })}
                />
                <small className="field-help">
                  Later monthly installments that have also passed are overdue
                  too (45 days = 2 missed installments).
                </small>
              </label>
            ) : (
              <label className="field">
                <span>First due in (days)</span>
                <input
                  type="number"
                  min={1}
                  max={120}
                  value={f.first_due_in_days}
                  onChange={(e) =>
                    setF({ ...f, first_due_in_days: e.target.value })
                  }
                />
                <small className="field-help">
                  Payment frequency is monthly in this release.
                </small>
              </label>
            )}
            <Notice error={create.error} />
          </div>
          <div className="dialog-footer">
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={!customer || !product || create.isPending}
            >
              Create account & schedule
            </Button>
          </div>
        </form>
      </Dialog>
      {addingProduct && (
        <AddProductDialog
          onClose={() => setAddingProduct(false)}
          onCreated={(p) =>
            setF((cur) => ({ ...cur, product_code: p.product_code }))
          }
        />
      )}
    </>
  );
}
