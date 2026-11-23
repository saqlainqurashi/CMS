"use client";
import { useRouter } from "next/navigation";
import { PageHeader, QueryState } from "@/components/ui/shared";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Chip, dateTime, label, money } from "@/features/collections/common";
import {
  STATE_LABEL,
  latestRecoveryEscalation,
} from "@/lib/collections/recovery";
import { useReferrals } from "@/lib/collections/recovery-hooks";
import { productLine } from "@/lib/products";

type Row = NonNullable<ReturnType<typeof useReferrals>["data"]>[number];

const columns: Column<Row>[] = [
  {
    key: "customer",
    header: "CUSTOMER",
    sort: (a, b) =>
      a.summary.customer.display_name.localeCompare(
        b.summary.customer.display_name,
      ),
    cell: (r) => (
      <div className="cell-stack">
        <strong>{r.summary.customer.display_name}</strong>
        <small className="mono">
          {r.summary.case_number} · {r.summary.account.account_number}
        </small>
      </div>
    ),
  },
  {
    key: "product",
    header: "PRODUCT",
    cell: (r) =>
      productLine(r.summary.account, label(r.summary.account.product_category)),
  },
  {
    key: "overdue",
    header: "OVERDUE",
    align: "right",
    sort: (a, b) =>
      Number(a.summary.financial.overdue_amount) -
      Number(b.summary.financial.overdue_amount),
    cell: (r) => (
      <div className="cell-stack">
        <strong>{money(r.summary.financial.overdue_amount)}</strong>
        <small>{r.summary.financial.dpd} DPD</small>
      </div>
    ),
  },
  {
    key: "priority",
    header: "PRIORITY",
    cell: (r) => <Chip value={r.summary.priority} />,
  },
  { key: "state", header: "STATUS", cell: (r) => STATE_LABEL[r.state] },
  {
    key: "reason",
    header: "WHY REFERRED",
    cell: (r) => {
      const e = latestRecoveryEscalation(r.detail?.escalations);
      return e ? (
        <div className="cell-stack">
          <span>{e.reason}</span>
          <small>{dateTime(e.escalated_at)}</small>
        </div>
      ) : (
        "—"
      );
    },
  },
];

export function ReferralsPage() {
  const router = useRouter();
  const query = useReferrals();
  return (
    <>
      <PageHeader
        eyebrow="RECOVERY & LEGAL"
        title="Referral queue"
        description="Open a referral to read the file and record your decision."
      />
      <QueryState query={query}>
        <ListTable
          label="Referrals"
          rows={query.data ?? []}
          columns={columns}
          rowKey={(r) => r.summary.case_id}
          searchText={(r) =>
            `${r.summary.customer.display_name} ${r.summary.case_number} ${r.summary.account.account_number}`
          }
          searchPlaceholder="Search customer, case or account…"
          filters={[
            {
              id: "state",
              label: "Status",
              options: Object.values(STATE_LABEL),
              match: (r, v) => STATE_LABEL[r.state] === v,
            },
          ]}
          onRowClick={(r) =>
            router.push(`/recovery-review/referrals/${r.summary.case_id}`)
          }
          emptyMessage="No referrals have been assigned to you."
        />
      </QueryState>
    </>
  );
}
