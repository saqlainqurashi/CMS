"use client";
import { Panel } from "@/components/ui/shared";
import { DetailList } from "@/components/workspace/timeline";
import { useRecommendation } from "@/lib/collections/hooks";
import { summarize } from "@/lib/collections/strategy";
import { Chip } from "./common";

/** "What should be done with this case?": the active policies' advice for the case as it is now. Advisory, nothing is executed. */
export function StrategyPanel({ caseId }: { caseId: string }) {
  const advice = useRecommendation(caseId, true);
  const s = summarize(advice.data);
  if (advice.isError || !s) return null; // a failure only hides the panel
  return (
    <Panel
      title="Recommended strategy"
      description="Advice from the active collection policies for this case as it is now"
    >
      <div className="ws-pad">
        {s.state !== "decided" ? (
          <p className="muted">
            {s.state === "review"
              ? `No automatic recommendation: a person decides. ${s.message}`
              : s.message}
          </p>
        ) : (
          <>
            <p>
              <strong>{s.headline}</strong>{" "}
              {s.priority && <Chip value={s.priority} />}
            </p>
            {s.why && <p className="muted">{s.why}</p>}
            <DetailList
              items={[
                { label: "Do now", value: s.action },
                ...(s.followUp
                  ? [{ label: "Follow up", value: s.followUp }]
                  : []),
                ...(s.escalation
                  ? [{ label: "Escalation", value: s.escalation }]
                  : []),
                ...(s.allowed.length
                  ? [{ label: "Allowed", value: s.allowed.join(" · ") }]
                  : []),
                ...(s.restricted.length
                  ? [{ label: "Avoid", value: s.restricted.join(" · ") }]
                  : []),
              ]}
            />
            {s.policy && (
              <small className="muted">
                Advice from {s.policy}. You decide.
              </small>
            )}
          </>
        )}
      </div>
    </Panel>
  );
}
