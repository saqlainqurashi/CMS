from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CustomerIn(Strict):
    full_name: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=60)
    province: str = Field("Punjab", max_length=60)
    branch_code: str = Field(min_length=1, max_length=20)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    monthly_income: Decimal = Field(Decimal("100000"), gt=0, max_digits=14, decimal_places=2)
    employment_type: str = Field("SALARIED", max_length=30)


class ProductIn(Strict):
    """A new loan product type for the simulated bank (synthetic terms only). Credit cards are not simulated in this release."""
    product_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{1,28}$", description="Unique code, upper-case letters, digits and dashes (e.g. PL-GOLD)")
    product_name: str = Field(min_length=3, max_length=120)
    category: Literal["PERSONAL_LOAN", "ASSET_FINANCING"]
    terms: list[int] = Field(min_length=1, max_length=12, description="Offered terms in monthly installments")
    rate_min: Decimal = Field(ge=0, le=60, max_digits=6, decimal_places=2)
    rate_max: Decimal = Field(ge=0, le=60, max_digits=6, decimal_places=2)
    principal_min: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    principal_max: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    family: str | None = Field(None, min_length=3, max_length=60, description="What the product is called in the business (e.g. Home Finance)")
    business_group: Literal["CRBG", "SME_AGRI", "CIBG"] | None = Field(None, description="The business group that owns the product")
    method: Literal["REDUCING_BALANCE", "FLAT_RATE"] | None = Field(None, description="Installment method; defaults from the category")

    @model_validator(mode="after")
    def _ranges(self):
        if any(not 1 <= x <= 120 for x in self.terms):
            raise ValueError("Each term must be between 1 and 120 months")
        if self.rate_max < self.rate_min:
            raise ValueError("The maximum rate cannot be below the minimum rate")
        if self.principal_max < self.principal_min:
            raise ValueError("The maximum principal cannot be below the minimum principal")
        return self


class CustomerPatch(Strict):
    full_name: str | None = Field(None, min_length=2, max_length=120)
    city: str | None = Field(None, min_length=2, max_length=60)
    province: str | None = Field(None, max_length=60)
    branch_code: str | None = Field(None, min_length=1, max_length=20)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    monthly_income: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=2)


class AccountIn(Strict):
    customer_id: str
    product_code: str = Field(min_length=1, max_length=30)
    principal: Decimal = Field(gt=0, max_digits=14, decimal_places=2, description="Loan principal (financing products)")
    term_months: int = Field(12, ge=1, le=120)
    annual_rate_pct: Decimal = Field(Decimal("18"), ge=0, le=60)
    first_due_in_days: int = Field(30, ge=1, le=120, description="Days from disbursement to the first installment due date")
    overdue_days: int | None = Field(None, ge=1, le=365, description="Demo control: back-date the loan so its FIRST installment is already this many "
                                     "days past due and unpaid (later monthly installments that have also passed are overdue too)")

    @model_validator(mode="after")
    def _one_timing(self):
        if self.overdue_days is not None and "first_due_in_days" in self.model_fields_set:
            raise ValueError("Give either first_due_in_days or overdue_days, not both")
        return self


class PaymentIn(Strict):
    kind: Literal["PARTIAL", "FULL_INSTALLMENT", "OVERDUE_SETTLEMENT", "FULL_PAYOFF"]
    amount: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=80)
    channel: str = Field("BRANCH", max_length=20)


class ReversalIn(Strict):
    idempotency_key: str = Field(min_length=8, max_length=80)
    reason: Literal["CUSTOMER_REQUEST", "BANK_ERROR", "RETURNED_CHEQUE"] = "RETURNED_CHEQUE"


class AdvanceIn(Strict):
    days: int | None = Field(None, ge=1, le=366)
    to_date: date | None = None


class MissInstallmentIn(Strict):
    account_id: str
    days_past_due: int = Field(1, ge=1, le=120)


class OverdueIn(Strict):
    scenario: Literal["SALARY_DELAY", "MISSED_INSTALLMENT", "PARTIAL_PAYER", "TWO_MISSED", "SERIOUS", "CUSTOM"]
    due_date: date | None = Field(None, description="CUSTOM only: the date the oldest unpaid installment fell due (DPD follows from the simulated date)")

    @model_validator(mode="after")
    def _custom_needs_a_date(self):
        if (self.scenario == "CUSTOM") != (self.due_date is not None):
            raise ValueError("A due_date is required for the CUSTOM scenario and not allowed for the others")
        return self


class DemoReceiptIn(Strict):
    """A customer's payment received by the bank on behalf of a Collections promise (demo only). Always a PARTIAL payment of this amount."""
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=80)
