export type TimelineItem = {
  id: string;
  when: string;
  title: string;
  detail?: string;
  meta?: string;
  tone?: "good" | "warn" | "bad" | "info";
};

export function Timeline({ items }: { items: TimelineItem[] }) {
  return (
    <ol className="ws-timeline">
      {items.map((i) => (
        <li key={i.id} className={`ws-tl-${i.tone ?? "info"}`}>
          <span className="ws-tl-dot" aria-hidden />
          <div>
            <strong>{i.title}</strong>
            {i.detail && <p>{i.detail}</p>}
            <small>
              {i.when}
              {i.meta && ` · ${i.meta}`}
            </small>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function DetailList({
  items,
}: {
  items: { label: string; value: React.ReactNode }[];
}) {
  return (
    <dl className="ws-dl">
      {items.map((i) => (
        <div key={i.label}>
          <dt>{i.label}</dt>
          <dd>{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}
