"""Product-category reference: grouping, availability and permission handling, over a throwaway SQLite stand-in for the products table."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.api.deps import get_caller
from app.core.exceptions import install_handlers
from app.api.v1 import reference
from app.infrastructure.banking_reference import BankingReference, get_banking_reference
from app.domain.enums import Perm


def engine_with(rows):
    e = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with e.begin() as c:
        c.execute(text("ATTACH DATABASE ':memory:' AS banking"))
        c.execute(text("CREATE TABLE banking.products (product_code TEXT, product_name TEXT, category TEXT)"))
        for r in rows:
            c.execute(text("INSERT INTO banking.products VALUES (:c, :n, :k)"), dict(c=r[0], n=r[1], k=r[2]))
    return e


def app_for(ref: BankingReference, perms=(Perm.READ,)):
    app = FastAPI()
    install_handlers(app)
    app.include_router(reference.router, prefix="/api/v1")
    caller = SimpleNamespace(permissions=set(perms), ctx=None, user_id=None)
    app.dependency_overrides[get_banking_reference] = lambda: ref
    app.dependency_overrides[get_caller] = lambda: caller
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _perm_check(monkeypatch):
    # authorise purely from the stand-in caller's permission set (the real check is exercised by the integration suite)
    def require(caller, perm):
        if perm not in caller.permissions:
            from app.core.exceptions import Forbidden
            raise Forbidden("missing permission")
    monkeypatch.setattr(reference, "require_permission", require)


ROWS = [("HF-SYN", "Synthetic Home Finance", "ASSET_FINANCING"), ("AF-SYN", "Asset", "ASSET_FINANCING"),
        ("CC-SYN", "Synthetic Credit Card", "CREDIT_CARD"), ("PL-SYN", "Personal", "PERSONAL_LOAN")]


def test_groups_loaded_products_by_category():
    c = app_for(BankingReference(engine_with(ROWS), schema="banking"))
    r = c.get("/api/v1/reference/product-categories")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert [x["category"] for x in body["categories"]] == ["ASSET_FINANCING", "CREDIT_CARD", "PERSONAL_LOAN"]
    assert [p["code"] for p in body["categories"][0]["products"]] == ["AF-SYN", "HF-SYN"]


def test_only_categories_a_scope_could_store_are_offered():
    c = app_for(BankingReference(engine_with(ROWS + [("X", "x", "has space")]), schema="banking"))
    assert "has space" not in [x["category"] for x in c.get("/api/v1/reference/product-categories").json()["categories"]]


def test_empty_table_is_available_but_empty():
    c = app_for(BankingReference(engine_with([]), schema="banking"))
    assert c.get("/api/v1/reference/product-categories").json() == {"available": True, "categories": []}


def test_not_configured_is_unavailable_not_an_error(monkeypatch):
    monkeypatch.setattr("app.infrastructure.banking_reference._engine", lambda: None)
    c = app_for(BankingReference())
    assert c.get("/api/v1/reference/product-categories").json() == {"available": False, "categories": []}


def test_a_failing_read_is_unavailable_and_leaks_nothing():
    c = app_for(BankingReference(engine_with(ROWS), schema="missing_schema"))
    r = c.get("/api/v1/reference/product-categories")
    assert r.status_code == 200 and r.json() == {"available": False, "categories": []}


def test_requires_policy_read():
    c = app_for(BankingReference(engine_with(ROWS), schema="banking"), perms=())
    assert c.get("/api/v1/reference/product-categories").status_code == 403
