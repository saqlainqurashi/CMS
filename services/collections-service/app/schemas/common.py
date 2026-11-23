from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    details: list[dict] | dict | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


ERROR_RESPONSES: dict[int | str, dict] = {
    401: {"model": ErrorEnvelope, "description": "Missing / invalid token"},
    403: {"model": ErrorEnvelope, "description": "Permission or resource scope denied"},
    404: {"model": ErrorEnvelope, "description": "Not found"},
    409: {"model": ErrorEnvelope, "description": "Conflict with the current state (e.g. invalid status transition)"},
    422: {"model": ErrorEnvelope, "description": "Validation or business-rule error"},
    503: {"model": ErrorEnvelope, "description": "Authorization / upstream service unavailable (fails closed)"},
}
