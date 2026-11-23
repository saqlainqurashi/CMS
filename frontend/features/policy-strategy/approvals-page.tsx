"use client";
import Link from "next/link";
import { PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { usePolicies } from "@/lib/policy-strategy/hooks";
import { StatusBadge, dayTime, isMaker, label, usePerms } from "./common";

/** The review queue: submitted versions. Decisions are taken on the policy page, where the rules can be read first. */
export function ApprovalsPage() {
  const q = usePolicies({ status: "SUBMITTED", limit: 100 });
  const approved = usePolicies({ status: "APPROVED", limit: 100 });
  const { has, userId } = usePerms();
  return (
    <>
      <PageHeader
        eyebrow="POLICY & STRATEGY"
        title="Approvals"
        description="Submitted policies waiting for an independent reviewer, and approved versions waiting to be activated. You cannot review a version you created, edited or submitted."
      />
      <Panel
        title="Awaiting review"
        description="Open a policy to read its rules and validation, then approve or reject with a comment"
      >
        <QueryState query={q}>
          {(q.data?.items ?? []).filter(
            (p) => p.latest_version.status === "SUBMITTED",
          ).length === 0 ? (
            <div className="ws-pad ws-muted">
              No policies are waiting for review.
            </div>
          ) : (
            q.data?.items
              .filter((p) => p.latest_version.status === "SUBMITTED")
              .map((p) => {
                const own = isMaker(p.latest_version, userId);
                return (
                  <div className="ws-list-row" key={p.id}>
                    <div>
                      <Link
                        className="ws-link-button"
                        href={`/policy-strategy/policies/${p.id}`}
                      >
                        {p.name}
                      </Link>
                      <p>
                        {p.policy_code} · {label(p.category)} · v
                        {p.latest_version.version_no} · submitted{" "}
                        {dayTime(p.latest_version.updated_at)}
                      </p>
                    </div>
                    <span className="ws-actions">
                      {own && (
                        <small className="ws-muted">You are the maker</small>
                      )}
                      {!own && has("policy.approve") && (
                        <small>Ready for your review</small>
                      )}
                      <StatusBadge status="SUBMITTED" />
                    </span>
                  </div>
                );
              })
          )}
        </QueryState>
      </Panel>
      <Panel
        title="Approved, not yet active"
        description="Activation is a separate, audited step"
      >
        <QueryState query={approved}>
          {(approved.data?.items ?? []).filter(
            (p) => p.latest_version.status === "APPROVED",
          ).length === 0 ? (
            <div className="ws-pad ws-muted">
              Nothing is waiting for activation.
            </div>
          ) : (
            approved.data?.items
              .filter((p) => p.latest_version.status === "APPROVED")
              .map((p) => (
                <div className="ws-list-row" key={p.id}>
                  <div>
                    <Link
                      className="ws-link-button"
                      href={`/policy-strategy/policies/${p.id}`}
                    >
                      {p.name}
                    </Link>
                    <p>
                      {p.policy_code} · v{p.latest_version.version_no} ·
                      approved {dayTime(p.latest_version.approved_at)}
                    </p>
                  </div>
                  <StatusBadge status="APPROVED" />
                </div>
              ))
          )}
        </QueryState>
      </Panel>
    </>
  );
}
