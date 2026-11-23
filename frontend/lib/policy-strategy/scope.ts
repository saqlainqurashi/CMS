/**
 * Policy scope: WHICH ACCOUNTS a policy applies to (as opposed to its category, which says what it decides, and its
 * rules, which say when it recommends an action).
 *
 * The Policy & Strategy service stores four dimensions. An empty (or absent) dimension means "all". The service
 * canonicalises what it stores (it drops empty dimensions and sorts/de-duplicates values), so everything read from it must
 * tolerate missing keys, and everything sent to it always carries all four keys. The same model lives in the mobile app
 * (src/domain/policyScope.ts); both produce byte-identical payloads, which the tests of each repository assert.
 */

export const SCOPE_KEYS = [
  "product_categories",
  "region_ids",
  "branch_ids",
  "portfolio_ids",
] as const;
export type ScopeKey = (typeof SCOPE_KEYS)[number];

/** The wire shape (services/policy-strategy-service/app/schemas/policies.py::Scope). */
export type PolicyScope = Record<ScopeKey, string[]>;

export type ScopeDimension = {
  key: ScopeKey;
  /** Plural noun, used in headings. */
  label: string;
  /** Lower-case plural, used in sentences. */
  noun: string;
  /** Service limit on the number of values. */
  max: number;
  placeholder: string;
};

export const SCOPE_DIMENSIONS: readonly ScopeDimension[] = [
  {
    key: "product_categories",
    label: "Product categories",
    noun: "product categories",
    max: 50,
    placeholder: "e.g. CREDIT_CARD",
  },
  {
    key: "region_ids",
    label: "Regions",
    noun: "regions",
    max: 100,
    placeholder: "Region identifier",
  },
  {
    key: "branch_ids",
    label: "Branches",
    noun: "branches",
    max: 100,
    placeholder: "Branch identifier",
  },
  {
    key: "portfolio_ids",
    label: "Portfolios",
    noun: "portfolios",
    max: 100,
    placeholder: "Portfolio identifier",
  },
];

export const MAX_TOKEN_LENGTH = 64;

/** Same rule as the service: 1-64 characters, letters/digits plus "-", "_" and ".". */
export function isValidScopeToken(token: string): boolean {
  return (
    token.length > 0 &&
    token.length <= MAX_TOKEN_LENGTH &&
    /^[A-Za-z0-9._-]+$/.test(token)
  );
}

const unique = (values: string[]) => [...new Set(values)].sort();

/** Any stored scope (missing keys, nulls, non-array junk) as the four-array model. */
export function normalizeScope(raw: unknown): PolicyScope {
  const src = (raw && typeof raw === "object" ? raw : {}) as Record<
    string,
    unknown
  >;
  const pick = (k: ScopeKey) =>
    Array.isArray(src[k])
      ? unique(
          (src[k] as unknown[]).filter(
            (x): x is string => typeof x === "string",
          ),
        )
      : [];
  return {
    product_categories: pick("product_categories"),
    region_ids: pick("region_ids"),
    branch_ids: pick("branch_ids"),
    portfolio_ids: pick("portfolio_ids"),
  };
}

/** "All" in every dimension: the policy would apply bank-wide. */
export const isUnrestricted = (scope: PolicyScope): boolean =>
  SCOPE_KEYS.every((k) => scope[k].length === 0);

/** Split pasted/typed text on commas, semicolons, whitespace and newlines. */
export function splitTokens(text: string): string[] {
  return text
    .split(/[\s,;]+/)
    .map((t) => t.trim())
    .filter(Boolean);
}

export type AddResult = { values: string[]; error?: string };

/**
 * Adds typed/pasted identifiers to a dimension. Invalid identifiers are never added; the whole entry is refused with a
 * message naming them, so nothing is silently dropped. Duplicates are ignored. Product categories are upper-cased (they
 * are an upper-snake vocabulary); other identifiers keep their case because the bank's identifiers are case-sensitive.
 */
export function addScopeValues(
  dim: ScopeDimension,
  current: string[],
  text: string,
): AddResult {
  const typed = splitTokens(text).map((t) =>
    dim.key === "product_categories" ? t.toUpperCase() : t,
  );
  const bad = typed.filter((t) => !isValidScopeToken(t));
  if (bad.length)
    return {
      values: current,
      error: `${bad.slice(0, 3).join(", ")}${bad.length > 3 ? "…" : ""} ${bad.length === 1 ? "is not a valid identifier" : "are not valid identifiers"}. Use letters, digits, "-", "_" or "." (up to ${MAX_TOKEN_LENGTH} characters).`,
    };
  const values = unique([...current, ...typed]);
  if (values.length > dim.max)
    return {
      values: current,
      error: `A policy can name at most ${dim.max} ${dim.noun}.`,
    };
  return { values };
}

