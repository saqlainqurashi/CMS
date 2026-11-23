import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { icons, type IconName } from "@/components/layout/icons";

export type Tone = "default" | "good" | "warn" | "bad";

export function KpiGrid({ children }: { children: React.ReactNode }) {
  return <div className="ws-kpis">{children}</div>;
}

/** Compact metric tile. `trend.good` decides colour so that "down" can be good (e.g. falling delinquency). */
export function Kpi({
  label,
  value,
  hint,
  icon,
  trend,
  tone = "default",
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  icon?: IconName;
  trend?: { text: string; direction: "up" | "down" | "flat"; good: boolean };
  tone?: Tone;
}) {
  const Icon = icon ? icons[icon] : null;
  const Arrow =
    trend?.direction === "up"
      ? ArrowUpRight
      : trend?.direction === "down"
        ? ArrowDownRight
        : Minus;
  return (
    <div className={`stat-card ws-kpi ws-kpi-${tone}`}>
      <div className="stat-label">
        {label}
        {Icon && <Icon size={16} />}
      </div>
      <div className="stat-value ws-kpi-value">{value}</div>
      {trend ? (
        <p
          className={`ws-trend ${trend.good ? "ws-trend-good" : "ws-trend-bad"}`}
        >
          <Arrow size={13} aria-hidden /> {trend.text}
          {hint && <span> · {hint}</span>}
        </p>
      ) : (
        hint && <p>{hint}</p>
      )}
    </div>
  );
}
