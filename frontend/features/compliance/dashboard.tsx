import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { HBars, LineChart, Progress } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import {
  complianceChecks,
  initialActivity,
  initialComplaints,
  initialNotices,
  approvalTrail,
} from "./data";

export function ComplianceDashboard() {
  const activity = initialActivity();
  const flagged = activity.filter((a) => a.flags.length);
  const flags = Object.entries(
    flagged
      .flatMap((a) => a.flags)
      .reduce<Record<string, number>>(
        (m, f) => ((m[f] = (m[f] ?? 0) + 1), m),
        {},
      ),
  );
  const badNotices = initialNotices().filter((n) => n.issue).length;
  const openComplaints = initialComplaints().filter(
    (c) => c.status !== "Resolved",
  ).length;
  const trail = approvalTrail();
  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT OVERSIGHT"
        title="Compliance overview"
        description="Read-only oversight of collection activity, customer treatment and policy governance."
      />
      <KpiGrid>
        <Kpi label="Activities sampled" value={activity.length} icon="eye" />
        <Kpi
          label="Flagged for review"
          value={flagged.length}
          icon="alert"
          tone={flagged.length ? "warn" : "good"}
          hint={`${Math.round((flagged.length / activity.length) * 100)}% of sample`}
        />
        <Kpi
          label="Notice issues"
          value={badNotices}
          icon="scroll"
          tone={badNotices ? "warn" : "good"}
        />
        <Kpi
          label="Open complaints"
          value={openComplaints}
          icon="flag"
          tone={openComplaints ? "bad" : "good"}
        />
        <Kpi
          label="Maker–checker integrity"
          value={`${trail.filter((t) => t.makerChecker).length}/${trail.length}`}
          icon="check"
          tone="good"
          hint="Policies with independent approval"
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Flags by type"
          description="Activity sample"
          action={<ViewLink href="/compliance/activity">Review</ViewLink>}
        >
          <div className="ws-pad">
            <HBars
              items={flags.map(([label, value]) => ({
                label,
                value,
                display: String(value),
                color: "var(--c2)",
              }))}
            />
          </div>
        </Panel>
        <Panel
          title="Compliance trend"
          description="Share of activity without a flag (%)"
        >
          <div className="ws-pad">
            <LineChart
              label="Compliance trend"
              labels={["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]}
              series={[
                { name: "Clean activity", values: [91, 92, 93, 92, 94, 95] },
              ]}
              format={(v) => `${v.toFixed(0)}%`}
              height={200}
            />
          </div>
        </Panel>
      </div>
      <Panel
        title="Control effectiveness"
        description="Measured against target"
        action={
          <ViewLink href="/compliance/policies">Policy compliance</ViewLink>
        }
      >
        <div className="ws-pad ws-stack">
          {complianceChecks.map((c) => (
            <div
              key={c.label}
              style={{
                display: "grid",
                gridTemplateColumns: "minmax(160px,260px) 1fr 110px",
                gap: 12,
                alignItems: "center",
              }}
            >
              <span>{c.label}</span>
              <Progress
                value={c.value}
                label={c.label}
                tone={
                  c.value >= c.target
                    ? "good"
                    : c.value >= c.target - 3
                      ? "warn"
                      : "bad"
                }
              />
              <span className="ws-num ws-right">
                {c.value.toFixed(1)}%{" "}
                <span className="ws-muted">/ {c.target}%</span>
              </span>
            </div>
          ))}
        </div>
      </Panel>
    </>
  );
}
