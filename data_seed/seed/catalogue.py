"""The bank's PRODUCT CATALOGUE (synthetic) and how it reaches every database.

Nothing here is any real bank's product, rate or term. Products are grouped by the business group that owns them (CRBG retail,
SME & Agriculture, CIBG corporate). Special Asset Management (restructuring, NPLs, recovery) is a function, not a product, so it has no entry.

Engine categories: Collections, Delinquency and the seeder only understand PERSONAL_LOAN, ASSET_FINANCING and CREDIT_CARD, so every product here maps onto
the closest one and keeps its real business identity in `config.family` / `config.business_group`. Working-capital and agricultural lines are modelled
as amortising term loans.

This module is the single source of truth: the seeder (`python -m seed.cli seed-products`, also run by `run` and `ingest`) loads it, and the banking
simulator reads the same definitions at start-up. It is deliberately NOT part of `reference_rows()`: the portfolio generator maps category -> product
there, so extra products with an existing category would silently change which product the generated accounts use.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

BUSINESS_GROUPS = {
    "CRBG": "Commercial & Retail Banking Group",
    "SME_AGRI": "SME & Agriculture Financing",
    "CIBG": "Corporate & Investment Banking",
}

# Attributes added to the three products the generator creates (PL-SYN, CC-SYN, AF-SYN). Merged under any existing config, so re-running is safe.
BASE_PRODUCT_ATTRIBUTES: dict[str, dict[str, str]] = {
    "PL-SYN": {"family": "Personal Loan", "business_group": "CRBG"},
    "AF-SYN": {"family": "Bike & Scooter Financing", "business_group": "CRBG"},
    "CC-SYN": {"family": "Credit Card"},
}


@dataclass(frozen=True)
class CatalogueProduct:
    code: str
    name: str
    category: str  # engine category: PERSONAL_LOAN | ASSET_FINANCING
    method: str  # REDUCING_BALANCE | FLAT_RATE
    family: str
    business_group: str
    terms: tuple[int, ...]
    rate_range: tuple[float, float]  # annual %, synthetic
    principal_range: tuple[int, int]  # PKR, synthetic


PRODUCT_CATALOGUE: tuple[CatalogueProduct, ...] = (
    CatalogueProduct("HF-SYN", "Synthetic Home Finance", "ASSET_FINANCING", "REDUCING_BALANCE", "Home Finance", "CRBG",
                     (60, 84, 96, 120), (11, 19), (2_000_000, 50_000_000)),
    CatalogueProduct("CF-SYN", "Synthetic Car Finance", "ASSET_FINANCING", "FLAT_RATE", "Car Finance", "CRBG",
                     (12, 24, 36, 48, 60), (13, 20), (500_000, 8_000_000)),
    CatalogueProduct("SME-EXP-SYN", "Synthetic Business Expansion Loan", "PERSONAL_LOAN", "REDUCING_BALANCE", "Business Expansion Loan", "SME_AGRI",
                     (12, 24, 36, 48, 60), (16, 26), (500_000, 25_000_000)),
    CatalogueProduct("SME-WC-SYN", "Synthetic Working Capital Finance", "PERSONAL_LOAN", "REDUCING_BALANCE", "Working Capital Finance", "SME_AGRI",
                     (6, 9, 12), (15, 24), (300_000, 15_000_000)),
    CatalogueProduct("AGRI-SYN", "Synthetic Agricultural Credit (Crop Lending)", "PERSONAL_LOAN", "REDUCING_BALANCE", "Agricultural Credit", "SME_AGRI",
                     (6, 9, 12, 18), (10, 18), (100_000, 5_000_000)),
    CatalogueProduct("CIB-SYND-SYN", "Synthetic Syndicated Term Loan", "PERSONAL_LOAN", "REDUCING_BALANCE", "Syndicated Loan", "CIBG",
                     (36, 60, 84, 120), (9, 16), (100_000_000, 5_000_000_000)),
    CatalogueProduct("CIB-COMM-SYN", "Synthetic Commodity Operations Financing", "PERSONAL_LOAN", "REDUCING_BALANCE", "Commodity Operations Financing", "CIBG",
                     (3, 6, 9, 12), (10, 17), (50_000_000, 2_000_000_000)),
    CatalogueProduct("CIB-PUB-SYN", "Synthetic Public Sector Lending", "PERSONAL_LOAN", "REDUCING_BALANCE", "Public Sector Lending", "CIBG",
                     (24, 60, 84, 120), (8, 14), (100_000_000, 5_000_000_000)),
)


def config_for(p: CatalogueProduct) -> dict:
    """The JSON stored in products.config (the same keys the generator uses for its own loan products, plus family / business_group)."""
    return dict(terms=sorted(set(p.terms)), method=p.method, rate_range=list(p.rate_range), principal_range=list(p.principal_range),
                family=p.family, business_group=p.business_group, source="CATALOGUE")


def product_id(code: str) -> uuid.UUID:
    from seed.generators.reference import REF_NS  # imported lazily: reference.py imports this module

    return uuid.uuid5(REF_NS, f"product|{code}")  # the same id scheme as the generator's own products


def rows(currency: str = "PKR") -> list[dict]:
    return [dict(product_id=product_id(p.code), product_code=p.code, product_name=p.name, category=p.category, currency=currency,
                 config=config_for(p), is_synthetic=True) for p in PRODUCT_CATALOGUE]


def load_catalogue(conn) -> dict[str, int]:
    """Idempotent. Adds each catalogue product (or refreshes its name/category/config if it already exists, keeping its id so accounts stay linked),
    and merges family / business_group onto the generator's own products. Returns counts. The caller commits (psycopg `with` block)."""
    added = refreshed = 0
    for r in rows():
        cur = conn.execute(
            "INSERT INTO products (product_id, product_code, product_name, category, currency, config, is_synthetic) "
            "VALUES (%s, %s, %s, %s, %s, %s::jsonb, true) "
            "ON CONFLICT (product_code) DO UPDATE SET product_name = EXCLUDED.product_name, category = EXCLUDED.category, config = EXCLUDED.config "
            "RETURNING (xmax = 0)",
            (r["product_id"], r["product_code"], r["product_name"], r["category"], r["currency"], json.dumps(r["config"])))
        if cur.fetchone()[0]:
            added += 1
        else:
            refreshed += 1
    backfilled = 0
    for code, attrs in BASE_PRODUCT_ATTRIBUTES.items():
        # attrs first, then the existing config: existing keys always win, missing ones are filled in
        cur = conn.execute("UPDATE products SET config = %s::jsonb || config WHERE product_code = %s AND NOT (config @> %s::jsonb)",
                           (json.dumps(attrs), code, json.dumps(attrs)))
        backfilled += cur.rowcount
    return {"added": added, "refreshed": refreshed, "base_products_updated": backfilled}
