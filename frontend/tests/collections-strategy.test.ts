import { describe, expect, it } from "vitest";
import { followUpText, humanize, summarize } from "@/lib/collections/strategy";
import type {
  PolicyDecisionView,
  PolicyRecommendation,
} from "@/lib/collections/types";

const base: PolicyDecisionView = {
  status: "DECIDED",
  policy_code: "DEMO_STRATEGY",
  policy_version: 3,
  strategy_name: "Early delinquency reminder",
  recommended_action: "SEND_REMINDER",
  recommended_priority: "LOW",
  follow_up_window: { min_days: 3, max_days: 5 },
  escalation: null,
  allowed_actions: ["SEND_REMINDER", "AGENT_CALL"],
  restricted_actions: [],
  explanation: "Early stage.",
  missing_fields: [],
};
const rec = (d: Record<string, Partial<PolicyDecisionView>>) =>
  ({
    available: true,
    mode: "advisory",
    decisions: Object.fromEntries(
      Object.entries(d).map(([k, v]) => [k, { ...base, ...v }]),
    ),
  }) as PolicyRecommendation;

describe("case strategy summary", () => {
  it("humanizes codes and follow-up windows", () => {
    expect(humanize("SEND_REMINDER")).toBe("Send reminder");
    expect(followUpText({ min_days: 3, max_days: 5 })).toBe(
      "within 3 to 5 days",
    );
    expect(followUpText({ min_days: 1, max_days: 1 })).toBe("within 1 day");
    expect(followUpText(null)).toBeNull();
  });

  it("states an off or unavailable service instead of guessing", () => {
    expect(summarize(undefined)).toBeUndefined();
    expect(
      summarize({
        available: false,
        mode: "off",
        reason: "POLICY_SERVICE_MODE is off",
      }),
    ).toEqual({
      state: "unavailable",
      message: "Strategy recommendations are switched off.",
    });
    expect(
      summarize({ available: false, mode: "advisory", reason: "unavailable" })
        ?.state,
    ).toBe("unavailable");
  });

  it("turns a decided strategy into steps", () => {
    const s = summarize(
      rec({
        STRATEGY_SELECTION: {},
        ESCALATION: { escalation: { required: false } },
      }),
    );
    expect(s).toMatchObject({
      state: "decided",
      headline: "Early delinquency reminder",
      action: "Send reminder",
      followUp: "within 3 to 5 days",
      escalation: null,
      allowed: ["Send reminder", "Agent call"],
      policy: "DEMO_STRATEGY v3",
    });
  });

  it("takes escalation from the escalation policy", () => {
    const s = summarize(
      rec({
        STRATEGY_SELECTION: {},
        ESCALATION: {
          escalation: { required: true, destination: "RECOVERY_LEGAL" },
        },
      }),
    );
    expect(s).toMatchObject({ escalation: "Escalate to recovery legal" });
  });

  it("anything but DECIDED means a person decides", () => {
    expect(
      summarize(
        rec({
          STRATEGY_SELECTION: {
            status: "INSUFFICIENT_FACTS",
            explanation: "needs: x",
          },
        }),
      ),
    ).toEqual({ state: "review", message: "needs: x" });
  });
});
