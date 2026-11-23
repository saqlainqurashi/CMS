import { Check } from "lucide-react";

/** Horizontal stage tracker. `current` is the index of the active step; earlier steps render as complete. */
export function Stepper({
  steps,
  current,
  label,
}: {
  steps: string[];
  current: number;
  label: string;
}) {
  return (
    <ol className="ws-stepper" aria-label={label}>
      {steps.map((s, i) => (
        <li
          key={s}
          className={
            i < current ? "is-done" : i === current ? "is-current" : undefined
          }
          aria-current={i === current ? "step" : undefined}
        >
          <span className="ws-step-dot">
            {i < current ? <Check size={12} aria-hidden /> : i + 1}
          </span>
          <span>{s}</span>
        </li>
      ))}
    </ol>
  );
}
