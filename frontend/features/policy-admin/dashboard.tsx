import Link from "next/link";
import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { shortDate } from "@/lib/demo/format";
import { policies } from "@/lib/demo/policies";

export function PolicyAdminDashboard() {
  const by = (s: string) => policies.filter((p) => p.status === s);
  const rejected = by("Rejected");
  const recent = [...policies]
    .filter((p) => p.status !== "Retired")
    .sort((a, b) => b.updatedOn.localeCompare(a.updatedOn))
    .slice(0, 5);
  return (
    <>
      <PageHeader
        eyebrow="POLICY AUTHORING"
        title="Policy overview"
        description="Draft collection policies, track their approval and keep active rules current."
      />
      <KpiGrid>
        <Kpi
          label="Active policies"
          value={by("Active").length}
          icon="check"
          tone="good"
        />
        <Kpi label="Drafts" value={by("Draft").length} icon="file" />
        <Kpi
          label="Awaiting approval"
          value={by("Pending approval").length}
          icon="fileCheck"
          tone="warn"
          hint="With the Policy Approver"
        />
        <Kpi
          label="Returned"
          value={rejected.length}
          icon="alert"
          tone={rejected.length ? "bad" : "default"}
          hint="Rejected — needs changes"
        />
      </KpiGrid>
      <div className="ws-grid-21">
        <Panel
          title="Recently updated"
          description="Your latest policy work"
          action={
            <ViewLink href="/policy-admin/policies">All policies</ViewLink>
          }
        >
          {recent.map((p) => (
            <div className="ws-list-row" key={p.id}>
              <div>
                <Link
                  className="ws-link-button"
                  href={`/policy-admin/policies/${p.id}`}
                >
                  {p.name}
                </Link>
                <p>
                  {p.id} · {p.version} · {p.scope} · updated{" "}
                  {shortDate(p.updatedOn)}
                </p>
              </div>
              <Status value={p.status} />
            </div>
          ))}
        </Panel>
        <Panel
          title="Needs your attention"
          description="Returned by the approver"
        >
          {rejected.length === 0 ? (
            <div className="ws-pad ws-muted">Nothing has been returned.</div>
          ) : (
            rejected.map((p) => (
              <div className="ws-pad ws-stack" key={p.id}>
                <div>
                  <Link
                    className="ws-link-button"
                    href={`/policy-admin/policies/${p.id}`}
                  >
                    {p.name}
                  </Link>
                </div>
                <div className="ws-callout ws-callout-bad">
                  <div>
                    <strong>{p.reviews[0]?.by}: </strong>
                    {p.reviews[0]?.comment}
                  </div>
                </div>
              </div>
            ))
          )}
          <div className="ws-pad ws-callout" style={{ margin: 16 }}>
            <div>
              You author policies; a different person must approve them before
              they take effect.
            </div>
          </div>
        </Panel>
      </div>
    </>
  );
}
