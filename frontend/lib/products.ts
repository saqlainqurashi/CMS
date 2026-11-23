/** The bank's business groups and how a loan's product type is labelled across the CBS simulator and the CMS screens. */
export const BUSINESS_GROUPS: Record<
  string,
  { short: string; name: string; blurb: string }
> = {
  CRBG: {
    short: "CRBG",
    name: "Commercial & Retail Banking Group",
    blurb:
      "Individual retail consumer loans: personal loans, home finance and car finance, initiated and processed through retail branches.",
  },
  SME_AGRI: {
    short: "SME & Agri",
    name: "SME & Agriculture Financing",
    blurb:
      "Business expansion loans, working-capital lines and agricultural credit such as crop lending.",
  },
  CIBG: {
    short: "CIBG",
    name: "Corporate & Investment Banking",
    blurb:
      "High-volume syndicated loans, commodity operations financing and public sector lending for large corporations and institutions.",
  },
};
export const GROUP_ORDER = ["CRBG", "SME_AGRI", "CIBG"] as const;

export const groupShort = (g: string | null | undefined) =>
  g ? (BUSINESS_GROUPS[g]?.short ?? g) : null;
export const groupName = (g: string | null | undefined) =>
  g ? (BUSINESS_GROUPS[g]?.name ?? g) : null;

type ProductBearing = {
  product_family?: string | null;
  product_name?: string | null;
  business_group?: string | null;
};
/** "Home Finance · CRBG", falling back to the engine category label when the bank's product details are unavailable. */
export function productLine(a: ProductBearing, fallback: string): string {
  const title = a.product_family || a.product_name || fallback;
  const g = groupShort(a.business_group);
  return g ? `${title} · ${g}` : title;
}
