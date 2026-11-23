import { describe, expect, it } from "vitest";
import {
  SCOPE_DIMENSIONS,
  addScopeValues,
  describeScope,
  draftToScope,
  isUnrestricted,
  isValidScopeToken,
  normalizeScope,
  scopeToDraft,
  summarizeScope,
  validateScopeDraft,
} from "@/lib/policy-strategy/scope";

const dim = (key: string) => SCOPE_DIMENSIONS.find((d) => d.key === key)!;

describe("policy scope model", () => {
  it("accepts exactly the identifiers the service accepts", () => {
    for (const ok of ["CREDIT_CARD", "PB-01", "br.12", "a", "x".repeat(64)])
      expect(isValidScopeToken(ok), ok).toBe(true);
    for (const bad of ["", "has space", "semi;colon", "a/b", "é", "x".repeat(65)])
      expect(isValidScopeToken(bad), bad).toBe(false);
  });

  it("reads stored scopes without losing a dimension, whatever keys the service omitted", () => {
    expect(normalizeScope({})).toEqual({
      product_categories: [],
      region_ids: [],
      branch_ids: [],
      portfolio_ids: [],
    });
    expect(normalizeScope(null)).toEqual(normalizeScope({}));
    // the service canonicalises: empty dimensions are dropped, so a legacy two-key scope must still load
    expect(
      normalizeScope({ product_categories: ["CREDIT_CARD"], region_ids: ["PUNJAB"] }),
    ).toEqual({
      product_categories: ["CREDIT_CARD"],
      region_ids: ["PUNJAB"],
      branch_ids: [],
      portfolio_ids: [],
    });
    expect(normalizeScope({ branch_ids: ["B2", "B1", "B1", 7, null] }).branch_ids).toEqual([
      "B1",
      "B2",
    ]);
  });

  it("serialises all four dimensions, with All as an empty array (the documented example)", () => {
    const draft = scopeToDraft({ product_categories: ["CREDIT_CARD"], region_ids: ["PUNJAB"] });
    expect(draftToScope(draft)).toEqual({
      product_categories: ["CREDIT_CARD"],
      region_ids: ["PUNJAB"],
      branch_ids: [],
      portfolio_ids: [],
    });
  });

  it("round-trips a full scope through edit state with no data loss", () => {
    const full = {
      product_categories: ["CREDIT_CARD", "PERSONAL_LOAN"],
      region_ids: ["PUNJAB", "SINDH"],
      branch_ids: ["BR-001"],
      portfolio_ids: ["PF-CARDS"],
    };
    expect(draftToScope(scopeToDraft(full))).toEqual(full);
    // and the service-canonical form (sorted, de-duplicated) is what we send
    expect(draftToScope(scopeToDraft({ ...full, region_ids: ["SINDH", "PUNJAB", "SINDH"] }))).toEqual(full);
  });

  it("never mixes All with a selection: values kept while All is chosen are not sent", () => {
    const draft = scopeToDraft({ region_ids: ["PUNJAB"] });
    draft.region_ids = { ...draft.region_ids, mode: "all" };
    expect(draftToScope(draft).region_ids).toEqual([]);
    draft.region_ids = { ...draft.region_ids, mode: "specific" };
    expect(draftToScope(draft).region_ids).toEqual(["PUNJAB"]);
  });

  it("detects a completely unrestricted scope", () => {
    expect(isUnrestricted(normalizeScope({}))).toBe(true);
    expect(isUnrestricted(normalizeScope({ branch_ids: ["B1"] }))).toBe(false);
  });

  it("refuses 'specific' with nothing chosen", () => {
    const draft = scopeToDraft({});
    expect(validateScopeDraft(draft)).toBeUndefined();
    draft.branch_ids = { mode: "specific", values: [] };
    expect(validateScopeDraft(draft)).toMatch(/Branches: choose at least one/);
  });

  describe("entering identifiers", () => {
    it("splits pasted lists, de-duplicates and sorts", () => {
      expect(addScopeValues(dim("region_ids"), ["SINDH"], "PUNJAB, SINDH;\nKPK").values).toEqual([
        "KPK",
        "PUNJAB",
        "SINDH",
      ]);
    });
    it("upper-cases product categories only", () => {
      expect(addScopeValues(dim("product_categories"), [], "credit_card").values).toEqual([
        "CREDIT_CARD",
      ]);
      expect(addScopeValues(dim("branch_ids"), [], "Br-1").values).toEqual(["Br-1"]);
    });
    it("rejects the whole entry when any identifier is invalid, naming it", () => {
      const r = addScopeValues(dim("branch_ids"), ["B1"], "B2, bad!, B3");
      expect(r.values).toEqual(["B1"]);
      expect(r.error).toMatch(/bad/);
    });
    it("enforces the service's per-dimension limits", () => {
      const many = Array.from({ length: 50 }, (_, i) => `P${i}`);
      expect(addScopeValues(dim("product_categories"), many, "EXTRA").error).toMatch(/at most 50/);
      const hundred = Array.from({ length: 100 }, (_, i) => `B${i}`);
      expect(addScopeValues(dim("branch_ids"), hundred, "EXTRA").error).toMatch(/at most 100/);
    });
  });

  describe("summary", () => {
    it("reads like the review screen example", () => {
      const lines = summarizeScope({ product_categories: ["CREDIT_CARD"], region_ids: ["PUNJAB"] });
      expect(lines.map((l) => `${l.heading}: ${l.text}`)).toEqual([
        "Applies to: Credit cards",
        "Regions: PUNJAB",
        "Branches: All",
        "Portfolios: All",
      ]);
    });
    it("describes bank-wide scope plainly", () => {
      expect(describeScope({})).toMatch(/Every account/);
      expect(describeScope({ branch_ids: ["B1"] })).toContain("branches: B1");
    });
  });
});

/** The mobile app (src/domain/policyScope.ts) asserts the same payloads in its own tests. */
describe("cross-platform payload contract", () => {
  const cases: [string, Record<string, string[]>][] = [
    ["all four dimensions", {
      product_categories: ["CREDIT_CARD", "PERSONAL_LOAN"],
      region_ids: ["PUNJAB"],
      branch_ids: ["BR-001", "BR-002"],
      portfolio_ids: ["PF-CARDS"],
    }],
    ["bank-wide", { product_categories: [], region_ids: [], branch_ids: [], portfolio_ids: [] }],
    ["only branches", { product_categories: [], region_ids: [], branch_ids: ["BR-9"], portfolio_ids: [] }],
  ];
  it.each(cases)("%s serialises identically from a stored scope", (_n, scope) => {
    const stored = Object.fromEntries(Object.entries(scope).filter(([, v]) => v.length));
    expect(draftToScope(scopeToDraft(stored))).toEqual(scope);
    expect(JSON.stringify(draftToScope(scopeToDraft(stored)))).toBe(
      JSON.stringify(scope),
    );
  });
});
