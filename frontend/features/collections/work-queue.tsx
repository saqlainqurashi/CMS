"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import {
  PageHeader,
  Panel,
  QueryState,
  SearchInput,
} from "@/components/ui/shared";
import { DataTable } from "@/components/tables/data-table";
import { useSession } from "@/app/providers";
import { useCases } from "@/lib/collections/hooks";
import type { CaseSummary, CaseView } from "@/lib/collections/types";
import type { ListParams } from "@/lib/api/types";
import { BUCKETS, Chip, PRODUCTS, dateTime, label, money } from "./common";
import { productLine } from "@/lib/products";

const VIEWS: { id: CaseView; label: string }[] = [
  { id: "my", label: "My cases" },
  { id: "team", label: "Team" },
  { id: "unassigned", label: "Unassigned" },
  { id: "escalated", label: "Escalated" },
  { id: "followup_due", label: "Follow-up due" },
  { id: "closed", label: "Closed" },
  { id: "all", label: "All visible" },
];

export function WorkQueue() {
  const session = useSession();
  const [view, setView] = useState<CaseView>("my");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [bucket, setBucket] = useState("");
  const [product, setProduct] = useState("");
  const [priority, setPriority] = useState("");
  const [params, setParams] = useState<ListParams>({
    page: 1,
    pageSize: 8,
    sort: "priority",
    direction: "desc",
  });
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(search);
      setParams((p) => ({ ...p, page: 1 }));
    }, 250);
    return () => clearTimeout(t);
  }, [search]);

  const pageSize = params.pageSize ?? 8;
  const query = useCases({
    view,
    q: q || undefined,
    bucket: bucket || undefined,
    product_category: product || undefined,
    priority: priority || undefined,
    sort: params.sort,
    direction: params.direction,
    limit: pageSize,
    offset: ((params.page ?? 1) - 1) * pageSize,
  });
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setParams((p) => ({ ...p, page: 1 }));
    };

  const columns: ColumnDef<CaseSummary>[] = [
    {
      id: "case_number",
      header: "CASE",
      enableSorting: true,
      cell: ({ row }) => (
        <div className="cell-stack">
          <Link
            className="ws-link-button"
            href={`/collections/cases/${row.original.case_id}`}
          >
            {row.original.case_number}
          </Link>
          <small className="mono">{row.original.account.account_number}</small>
        </div>
      ),
    },
    {
      id: "customer_name",
      header: "CUSTOMER",
      enableSorting: true,
      cell: ({ row }) => (
        <div className="cell-stack">
          <strong>{row.original.customer.display_name}</strong>
          <small>
            {productLine(
              row.original.account,
              label(row.original.account.product_category),
            )}
          </small>
        </div>
      ),
    },
    {
      id: "dpd",
      header: "DPD",
      enableSorting: true,
      cell: ({ row }) => (
        <span className="ws-num">{row.original.financial.dpd}</span>
      ),
    },
    {
      id: "overdue_amount",
      header: "OVERDUE",
      enableSorting: true,
      cell: ({ row }) => (
        <span className="ws-num">
          {money(
            row.original.financial.overdue_amount,
            row.original.account.currency,
          )}
        </span>
      ),
    },
    {
      id: "priority",
      header: "PRIORITY",
      enableSorting: true,
      cell: ({ row }) => <Chip value={row.original.priority} />,
    },
    {
      id: "status",
      header: "STATUS",
      cell: ({ row }) => <Chip value={row.original.status} />,
    },
    {
      id: "owner",
      header: "OWNER",
      cell: ({ row }) => {
        const o = row.original.ownership;
        return o.assigned_user_id ? (
          <span>
            {o.assigned_user_id === session.id ? "You" : "Assigned"}
            <small className="ws-muted"> · {o.assigned_team_id ?? ""}</small>
          </span>
        ) : (
          <span className="ws-muted">
            Unassigned · {o.assigned_team_id ?? "no team"}
          </span>
        );
      },
    },
    {
      id: "next_followup_at",
      header: "NEXT FOLLOW-UP",
      enableSorting: true,
      cell: ({ row }) => dateTime(row.original.next_followup_at),
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="COLLECTIONS"
        title="Case work queues"
        description="Server-side filtered and authorized: you only receive the cases your IAM permissions and scopes allow."
      />
      <div className="tabs-list" role="tablist" aria-label="Work queues">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            role="tab"
            aria-selected={view === v.id}
            data-state={view === v.id ? "active" : "inactive"}
            onClick={() => {
              setView(v.id);
              setParams((p) => ({ ...p, page: 1 }));
            }}
          >
            {v.label}
          </button>
        ))}
      </div>
      <Panel
        title={VIEWS.find((v) => v.id === view)?.label ?? ""}
        description={query.data ? `${query.data.total} cases` : "Loading…"}
      >
        <div className="filter-toolbar">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search case, account, customer…"
          />
          <div className="filters">
            <select
              aria-label="Bucket"
              value={bucket}
              onChange={(e) => reset(setBucket)(e.target.value)}
            >
              <option value="">Bucket: All</option>
              {BUCKETS.map((b) => (
                <option key={b} value={b}>
                  {label(b)}
                </option>
              ))}
            </select>
            <select
              aria-label="Product"
              value={product}
              onChange={(e) => reset(setProduct)(e.target.value)}
            >
              <option value="">Product: All</option>
              {PRODUCTS.map((b) => (
                <option key={b} value={b}>
                  {label(b)}
                </option>
              ))}
            </select>
            <select
              aria-label="Priority"
              value={priority}
              onChange={(e) => reset(setPriority)(e.target.value)}
            >
              <option value="">Priority: All</option>
              {["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((b) => (
                <option key={b} value={b}>
                  {label(b)}
                </option>
              ))}
            </select>
          </div>
        </div>
        <QueryState query={query}>
          {query.data && (
            <DataTable
              data={{
                items: query.data.items,
                total: query.data.total,
                page: params.page ?? 1,
                pageSize,
              }}
              columns={columns}
              params={params}
              onParams={setParams}
            />
          )}
        </QueryState>
      </Panel>
    </>
  );
}
