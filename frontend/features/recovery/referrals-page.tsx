"use client";
import { useState } from "react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/workspace/drawer";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { DetailList } from "@/components/workspace/timeline";
import { useFlash } from "@/components/workspace/use-flash";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  initialReferrals,
  type Referral,
  type ReferralStatus,
  type Route,
} from "./data";

const ROUTES: Route[] = [
  "Legal notice",
  "Recovery agency",
  "Collateral review",
  "Write-off review",
];
const tone = (s: ReferralStatus) =>
  s === "Authorized"
    ? "green"
    : s === "Declined"
      ? "red"
      : s === "Returned"
        ? "gray"
        : s === "New"
          ? "blue"
          : "amber";

export function ReferralsPage() {
  const [items, setItems] = useState<Referral[]>(initialReferrals);
  const [id, setId] = useState<string | null>(null);
  const [route, setRoute] = useState<Route>("Legal notice");
  const { flash, node } = useFlash();
  const sel = items.find((r) => r.id === id) ?? null;
  const c = sel ? caseById(sel.caseId) : undefined;
  const decide = (status: ReferralStatus, msg: string) => {
    setItems((l) => l.map((r) => (r.id === id ? { ...r, status } : r)));
    setId(null);
    flash(`${msg} (demo only — not saved).`);
  };

  const columns: Column<Referral>[] = [
    {
      key: "id",
      header: "REF",
      cell: (r) => <span className="mono">{r.id}</span>,
    },
    {
      key: "customer",
      header: "CUSTOMER",
      cell: (r) => {
        const x = caseById(r.caseId)!;
        return (
          <div className="cell-stack">
            <strong>{x.customer}</strong>
            <small className="mono">{x.accountNumber}</small>
          </div>
        );
      },
    },
    {
      key: "dpd",
      header: "DPD",
      sort: (a, b) => caseById(a.caseId)!.dpd - caseById(b.caseId)!.dpd,
      cell: (r) => <span className="ws-num">{caseById(r.caseId)!.dpd}</span>,
    },
    {
      key: "outstanding",
      header: "OUTSTANDING",
      align: "right",
      sort: (a, b) =>
        caseById(a.caseId)!.outstanding - caseById(b.caseId)!.outstanding,
      cell: (r) => (
        <span className="ws-num">{pkr(caseById(r.caseId)!.outstanding)}</span>
      ),
    },
    { key: "reason", header: "REASON", cell: (r) => r.reason },
    { key: "rec", header: "RECOMMENDED", cell: (r) => r.recommended },
    {
      key: "status",
      header: "STATUS",
      cell: (r) => <Status value={r.status} tone={tone(r.status)} />,
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="RECOVERY"
        title="Referral queue"
        description="Serious delinquency cases referred by collections. Authorize a route, decline, or return to collections."
      />
      {node}
      <KpiGrid>
        <Kpi
          label="New"
          value={items.filter((r) => r.status === "New").length}
          tone="warn"
          icon="flag"
        />
        <Kpi
          label="Under review"
          value={items.filter((r) => r.status === "Under review").length}
        />
        <Kpi
          label="Authorized"
          value={items.filter((r) => r.status === "Authorized").length}
          tone="good"
        />
        <Kpi
          label="Returned / declined"
          value={
            items.filter(
              (r) => r.status === "Returned" || r.status === "Declined",
            ).length
          }
        />
      </KpiGrid>
      <Panel title="Referrals" description="Select a row to review the case">
        <ListTable
          label="Referrals"
          rows={items}
          columns={columns}
          rowKey={(r) => r.id}
          pageSize={8}
          searchText={(r) =>
            `${r.id} ${caseById(r.caseId)?.customer} ${caseById(r.caseId)?.accountNumber} ${r.reason}`
          }
          searchPlaceholder="Search referrals…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: [
                "New",
                "Under review",
                "Authorized",
                "Declined",
                "Returned",
              ],
              match: (r, v) => r.status === v,
            },
            {
              id: "rec",
              label: "Route",
              options: ROUTES,
              match: (r, v) => r.recommended === v,
            },
          ]}
          onRowClick={(r) => {
            setId(r.id);
            setRoute(r.recommended);
          }}
        />
      </Panel>
      <Drawer
        open={!!sel}
        onOpenChange={(o) => !o && setId(null)}
        title={sel ? `${sel.id} · ${c?.customer}` : ""}
        description={c ? `${c.accountNumber} · ${c.product}` : ""}
        footer={
          sel && (sel.status === "New" || sel.status === "Under review") ? (
            <>
              <Button
                variant="outline"
                onClick={() => decide("Returned", "Returned to collections")}
              >
                Return to collections
              </Button>
              <Button
                variant="destructive"
                onClick={() => decide("Declined", "Referral declined")}
              >
                Decline
              </Button>
              <Button
                onClick={() =>
                  decide("Authorized", `Authorized for ${route.toLowerCase()}`)
                }
              >
                Authorize
              </Button>
            </>
          ) : undefined
        }
      >
        {sel && c && (
          <>
            <div className="ws-callout ws-callout-warn">
              <div>
                <strong>{sel.reason}.</strong> Referred by {sel.referredBy} on{" "}
                {shortDate(sel.referredOn)}.
              </div>
            </div>
            <DetailList
              items={[
                { label: "Days past due", value: c.dpd },
                { label: "Overdue", value: pkr(c.overdue) },
                { label: "Outstanding", value: pkr(c.outstanding) },
                { label: "Last payment", value: shortDate(c.lastPayment) },
                { label: "Last contact", value: shortDate(c.lastContact) },
                { label: "Product", value: c.product },
              ]}
            />
            <Field label="Authorized route">
              <select
                value={route}
                onChange={(e) => setRoute(e.target.value as Route)}
              >
                {ROUTES.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </Field>
            <Field label="Officer note">
              <textarea placeholder="Basis for the decision…" />
            </Field>
          </>
        )}
      </Drawer>
    </>
  );
}
