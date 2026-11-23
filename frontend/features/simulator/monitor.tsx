"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { RotateCw } from "lucide-react";
import {
  EmptyState,
  Notice,
  PageHeader,
  Panel,
  QueryState,
} from "@/components/ui/shared";
import { Pager } from "@/components/ui/pager";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import {
  stamp,
  useFlows,
  useIntegrationStatus,
  useRetryFlow,
} from "@/lib/simulator/api";
import { CaseLink, DemoBanner, FlowStages, StatusChip } from "./common";

const PAGE = 15;
const STATUSES = [
  "PUBLISHED",
  "DELINQUENCY_PROCESSED",
  "COLLECTIONS_PROCESSED",
  "FAILED",
  "DEAD_LETTERED",
];

export function MonitorPage() {
  const account = useSearchParams().get("account") ?? undefined;
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const flows = useFlows({
    status: status || undefined,
    account_id: account,
    limit: PAGE,
    offset: (page - 1) * PAGE,
  });
  const summary = useIntegrationStatus();
  const retry = useRetryFlow();
  const by = summary.data?.by_status ?? {};
  return (
    <>
      <PageHeader
        eyebrow="INTEGRATION"
        title="Integration monitor"
        description="Banking transaction committed → outbox → Kafka → Delinquency → Collections → CMS case. Every stage below is reported by the service that performed it."
      />
      <DemoBanner />
      <QueryState query={summary}>
        {summary.data && (
          <KpiGrid>
            <Kpi
              label="Kafka broker"
              value={summary.data.kafka_reachable ? "Reachable" : "Unreachable"}
              icon="transfer"
              tone={summary.data.kafka_reachable ? "good" : "bad"}
            />
            <Kpi
              label="Waiting in outbox"
              value={summary.data.awaiting_publish}
              icon="clipboard"
              tone={summary.data.awaiting_publish ? "warn" : "good"}
              hint="committed, not yet published"
            />
            <Kpi
              label="Published"
              value={by.PUBLISHED ?? 0}
              icon="file"
              hint="Kafka acknowledged, downstream not confirmed"
            />
            <Kpi
              label="Delinquency processed"
              value={by.DELINQUENCY_PROCESSED ?? 0}
              icon="flag"
            />
            <Kpi
              label="Collections processed"
              value={by.COLLECTIONS_PROCESSED ?? 0}
              icon="check"
              tone="good"
            />
            <Kpi
              label="Failed / dead-lettered"
              value={(by.FAILED ?? 0) + (by.DEAD_LETTERED ?? 0)}
              icon="alert"
              tone={(by.FAILED ?? 0) + (by.DEAD_LETTERED ?? 0) ? "bad" : "good"}
            />
          </KpiGrid>
        )}
      </QueryState>
      <Panel
        title="Event journey"
        description={
          account
            ? "Filtered to one account"
            : `Topics: ${summary.data ? Object.values(summary.data.topics).join(" · ") : "…"}`
        }
      >
        <div className="filter-toolbar">
          <div className="filters">
            <select
              aria-label="Status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Status: All</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replaceAll("_", " ").toLowerCase()}
                </option>
              ))}
            </select>
          </div>
        </div>
        <Notice
          error={retry.error}
          message={retry.isSuccess ? "Event re-published" : undefined}
        />
        <QueryState query={flows}>
          {flows.data &&
            (flows.data.items.length ? (
              <>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>EVENT</th>
                        <th>ACCOUNT</th>
                        <th>RECORDED</th>
                        <th>JOURNEY</th>
                        <th>KAFKA</th>
                        <th>CASE</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {flows.data.items.map((f) => (
                        <tr key={f.event_id}>
                          <td>
                            <strong>{f.event_type.replaceAll("_", " ")}</strong>{" "}
                            <small>#{f.account_sequence}</small>
                            <br />
                            <small className="mono" title="Event ID">
                              {f.event_id}
                            </small>
                            <br />
                            <small
                              className="mono ws-muted"
                              title="Correlation ID"
                            >
                              corr {f.correlation_id.slice(-12)}
                            </small>
                          </td>
                          <td className="mono">{f.account_number}</td>
                          <td>{stamp(f.recorded_at)}</td>
                          <td>
                            <StatusChip value={f.status} />
                            <FlowStages flow={f} />
                            {f.delinquency_result && (
                              <small className="ws-muted">
                                Delinquency:{" "}
                                {f.delinquency_result.toLowerCase()} ·{" "}
                                {f.delinquency_event_ids.length} derived
                                event(s)
                              </small>
                            )}
                            {f.collections_outcome && (
                              <small className="ws-muted">
                                <br />
                                Collections:{" "}
                                {f.collections_outcome.toLowerCase()}
                              </small>
                            )}
                            {f.last_error && (
                              <small
                                role="alert"
                                style={{ color: "#c62828", display: "block" }}
                              >
                                {f.last_error} (attempts {f.attempts})
                              </small>
                            )}
                          </td>
                          <td className="mono">
                            {f.kafka_partition === null
                              ? "—"
                              : `p${f.kafka_partition} @ ${f.kafka_offset}`}
                          </td>
                          <td>
                            <CaseLink id={f.case_id} />
                          </td>
                          <td>
                            {(f.status === "FAILED" ||
                              f.status === "DEAD_LETTERED") && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={retry.isPending}
                                onClick={() => retry.mutate(f.event_id)}
                              >
                                <RotateCw size={13} /> Retry
                              </Button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager
                  total={flows.data.total}
                  page={page}
                  pageSize={PAGE}
                  onPage={setPage}
                  noun="events"
                />
              </>
            ) : (
              <EmptyState message="No events have been published yet. Create a loan or advance the date to generate bank facts." />
            ))}
        </QueryState>
      </Panel>
    </>
  );
}
