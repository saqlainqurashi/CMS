"use client";
import { useState } from "react";
import { Bike, CreditCard, Plus, Wallet } from "lucide-react";
import { Notice, PageHeader, QueryState } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Chip } from "@/features/collections/common";
import {
  money,
  useProducts,
  useSimMutation,
  type ProductInput,
  type ProductType,
} from "@/lib/simulator/api";
import { BUSINESS_GROUPS, GROUP_ORDER } from "@/lib/products";
import { DemoBanner } from "./common";

const CATEGORY: Record<ProductType["category"], string> = {
  PERSONAL_LOAN: "Personal loan",
  ASSET_FINANCING: "Asset financing",
  CREDIT_CARD: "Credit card",
};
const ICON = {
  PERSONAL_LOAN: Wallet,
  ASSET_FINANCING: Bike,
  CREDIT_CARD: CreditCard,
} as const;
const range = (r: [number, number] | null, fmt: (n: number) => string) =>
  r ? (r[0] === r[1] ? fmt(r[0]) : `${fmt(r[0])} – ${fmt(r[1])}`) : "—";
const pct = (n: number) => `${n}%`;

export function ProductsPage() {
  const products = useProducts();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader
        eyebrow="BANKING SIMULATOR"
        title="Product types"
        description="The financing products this bank offers. New loans pick from these; add more to try different terms."
        actions={
          <Button onClick={() => setAdding(true)}>
            <Plus size={15} /> Add product
          </Button>
        }
      />
      <DemoBanner />
      <QueryState query={products}>
        {products.data && <GroupedProducts items={products.data.items} />}
      </QueryState>
      {adding && <AddProductDialog onClose={() => setAdding(false)} />}
    </>
  );
}

function GroupedProducts({ items }: { items: ProductType[] }) {
  const sections = [
    ...GROUP_ORDER.map((g) => ({
      key: g as string,
      name: BUSINESS_GROUPS[g].name,
      blurb: BUSINESS_GROUPS[g].blurb,
      items: items.filter((p) => p.business_group === g),
    })),
    {
      key: "OTHER",
      name: "Other products",
      blurb: "Products not assigned to a business group.",
      items: items.filter(
        (p) => !p.business_group || !(p.business_group in BUSINESS_GROUPS),
      ),
    },
  ].filter((x) => x.items.length);
  return (
    <div className="product-sections">
      {sections.map((sec) => (
        <section key={sec.key} aria-labelledby={`grp-${sec.key}`}>
          <div className="product-section-head">
            <h2 id={`grp-${sec.key}`}>{sec.name}</h2>
            <span>
              {sec.items.length} product{sec.items.length === 1 ? "" : "s"}
            </span>
          </div>
          <p className="product-section-blurb">{sec.blurb}</p>
          <div className="product-grid">
            {sec.items.map((p) => (
              <ProductCard key={p.product_code} p={p} />
            ))}
          </div>
        </section>
      ))}
      <aside className="product-note" role="note">
        <strong>Special Asset Management (SAM)</strong>
        <p>
          Handles loan restructuring, non-performing loans and the recovery of
          defaulted accounts. It is not a product: it is the recovery side that
          the collections system (CMS) represents, where overdue loans from
          every product above end up as cases.
        </p>
      </aside>
    </div>
  );
}

function ProductCard({ p }: { p: ProductType }) {
  const Icon = ICON[p.category];
  const facts: [string, string][] = p.card
    ? [
        [
          "Minimum payment",
          `${p.card.min_pct}% (floor ${money(p.card.min_floor)})`,
        ],
        ["Late fee", money(p.card.late_fee)],
        ["Monthly finance rate", `${p.card.monthly_finance_rate_pct}%`],
        ["Statement due", `${p.card.statement_due_days} days`],
      ]
    : [
        ["Method", (p.method ?? "—").replaceAll("_", " ").toLowerCase()],
        ["Treated as", CATEGORY[p.category].toLowerCase()],
        ["Terms", p.terms ? `${p.terms.join(", ")} months` : "—"],
        ["Annual rate", range(p.rate_range, pct)],
        ["Principal", range(p.principal_range, (n) => money(n))],
      ];
  return (
    <article className="product-card">
      <header>
        <span className="product-icon" aria-hidden>
          <Icon size={20} />
        </span>
        <div>
          <h3>{p.product_name}</h3>
          <small className="mono">{p.product_code}</small>
        </div>
      </header>
      <div className="product-tags">
        {p.family && <Chip value={p.family} tone="blue" />}
        {p.business_group && BUSINESS_GROUPS[p.business_group] && (
          <Chip value={BUSINESS_GROUPS[p.business_group].short} tone="gray" />
        )}
        {p.source === "SIMULATOR" && <Chip value="Added here" tone="green" />}
        {!p.supported && <Chip value="Not simulated yet" tone="gray" />}
      </div>
      <dl>
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <footer>
        <strong>{p.accounts.toLocaleString("en-PK")}</strong>
        <span>{p.accounts === 1 ? "account" : "accounts"} on this product</span>
      </footer>
    </article>
  );
}

