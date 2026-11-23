from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_caller
from app.application.authz import Caller, require_permission
from app.domain.enums import Perm
from app.infrastructure.banking_reference import BankingReference, get_banking_reference
from app.schemas.common import ERROR_RESPONSES

log = logging.getLogger(__name__)
router = APIRouter(prefix="/reference", tags=["Reference data"], responses=ERROR_RESPONSES)

_TOKEN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")  # a category the Scope model could not store is never offered


class ProductRef(BaseModel):
    code: str
    name: str


class ProductCategoryOut(BaseModel):
    category: str
    products: list[ProductRef]


class ProductCategoriesOut(BaseModel):
    """`available=false` means the reference could not be read (not configured or failing): the UI then accepts typed identifiers."""
    available: bool
    categories: list[ProductCategoryOut] = []


@router.get("/product-categories", response_model=ProductCategoriesOut,
            summary="Product categories currently loaded (data seed), for choosing a policy's product scope")
def product_categories(caller: Caller = Depends(get_caller), ref: BankingReference = Depends(get_banking_reference)):
    require_permission(caller, Perm.READ)
    if not ref.configured:
        return ProductCategoriesOut(available=False)
    try:
        rows = ref.products()
    except Exception:  # noqa: BLE001 -- reference data is a convenience; never fail the screen, never leak connection details
        log.warning("banking product reference could not be read", exc_info=True)
        return ProductCategoriesOut(available=False)
    grouped: dict[str, list[ProductRef]] = {}
    for r in rows:
        if _TOKEN.match(r.category):
            grouped.setdefault(r.category, []).append(ProductRef(code=r.code, name=r.name))
    return ProductCategoriesOut(available=True, categories=[ProductCategoryOut(category=c, products=p) for c, p in sorted(grouped.items())])
