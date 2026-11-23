"use client";
import { useState } from "react";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { useFlash } from "@/components/workspace/use-flash";
import { pkr, pkrCompact } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  initialCollateral,
  type Collateral,
  type CollateralStatus,
} from "./data";

const NEXT: Partial<
  Record<CollateralStatus, { label: string; to: CollateralStatus }>
> = {
  "Under review": {
    label: "Authorize repossession",
    to: "Repossession authorized",
  },
  "Repossession authorized": { label: "Mark repossessed", to: "Repossessed" },
  Repossessed: { label: "Record sale", to: "Sold" },
};
const tone = (s: CollateralStatus) =>
  s === "Sold"
    ? "green"
    : s === "Released"
      ? "gray"
      : s === "Repossessed"
        ? "blue"
        : s === "Repossession authorized"
          ? "amber"
          : "gray";

export function CollateralPage() {
  const [items, setItems] = useState<Collateral[]>(initialCollateral);
  const { flash, node } = useFlash();
  const move = (a: Collateral, to: CollateralStatus) => {
    setItems((l) => l.map((x) => (x.id === a.id ? { ...x, status: to } : x)));
    flash(`${a.asset}: ${to.toLowerCase()} (demo only — not saved).`);
  };

  const columns: Column<Collateral>[] = [
    {
      key: "asset",
      header: "ASSET",
      cell: (a) => (
        <div className="cell-stack">
          <strong>{a.asset}</strong>
          <small className="mono">{a.registration}</small>
        </div>
      ),
    },
    {
      key: "customer",
      header: "CUSTOMER",
      cell: (a) => {
        const c = caseById(a.caseId)!;
        return (
          <div className="cell-stack">
            <span>{c.customer}</span>
            <small className="mono">{c.accountNumber}</small>
          </div>
        );
      },
    },
    {
      key: "dpd",
      header: "DPD",
      sort: (a, b) => caseById(a.caseId)!.dpd - caseById(b.caseId)!.dpd,
      cell: (a) => <span className="ws-num">{caseById(a.caseId)!.dpd}</span>,
    },
    {
      key: "value",
      header: "EST. VALUE",
      align: "right",
      sort: (a, b) => a.estimatedValue - b.estimatedValue,
      cell: (a) => <span className="ws-num">{pkr(a.estimatedValue)}</span>,
    },
    {
      key: "status",
      header: "STATUS",
      cell: (a) => <Status value={a.status} tone={tone(a.status)} />,
    },
    {
      key: "act",
      header: "",
      align: "right",
      cell: (a) => {
        const n = NEXT[a.status];
        return n ? (
          <Button size="sm" variant="outline" onClick={() => move(a, n.to)}>
            {n.label}
          </Button>
        ) : null;
      },
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="RECOVERY"
        title="Collateral recovery"
        description="Financed assets on delinquent asset-finance accounts, from review through repossession and sale."
      />
      {node}
      <KpiGrid>
        <Kpi label="Assets tracked" value={items.length} icon="car" />
        <Kpi
          label="Under review"
          value={items.filter((a) => a.status === "Under review").length}
          tone="warn"
        />
        <Kpi
          label="Repossessed"
          value={items.filter((a) => a.status === "Repossessed").length}
        />
        <Kpi
          label="Estimated value"
          value={pkrCompact(items.reduce((s, a) => s + a.estimatedValue, 0))}
          icon="wallet"
        />
      </KpiGrid>
      <Panel
        title="Assets"
        description="Authorize each step explicitly; nothing is repossessed automatically"
      >
        <ListTable
          label="Collateral assets"
          rows={items}
          columns={columns}
          rowKey={(a) => a.id}
          searchText={(a) =>
            `${a.asset} ${a.registration} ${caseById(a.caseId)?.customer}`
          }
          searchPlaceholder="Search asset or customer…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: [
                "Under review",
                "Repossession authorized",
                "Repossessed",
                "Sold",
                "Released",
              ],
              match: (a, v) => a.status === v,
            },
          ]}
          emptyMessage="No delinquent asset-finance accounts."
        />
      </Panel>
    </>
  );
}
