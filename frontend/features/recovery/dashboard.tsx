import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Donut, HBars } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { pkrCompact, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import {
  agencies,
  initialCollateral,
  initialMatters,
  initialReferrals,
  STAGES,
} from "./data";

export function RecoveryDashboard() {
  const referrals = initialReferrals();
  const matters = initialMatters();
  const collateral = initialCollateral();
  const open = referrals.filter(
    (r) => r.status === "New" || r.status === "Under review",
  );
  const claimed = matters.reduce((s, m) => s + m.claimed, 0);
  const reasons = Object.entries(
    referrals.reduce<Record<string, number>>(
      (a, r) => ((a[r.reason] = (a[r.reason] ?? 0) + 1), a),
      {},
    ),
  );
  const upcoming = [...matters]
    .sort((a, b) => a.nextDate.localeCompare(b.nextDate))
    .slice(0, 4);

  return (
    <>
      <PageHeader
        eyebrow="RECOVERY"
        title="Recovery & legal overview"
        description="Serious delinquency referrals, legal proceedings and collateral recovery in one place."
      />
      <KpiGrid>
        <Kpi
          label="Referrals to review"
          value={open.length}
          icon="flag"
          tone={open.length ? "warn" : "default"}
        />
        <Kpi label="Active legal matters" value={matters.length} icon="gavel" />
        <Kpi
          label="Amount in legal"
          value={pkrCompact(claimed)}
          icon="wallet"
          tone="warn"
        />
        <Kpi
          label="Collateral under review"
          value={collateral.filter((c) => c.status === "Under review").length}
          icon="car"
        />
        <Kpi
          label="Recovered (YTD)"
          value="PKR 45.3M"
          icon="trend"
          tone="good"
          trend={{ text: "12% vs last year", direction: "up", good: true }}
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Next legal dates"
          description="Hearings and deadlines"
          action={<ViewLink href="/recovery/legal">All matters</ViewLink>}
        >
          {upcoming.map((m) => (
            <div className="ws-list-row" key={m.id}>
              <div>
                <strong>{caseById(m.caseId)?.customer}</strong>
                <p>
                  {m.nextStep} · {m.forum}
                </p>
              </div>
              <div className="ws-actions" style={{ alignItems: "center" }}>
                <Status value={STAGES[m.stage]} tone="blue" />
                <span className="ws-muted">{shortDate(m.nextDate)}</span>
              </div>
            </div>
          ))}
        </Panel>
        <Panel
          title="Referral reasons"
          description="Why accounts were referred"
        >
          <div className="ws-pad">
            <Donut
              label="Referrals by reason"
              center={String(referrals.length)}
              caption="referrals"
              segments={reasons.map(([label, value]) => ({ label, value }))}
            />
          </div>
        </Panel>
      </div>
      <Panel
        title="Agency recovery to date"
        description="PKR millions recovered"
        action={<ViewLink href="/recovery/agencies">Agencies</ViewLink>}
      >
        <div className="ws-pad">
          <HBars
            items={agencies.map((a) => ({
              label: a.name,
              value: a.recovered,
              display: `${a.recovered}M`,
            }))}
          />
        </div>
      </Panel>
    </>
  );
}
