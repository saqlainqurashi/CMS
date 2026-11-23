"use client";
import { useId, useState } from "react";
import { Globe2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useProductCategories } from "@/lib/policy-strategy/hooks";
import {
  SCOPE_DIMENSIONS,
  type PolicyScope,
  addScopeValues,
  describeScope,
  draftToScope,
  isUnrestricted,
  summarizeScope,
  type ScopeDimension,
  type ScopeDraft,
  type ScopeKey,
} from "@/lib/policy-strategy/scope";

/**
 * Where the product suggestions stand. They come from the products loaded by the data-seed tooling (see useProductCategories);
 * nothing is hardcoded here. Any valid identifier can still be typed whatever the state.
 */
export type ProductSource = {
  state: "loading" | "ready" | "unavailable";
  categories: string[];
};
const NO_PRODUCT_SOURCE: ProductSource = {
  state: "unavailable",
  categories: [],
};

const HELP: Record<ScopeKey, string> = {
  product_categories: "Which kinds of account, such as CREDIT_CARD.",
  region_ids: "Which regions, exactly as they appear on the account.",
  branch_ids: "Which branches, exactly as they appear on the account.",
  portfolio_ids: "Which portfolios, exactly as they appear on the account.",
};

/** Banner shown whenever every dimension is "All". */
export function UnrestrictedNotice({ scope }: { scope: PolicyScope }) {
  if (!isUnrestricted(scope)) return null;
  return (
    <div className="ws-callout ws-callout-warn" role="status">
      <Globe2 size={16} aria-hidden />
      <div>
        <strong>Bank-wide scope.</strong> No product, region, branch or
        portfolio is selected, so this policy would apply to every collection
        account. If that is not intended, narrow at least one dimension.
      </div>
    </div>
  );
}

function Dimension({
  dim,
  value,
  onChange,
  disabled,
  suggestions,
  note,
}: {
  dim: ScopeDimension;
  value: ScopeDraft[ScopeKey];
  onChange: (v: ScopeDraft[ScopeKey]) => void;
  disabled?: boolean;
  suggestions?: string[];
  note?: string;
}) {
  const uid = useId();
  const [text, setText] = useState("");
  const [error, setError] = useState<string>();
  const specific = value.mode === "specific";

  const add = (raw: string) => {
    if (!raw.trim()) return;
    const r = addScopeValues(dim, value.values, raw);
    if (r.error) return setError(r.error);
    setError(undefined);
    setText("");
    onChange({ mode: "specific", values: r.values });
  };
  const remove = (v: string) =>
    onChange({ ...value, values: value.values.filter((x) => x !== v) });

  return (
    <fieldset className="ws-scope-dim" disabled={disabled}>
      <legend>{dim.label}</legend>
      <p className="ws-muted" id={`${uid}-help`}>
        {HELP[dim.key]}
      </p>
      <div className="ws-scope-mode" role="radiogroup" aria-label={dim.label}>
        <label>
          <input
            type="radio"
            name={`${uid}-mode`}
            checked={!specific}
            onChange={() => {
              setError(undefined);
              setText("");
              onChange({ ...value, mode: "all" });
            }}
          />
          All {dim.noun}
        </label>
        <label>
          <input
            type="radio"
            name={`${uid}-mode`}
            checked={specific}
            onChange={() => onChange({ ...value, mode: "specific" })}
          />
          Specific {dim.noun}
        </label>
      </div>
      {specific && (
        <div className="ws-scope-body">
          {value.values.length > 0 && (
            <ul className="ws-scope-chips" aria-label={`Selected ${dim.noun}`}>
              {value.values.map((v) => (
                <li key={v}>
                  <span className="mono">{v}</span>
                  <button
                    type="button"
                    aria-label={`Remove ${v} from ${dim.noun}`}
                    onClick={() => remove(v)}
                  >
                    <X size={12} aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="ws-scope-add">
            <input
              aria-label={`Add ${dim.noun}`}
              aria-describedby={`${uid}-help`}
              aria-invalid={!!error}
              list={suggestions ? `${uid}-list` : undefined}
              value={text}
              placeholder={dim.placeholder}
              maxLength={400}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => {
                setText(e.target.value);
                if (error) setError(undefined);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === ",") {
                  e.preventDefault();
                  add(text);
                }
              }}
              onBlur={() => add(text)}
            />
            {suggestions && (
              <datalist id={`${uid}-list`}>
                {suggestions
                  .filter((s) => !value.values.includes(s))
                  .map((s) => (
                    <option key={s} value={s} />
                  ))}
              </datalist>
            )}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => add(text)}
              disabled={!text.trim()}
            >
              Add
            </Button>
            {value.values.length > 0 && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => onChange({ ...value, values: [] })}
              >
                Clear
              </Button>
            )}
          </div>
          {suggestions && (
            <div className="ws-scope-suggest">
              {suggestions
                .filter((s) => !value.values.includes(s))
                .map((s) => (
                  <button
                    type="button"
                    key={s}
                    onClick={() => add(s)}
                    aria-label={`Add ${s}`}
                  >
                    + {s}
                  </button>
                ))}
            </div>
          )}
          {note && <span className="ws-muted">{note}</span>}
          {error && (
            <span className="field-error" role="alert">
              {error}
            </span>
          )}
          {value.values.length === 0 && !error && (
            <span className="ws-muted">
              Nothing chosen yet. Add at least one, or switch to All {dim.noun}.
            </span>
          )}
        </div>
      )}
    </fieldset>
  );
}

