import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { agentConfig } from "@/features/agent/config";
import { complianceConfig } from "@/features/compliance/config";
import { executiveConfig } from "@/features/executive/config";
import { hardshipConfig } from "@/features/hardship/config";
import { instalment } from "@/features/hardship/data";
import { managerConfig } from "@/features/manager/config";
import { policyAdminConfig } from "@/features/policy-admin/config";
import {
  APPROVER,
  isOwnPolicy,
  pendingPolicies,
} from "@/features/policy-approver/data";
import { policyApproverConfig } from "@/features/policy-approver/config";
import { recoveryConfig } from "@/features/recovery/config";
import { supervisorConfig } from "@/features/supervisor/config";
import { workspaces } from "@/features/workspaces/registry";
import { agents, bucketOf, cases, teamById } from "@/lib/demo/portfolio";
import { policies } from "@/lib/demo/policies";

const configs = [
  agentConfig,
  supervisorConfig,
  managerConfig,
  policyAdminConfig,
  policyApproverConfig,
  recoveryConfig,
  hardshipConfig,
  complianceConfig,
  executiveConfig,
];
const root = join(__dirname, "..");

describe("workspace configuration", () => {
  it.each(configs)("every navigation item of $name has a route", (config) => {
    for (const item of config.nav.flatMap((g) => g.items)) {
      const page = join(root, "app", config.base, item.path, "page.tsx");
      expect(existsSync(page), `${config.base}/${item.path}`).toBe(true);
    }
    expect(existsSync(join(root, "app", config.base, "layout.tsx"))).toBe(true);
  });

  it("the launcher lists every workspace base route exactly once", () => {
    const hrefs = workspaces.map((w) => w.href);
    for (const c of configs) expect(hrefs).toContain(c.base);
    expect(new Set(hrefs).size).toBe(hrefs.length);
    expect(workspaces).toHaveLength(14);
  });
});

describe("shared demo data", () => {
  it("is deterministic and internally consistent", () => {
    expect(cases).toHaveLength(108);
    expect(new Set(cases.map((c) => c.id)).size).toBe(108);
    for (const c of cases) {
      expect(c.bucket).toBe(bucketOf(c.dpd));
      expect(agents.find((a) => a.id === c.agentId)?.teamId).toBe(c.teamId);
      expect(teamById(c.teamId)).toBeDefined();
      expect(c.overdue).toBeLessThanOrEqual(c.outstanding);
    }
  });

  it("matches the configured delinquency mix", () => {
    const n = (b: string) => cases.filter((c) => c.bucket === b).length;
    expect([n("1-30"), n("31-60"), n("61-90"), n("90+")]).toEqual([
      54, 27, 16, 11,
    ]);
  });

  it("uses only fictional identifiers", () => {
    for (const c of cases) {
      expect(c.customerRef).toMatch(/^SYN-ID-/);
      expect(c.email.endsWith("@example.invalid")).toBe(true);
    }
  });
});

describe("policy governance demo", () => {
  it("never lets an approver review a policy they authored", () => {
    const own = pendingPolicies().filter(isOwnPolicy);
    expect(own.length).toBeGreaterThan(0);
    expect(own.every((p) => p.author === APPROVER)).toBe(true);
  });

  it("has approved active policies approved by someone other than the author", () => {
    for (const p of policies.filter((x) => x.status === "Active")) {
      expect(p.reviews[0]?.decision).toBe("Approved");
      expect(p.reviews[0]?.by).not.toBe(p.author);
    }
  });
});

describe("restructuring calculator", () => {
  it("is straight-line at a zero rate", () => {
    expect(instalment(120_000, 0, 12)).toBe(10_000);
  });
  it("matches the reducing-balance annuity formula", () => {
    // 100,000 at 12% p.a. over 12 months → 8,884.88 per month
    expect(instalment(100_000, 12, 12)).toBe(8_885);
  });
  it("handles a degenerate tenor", () => {
    expect(instalment(100_000, 12, 0)).toBe(0);
  });
});
