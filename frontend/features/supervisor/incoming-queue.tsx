"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import {
  EmptyState,
  Notice,
  PageHeader,
  Panel,
  QueryState,
} from "@/components/ui/shared";
import { Pager } from "@/components/ui/pager";
import { Button } from "@/components/ui/button";
import { collections } from "@/lib/collections/client";
import type {
  CaseDetail,
  CaseSummary,
  CaseView,
} from "@/lib/collections/types";
import { AssignDialog } from "@/features/collections/forms";
import { Chip, dateTime, label, money } from "@/features/collections/common";
import { productLine } from "@/lib/products";

const PAGE = 10;
const VIEWS: { id: CaseView; label: string; hint: string }[] = [
  {
    id: "unassigned",
    label: "New & unassigned",
    hint: "Eligible cases opened by the bank’s events that no one owns yet.",
  },
  {
    id: "team",
    label: "Team cases",
    hint: "Every case routed to your team, assigned or not.",
  },
];

/**
 * LIVE supervisor queue: the real Collections API (scoped by IAM), refreshed every few seconds so a case that arrives through the
 * bank → Kafka → Delinquency → Collections pipeline appears without a reload. No static or simulated rows are ever shown here.
 */
export function IncomingQueue() {
  const [view, setView] = useState<CaseView>("unassigned");
  const [page, setPage] = useState(1);
  const [assigning, setAssigning] = useState<CaseSummary | null>(null);
  const [message, setMessage] = useState("");
  const query = useQuery({
    queryKey: ["collections", "cases", "supervisor-live", view, page],
    queryFn: ({ signal }) =>
      collections.cases(
        {
          view,
          sort: "opened_at",
          direction: "desc",
          limit: PAGE,
          offset: (page - 1) * PAGE,
        },
        signal,
      ),
    refetchInterval: 5000,
    placeholderData: (previous) => previous,
  });
  const current = VIEWS.find((v) => v.id === view)!;
  return (
    <>
      <PageHeader
        eyebrow="COLLECTION SUPERVISOR · LIVE"
        title="Incoming cases"
        description="New delinquent accounts arrive here automatically from the bank’s events. Assign each to an agent, who then works it in Collections."
        actions={
          <Button
            variant="outline"
            onClick={() => query.refetch()}
            disabled={query.isFetching}
          >
            <RefreshCw size={15} />{" "}
            {query.isFetching ? "Refreshing…" : "Refresh"}
          </Button>
        }
      />
      <div className="tabs-list" role="tablist" aria-label="Queues">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            role="tab"
            aria-selected={view === v.id}
            data-state={view === v.id ? "active" : "inactive"}
            onClick={() => {
              setView(v.id);
              setPage(1);
            }}
          >
            {v.label}
          </button>
        ))}
      </div>
      <Panel
        title={current.label}
        description={
          query.data
            ? `${query.data.total} case(s) · updates every 5 s · ${current.hint}`
            : current.hint
        }
      >
        <Notice message={message} />
        <QueryState query={query}>
          {query.data &&
            (query.data.items.length ? (
              <>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>CASE</th>
                        <th>CUSTOMER</th>
                        <th>DPD</th>
                        <th>OVERDUE</th>
                        <th>PRIORITY</th>
                        <th>ASSIGNMENT</th>
                        <th>OPENED</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {query.data.items.map((c) => (
                        <tr key={c.case_id}>
                          <td>
                            <Link
                              className="ws-link-button"
                              href={`/collections/cases/${c.case_id}`}
                            >
                              {c.case_number}
                            </Link>
                            <br />
                            <small className="mono">
                              {c.account.account_number}
                            </small>
                          </td>
                          <td>
                            <strong>{c.customer.display_name}</strong>
                            <br />
                            <small>
                              {productLine(
                                c.account,
                                label(c.account.product_category),
                              )}
                            </small>
                          </td>
                          <td className="ws-num">{c.financial.dpd}</td>
                          <td className="ws-num">
                            {money(
                              c.financial.overdue_amount,
                              c.account.currency,
                            )}
                          </td>
                          <td>
                            <Chip value={c.priority} />
                          </td>
                          <td>
                            {c.ownership.assigned_user_id ? (
                              <span>
                                Assigned{" "}
                                <small className="ws-muted">
                                  · {c.ownership.assigned_team_id}
                                </small>
                              </span>
                            ) : (
                              <span className="ws-muted">
                                Unassigned ·{" "}
                                {c.ownership.assigned_team_id ?? "no team"}
                              </span>
                            )}
                          </td>
                          <td>
                            {dateTime(c.opened_at)}
                            <br />
                            <small className="ws-muted">
                              {label(c.opening_source)}
                            </small>
                          </td>
                          <td
                            style={{ whiteSpace: "nowrap", textAlign: "right" }}
                          >
                            <Button size="sm" onClick={() => setAssigning(c)}>
                              {c.ownership.assigned_user_id
                                ? "Reassign"
                                : "Assign"}
                            </Button>{" "}
                            <Link href={`/collections/cases/${c.case_id}`}>
                              <Button size="sm" variant="outline">
                                Details
                              </Button>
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
                  noun="cases"
                />
              </>
            ) : (
              <EmptyState
                message={
                  view === "unassigned"
                    ? "Nothing waiting. When the bank reports a missed installment, the case appears here by itself."
                    : "No cases are routed to your team yet."
                }
              />
            ))}
        </QueryState>
      </Panel>
      {assigning && (
        <AssignDialog
          c={assigning as CaseDetail}
          open
          onOpenChange={(o) => !o && setAssigning(null)}
          onDone={(m) => {
            setMessage(m);
            setAssigning(null);
          }}
        />
      )}
    </>
  );
}