/**
 * The Policy Scope section: which accounts the policy applies to. Not the policy category (what it decides) and not the
 * rules (when it recommends an action).
 */
export function ScopeEditor({
  value,
  onChange,
  disabled,
  products = NO_PRODUCT_SOURCE,
}: {
  value: ScopeDraft;
  onChange: (v: ScopeDraft) => void;
  disabled?: boolean;
  products?: ProductSource;
}) {
  const productNote =
    products.state === "loading"
      ? "Loading the product categories in use…"
      : products.state === "unavailable"
        ? "The product list could not be loaded. Type the category instead."
        : products.categories.length === 0
          ? "No products are loaded yet (a system administrator can load them under Data seeding). Type the category instead."
          : "Suggestions come from the products loaded in the system.";
  return (
    <div className="ws-scope">
      <p className="ws-muted">
        Policy scope decides <strong>which accounts</strong> this policy applies
        to. Leave a dimension on <em>All</em> to put no limit on it. Rules,
        below, decide what the policy recommends for those accounts.
      </p>
      <div className="ws-scope-grid">
        {SCOPE_DIMENSIONS.map((dim) => (
          <Dimension
            key={dim.key}
            dim={dim}
            value={value[dim.key]}
            disabled={disabled}
            suggestions={
              dim.key === "product_categories" && products.categories.length
                ? products.categories
                : undefined
            }
            note={dim.key === "product_categories" ? productNote : undefined}
            onChange={(v) => onChange({ ...value, [dim.key]: v })}
          />
        ))}
      </div>
      <p className="ws-scope-effect" aria-live="polite">
        <strong>Will apply to:</strong> {describeScope(draftToScope(value))}
      </p>
      <UnrestrictedNotice scope={draftToScope(value)} />
    </div>
  );
}

/** The editor fed by the loaded product categories. Used by the New Policy form and the draft editor. */
export function ConnectedScopeEditor(
  props: Omit<React.ComponentProps<typeof ScopeEditor>, "products">,
) {
  const q = useProductCategories();
  const products: ProductSource = q.isPending
    ? { state: "loading", categories: [] }
    : q.isError || !q.data?.available
      ? { state: "unavailable", categories: [] }
      : {
          state: "ready",
          categories: q.data.categories.map((c) => c.category),
        };
  return <ScopeEditor {...props} products={products} />;
}

/** Read-only scope (policy detail, review, approval): Applies to / Regions / Branches / Portfolios. */
export function ScopeSummary({ scope }: { scope: unknown }) {
  const lines = summarizeScope(scope);
  return (
    <dl className="ws-scope-summary" aria-label="Policy scope">
      {lines.map((l) => (
        <div key={l.key}>
          <dt>{l.heading}</dt>
          <dd className={l.all ? "ws-muted" : undefined}>
            {l.all ? (
              "All"
            ) : (
              <ul className="ws-scope-chips">
                {l.values.map((v, i) => (
                  <li key={v}>
                    <span
                      className={l.key === "product_categories" ? "" : "mono"}
                      title={v}
                    >
                      {l.labels[i]}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
