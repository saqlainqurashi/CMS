/**
 * Dependency-free charts (inline SVG / CSS). All are Server Components: they ship zero client JavaScript.
 * Colours come from the --c1…--c5 tokens in workspace.css so they follow the theme.
 */
export const CHART_COLORS = [
  "var(--c1)",
  "var(--c2)",
  "var(--c3)",
  "var(--c4)",
  "var(--c5)",
];

/** Rounds the maximum up to a "nice" value and picks a tick count that divides it into round steps. */
const NICE: [number, number][] = [
  [1, 5],
  [2, 4],
  [2.5, 5],
  [3, 3],
  [4, 4],
  [5, 5],
  [6, 3],
  [8, 4],
  [10, 5],
];

function niceScale(max: number) {
  if (max <= 0) return { max: 1, ticks: [0, 0.25, 0.5, 0.75, 1] };
  const pow = 10 ** Math.floor(Math.log10(max));
  const n = max / pow;
  const [mult, count] = NICE.find(([m]) => n <= m) ?? NICE[NICE.length - 1];
  return {
    max: mult * pow,
    ticks: Array.from({ length: count + 1 }, (_, i) => i / count),
  };
}

export function Legend({
  items,
}: {
  items: { label: string; color: string; value?: string }[];
}) {
  return (
    <ul className="ws-legend">
      {items.map((i) => (
        <li key={i.label}>
          <span className="ws-swatch" style={{ background: i.color }} />
          {i.label}
          {i.value && <b>{i.value}</b>}
        </li>
      ))}
    </ul>
  );
}

/** Horizontal labelled bars — best for ranked comparisons with long labels. */
export function HBars({
  items,
  max,
  color = CHART_COLORS[0],
}: {
  items: { label: string; value: number; display: string; color?: string }[];
  max?: number;
  color?: string;
}) {
  const top = max ?? Math.max(...items.map((i) => i.value), 1);
  return (
    <ul className="ws-hbars">
      {items.map((i) => (
        <li key={i.label}>
          <span className="ws-hbar-label">{i.label}</span>
          <span className="ws-hbar-track" aria-hidden>
            <span
              style={{
                width: `${Math.max(2, (i.value / top) * 100)}%`,
                background: i.color ?? color,
              }}
            />
          </span>
          <span className="ws-hbar-value">{i.display}</span>
        </li>
      ))}
    </ul>
  );
}

const W = 560;
const PAD = { l: 46, r: 12, t: 12, b: 26 };