/** Adds a loan product type. Used by the Product types page and by the New financing account form; `onCreated` gets the new product. */
export function AddProductDialog({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated?: (p: ProductType) => void;
}) {
  const [f, setF] = useState({
    product_code: "",
    product_name: "",
    category: "PERSONAL_LOAN" as ProductInput["category"],
    terms: "6, 12, 24",
    rate_min: "15",
    rate_max: "24",
    principal_min: "50000",
    principal_max: "1000000",
    family: "",
    business_group: "CRBG" as NonNullable<ProductInput["business_group"]>,
    method: "" as "" | NonNullable<ProductInput["method"]>,
  });
  const create = useSimMutation<ProductInput, ProductType>(() => "products");
  const terms = f.terms
    .split(/[,\s]+/)
    .filter(Boolean)
    .map(Number);
  const valid =
    /^[A-Z][A-Z0-9-]{1,28}$/.test(f.product_code) &&
    f.product_name.trim().length >= 3 &&
    terms.length > 0 &&
    (f.family.trim() === "" || f.family.trim().length >= 3) &&
    terms.every((t) => Number.isInteger(t) && t >= 1 && t <= 120) &&
    Number(f.rate_max) >= Number(f.rate_min) &&
    Number(f.principal_min) > 0 &&
    Number(f.principal_max) >= Number(f.principal_min);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) =>
    setF({ ...f, [k]: e.target.value });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add a product type"
      description="A synthetic loan product for the simulated bank. Credit cards are not simulated in this release."
      wide
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          e.stopPropagation(); // never also submit a form this dialog was opened from
          create.mutate(
            {
              ...f,
              product_name: f.product_name.trim(),
              terms,
              family: f.family.trim() || undefined,
              method: f.method || undefined,
            },
            {
              onSuccess: (p) => {
                onCreated?.(p);
                onClose();
              },
            },
          );
        }}
      >
        <div className="dialog-body form-grid">
          <label className="field">
            <span>Product name</span>
            <input
              value={f.product_name}
              onChange={set("product_name")}
              placeholder="Gold Personal Loan"
              maxLength={120}
              autoFocus
            />
          </label>
          <label className="field">
            <span>Product code</span>
            <input
              value={f.product_code}
              onChange={(e) =>
                setF({ ...f, product_code: e.target.value.toUpperCase() })
              }
              placeholder="PL-GOLD"
              maxLength={30}
              className="mono"
            />
          </label>
          <label className="field">
            <span>Business group</span>
            <select value={f.business_group} onChange={set("business_group")}>
              {GROUP_ORDER.map((g) => (
                <option key={g} value={g}>
                  {BUSINESS_GROUPS[g].name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Product type (what it is called)</span>
            <input
              value={f.family}
              onChange={set("family")}
              placeholder="Home Finance"
              maxLength={60}
            />
          </label>
          <label className="field">
            <span>Treated as</span>
            <select value={f.category} onChange={set("category")}>
              <option value="PERSONAL_LOAN">
                Term loan (personal-loan rules)
              </option>
              <option value="ASSET_FINANCING">
                Asset financing (collateral rules)
              </option>
            </select>
          </label>
          <label className="field">
            <span>Installment method</span>
            <select value={f.method} onChange={set("method")}>
              <option value="">
                Default for the category (
                {f.category === "PERSONAL_LOAN"
                  ? "reducing balance"
                  : "flat rate"}
                )
              </option>
              <option value="REDUCING_BALANCE">Reducing balance</option>
              <option value="FLAT_RATE">Flat rate</option>
            </select>
          </label>
          <label className="field">
            <span>Terms (months, comma separated)</span>
            <input
              value={f.terms}
              onChange={set("terms")}
              placeholder="6, 12, 24"
            />
          </label>
          <label className="field">
            <span>Annual rate from (%)</span>
            <input
              type="number"
              min={0}
              max={60}
              step="0.01"
              value={f.rate_min}
              onChange={set("rate_min")}
            />
          </label>
          <label className="field">
            <span>Annual rate to (%)</span>
            <input
              type="number"
              min={0}
              max={60}
              step="0.01"
              value={f.rate_max}
              onChange={set("rate_max")}
            />
          </label>
          <label className="field">
            <span>Principal from (PKR)</span>
            <input
              type="number"
              min={1}
              value={f.principal_min}
              onChange={set("principal_min")}
            />
          </label>
          <label className="field">
            <span>Principal to (PKR)</span>
            <input
              type="number"
              min={1}
              value={f.principal_max}
              onChange={set("principal_max")}
            />
          </label>
        </div>
        <Notice error={create.error} />
        <div className="dialog-footer">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={!valid || create.isPending}>
            Add product
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
