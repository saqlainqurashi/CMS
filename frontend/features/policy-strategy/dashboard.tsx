"use client";
import Link from "next/link";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import {
  PageHeader,
  Panel,
  QueryState,
  ViewLink,
} from "@/components/ui/shared";
import { useSummary } from "@/lib/policy-strategy/hooks";
import { dayTime, label, usePerms } from "./common";

export function Dashboard() {
  const q = useSummary();
  const { has } = usePerms();
  const s = q.data;
  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Policy dashboard"
        description="Collection policies move through draft, independent approval and activation. Every decision records the policy version that produced it."
        actions={
          (has("policy.create") || has("policy.update_draft")) && (
            <div className="ws-actions">
              {has("policy.create") && (
                <Link
                  className="btn btn-primary"
                  href="/policy-strategy/policies?new=1"
                >
                  New policy
                </Link>
              )}
              <Link
                className="btn btn-outline"
                href="/policy-strategy/strategies"
              >
                Manage strategies
              </Link>
            </div>
          )
        }
      />
      <QueryState query={q}>
        {s && (
          <>
            <KpiGrid>
              <Kpi
                label="Total policies"
                value={s.total_policies}
                icon="file"
              />
              <Kpi
                label="Draft"
                value={s.draft}
                icon="sliders"
                hint="Being authored"
              />
              <Kpi
                label="Pending approvals"
                value={s.pending_approval}
                icon="fileCheck"
                tone={s.pending_approval ? "warn" : "default"}
                hint="Awaiting an independent reviewer"
              />
              <Kpi
                label="Active"
                value={s.active}
                icon="check"
                tone="good"
                hint="Currently governing decisions"
              />
            </KpiGrid>
            <div className="ws-grid-21">
              <Panel
                title="Recently activated"
                description="Latest activations and rollbacks"
                action={
                  <ViewLink href="/policy-strategy/policies">
                    All policies
                  </ViewLink>
                }
              >
                {s.recently_activated.length === 0 ? (
                  <div className="ws-pad ws-muted">
                    Nothing has been activated yet.
                  </div>
                ) : (
                  s.recently_activated.map((a) => (
                    <div
                      className="ws-list-row"
                      key={`${a.policy_id}-${a.activated_at}`}
                    >
                      <div>
                        <Link
                          className="ws-link-button"
                          href={`/policy-strategy/policies/${a.policy_id}`}
                        >
                          {a.name}
                        </Link>
                        <p>
                          {a.policy_code} · v{a.version_no} · {label(a.kind)} ·{" "}
                          {dayTime(a.activated_at)}
                        </p>
                      </div>
                    </div>
                  ))
                )}
              </Panel>
              <Panel
                title="By status"
                description="Versions across all policies"
              >
                {Object.entries(s.by_status).map(([status, n]) => (
                  <div className="ws-list-row" key={status}>
                    <span>{label(status)}</span>
                    <strong className="ws-num">{n}</strong>
                  </div>
                ))}
                {has("policy.approve") && s.pending_approval > 0 && (
                  <div className="ws-pad">
                    <Link
                      className="ws-link-button"
                      href="/policy-strategy/approvals"
                    >
                      Review {s.pending_approval} pending{" "}
                      {s.pending_approval === 1 ? "policy" : "policies"}
                    </Link>
                  </div>
                )}
              </Panel>
            </div>
          </>
        )}
      </QueryState>
    </>
  );
}