export function ColumnChart({
  data,
  height = 220,
  format = (v: number) => String(v),
  color = CHART_COLORS[0],
  label,
}: {
  data: { label: string; value: number; color?: string }[];
  height?: number;
  format?: (v: number) => string;
  color?: string;
  label: string;
}) {
  const { max, ticks } = niceScale(Math.max(...data.map((d) => d.value)));
  const iw = W - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const slot = iw / data.length;
  const bar = Math.min(44, slot * 0.58);
  return (
    <svg
      className="ws-chart"
      viewBox={`0 0 ${W} ${height}`}
      role="img"
      aria-label={label}
    >
      {ticks.map((t) => {
        const y = PAD.t + ih - t * ih;
        return (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y} y2={y} className="ws-grid" />
            <text x={PAD.l - 8} y={y + 4} textAnchor="end" className="ws-axis">
              {format(max * t)}
            </text>
          </g>
        );
      })}
      {data.map((d, i) => {
        const h = (d.value / max) * ih;
        const x = PAD.l + slot * i + (slot - bar) / 2;
        return (
          <g key={d.label}>
            <rect
              x={x}
              y={PAD.t + ih - h}
              width={bar}
              height={h}
              rx={3}
              fill={d.color ?? color}
            >
              <title>{`${d.label}: ${format(d.value)}`}</title>
            </rect>
            <text
              x={x + bar / 2}
              y={height - 8}
              textAnchor="middle"
              className="ws-axis"
            >
              {d.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function LineChart({
  labels,
  series,
  height = 220,
  format = (v: number) => String(v),
  label,
}: {
  labels: string[];
  series: { name: string; values: number[]; color?: string }[];
  height?: number;
  format?: (v: number) => string;
  label: string;
}) {
  const all = series.flatMap((s) => s.values);
  const { max, ticks } = niceScale(Math.max(...all));
  const min = 0;
  const iw = W - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const x = (i: number) =>
    PAD.l + (labels.length === 1 ? iw / 2 : (iw / (labels.length - 1)) * i);
  const y = (v: number) => PAD.t + ih - ((v - min) / (max - min)) * ih;
  return (
    <>
      <svg
        className="ws-chart"
        viewBox={`0 0 ${W} ${height}`}
        role="img"
        aria-label={label}
      >
        {ticks.map((t) => {
          const yy = PAD.t + ih - t * ih;
          return (
            <g key={t}>
              <line
                x1={PAD.l}
                x2={W - PAD.r}
                y1={yy}
                y2={yy}
                className="ws-grid"
              />
              <text
                x={PAD.l - 8}
                y={yy + 4}
                textAnchor="end"
                className="ws-axis"
              >
                {format(max * t)}
              </text>
            </g>
          );
        })}
        {labels.map((l, i) => (
          <text
            key={l}
            x={x(i)}
            y={height - 8}
            textAnchor="middle"
            className="ws-axis"
          >
            {l}
          </text>
        ))}
        {series.map((s, si) => {
          const color = s.color ?? CHART_COLORS[si % CHART_COLORS.length];
          const d = s.values
            .map(
              (v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`,
            )
            .join(" ");
          return (
            <g key={s.name}>
              <path
                d={d}
                fill="none"
                stroke={color}
                strokeWidth={2.2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              {s.values.map((v, i) => (
                <circle
                  key={i}
                  cx={x(i)}
                  cy={y(v)}
                  r={3}
                  fill="#fff"
                  stroke={color}
                  strokeWidth={2}
                >
                  <title>{`${s.name} · ${labels[i]}: ${format(v)}`}</title>
                </circle>
              ))}
            </g>
          );
        })}
      </svg>
      <Legend
        items={series.map((s, i) => ({
          label: s.name,
          color: s.color ?? CHART_COLORS[i % CHART_COLORS.length],
        }))}
      />
    </>
  );
}

export function Donut({
  segments,
  center,
  caption,
  label,
}: {
  segments: { label: string; value: number; color?: string }[];
  center: string;
  caption?: string;
  label: string;
}) {
  const total = segments.reduce((s, x) => s + x.value, 0) || 1;
  const r = 52;
  const c = 2 * Math.PI * r;
  const starts = segments.map((_, i) =>
    segments.slice(0, i).reduce((s, x) => s + x.value, 0),
  );
  return (
    <div className="ws-donut">
      <svg viewBox="0 0 140 140" role="img" aria-label={label}>
        <circle
          cx="70"
          cy="70"
          r={r}
          fill="none"
          stroke="var(--border)"
          strokeWidth="16"
        />
        {segments.map((s, i) => {
          const len = (s.value / total) * c;
          return (
            <circle
              key={s.label}
              cx="70"
              cy="70"
              r={r}
              fill="none"
              stroke={s.color ?? CHART_COLORS[i % CHART_COLORS.length]}
              strokeWidth="16"
              strokeDasharray={`${len} ${c - len}`}
              strokeDashoffset={-(starts[i] / total) * c}
              transform="rotate(-90 70 70)"
            >
              <title>{`${s.label}: ${s.value}`}</title>
            </circle>
          );
        })}
        <text x="70" y="68" textAnchor="middle" className="ws-donut-value">
          {center}
        </text>
        {caption && (
          <text x="70" y="86" textAnchor="middle" className="ws-axis">
            {caption}
          </text>
        )}
      </svg>
      <Legend
        items={segments.map((s, i) => ({
          label: s.label,
          color: s.color ?? CHART_COLORS[i % CHART_COLORS.length],
          value: String(s.value),
        }))}
      />
    </div>
  );
}

export function Progress({
  value,
  max = 100,
  tone = "good",
  label,
}: {
  value: number;
  max?: number;
  tone?: "good" | "warn" | "bad" | "info";
  label: string;
}) {
  const p = Math.min(100, Math.max(0, (value / max) * 100));
  return (
    <div
      className="ws-progress"
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
    >
      <span className={`ws-progress-${tone}`} style={{ width: `${p}%` }} />
    </div>
  );
}