/* ------------------------------------------------------- editing state -------------------------------------------------- */

export type DimensionDraft = { mode: "all" | "specific"; values: string[] };
export type ScopeDraft = Record<ScopeKey, DimensionDraft>;

/** Editing state for a stored scope: a dimension with values is "specific", an empty one is "all". */
export function scopeToDraft(raw: unknown): ScopeDraft {
  const scope = normalizeScope(raw);
  const one = (k: ScopeKey): DimensionDraft => ({
    mode: scope[k].length ? "specific" : "all",
    values: scope[k],
  });
  return {
    product_categories: one("product_categories"),
    region_ids: one("region_ids"),
    branch_ids: one("branch_ids"),
    portfolio_ids: one("portfolio_ids"),
  };
}

/**
 * The request scope. "All" is ALWAYS the empty array, and values kept while the user toggled to "All" are never sent,
 * so "All" can never be combined with a selection.
 */
export function draftToScope(draft: ScopeDraft): PolicyScope {
  const one = (k: ScopeKey) =>
    draft[k].mode === "specific" ? unique(draft[k].values) : [];
  return {
    product_categories: one("product_categories"),
    region_ids: one("region_ids"),
    branch_ids: one("branch_ids"),
    portfolio_ids: one("portfolio_ids"),
  };
}

/** First problem with the draft, in plain words, or undefined. "Specific" with nothing chosen is not a valid state. */
export function validateScopeDraft(draft: ScopeDraft): string | undefined {
  for (const dim of SCOPE_DIMENSIONS) {
    const d = draft[dim.key];
    if (d.mode === "specific" && d.values.length === 0)
      return `${dim.label}: choose at least one, or switch to All ${dim.noun}.`;
    if (d.mode === "specific" && d.values.length > dim.max)
      return `${dim.label}: at most ${dim.max} allowed.`;
    if (d.mode === "specific" && d.values.some((v) => !isValidScopeToken(v)))
      return `${dim.label}: contains an invalid identifier.`;
  }
}

/* ----------------------------------------------------------- summary ---------------------------------------------------- */

const PRODUCT_NAMES: Record<string, string> = {
  CREDIT_CARD: "Credit cards",
  PERSONAL_LOAN: "Personal loans",
  ASSET_FINANCING: "Asset financing",
};

const humanise = (v: string) =>
  PRODUCT_NAMES[v] ??
  v
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (c) => c.toUpperCase());

export type ScopeLine = {
  key: ScopeKey;
  heading: string;
  all: boolean;
  /** Display text: "All" or a comma-separated list. */
  text: string;
  /** Stored identifiers. */
  values: string[];
  /** Display label for each value (same order); product categories get readable names. */
  labels: string[];
};

/** Readable summary lines: Applies to / Regions / Branches / Portfolios. */
export function summarizeScope(raw: unknown): ScopeLine[] {
  const scope = normalizeScope(raw);
  const heading: Record<ScopeKey, string> = {
    product_categories: "Applies to",
    region_ids: "Regions",
    branch_ids: "Branches",
    portfolio_ids: "Portfolios",
  };
  return SCOPE_KEYS.map((key) => {
    const values = scope[key];
    const all = values.length === 0;
    const shown = key === "product_categories" ? values.map(humanise) : values;
    return {
      key,
      heading: heading[key],
      all,
      values,
      labels: shown,
      text: all ? "All" : shown.join(", "),
    };
  });
}

/** One sentence describing where the policy applies (for dialogs and review). */
export function describeScope(raw: unknown): string {
  const scope = normalizeScope(raw);
  if (isUnrestricted(scope))
    return "Every account, in every product, region, branch and portfolio";
  const part = (k: ScopeKey, all: string) =>
    scope[k].length
      ? summarizeScope(scope).find((l) => l.key === k)!.text
      : all;
  return [
    scope.product_categories.length
      ? part("product_categories", "")
      : "All products",
    `regions: ${part("region_ids", "all")}`,
    `branches: ${part("branch_ids", "all")}`,
    `portfolios: ${part("portfolio_ids", "all")}`,
  ].join(" · ");
}
