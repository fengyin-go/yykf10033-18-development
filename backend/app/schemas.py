"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class SignInPayload(BaseModel):
    operator: str | None = "审计专员"


class WithdrawPayload(BaseModel):
    reason: str | None = ""


class RecalcPayload(BaseModel):
    receipt_no: str | None = None
    evidence_id: int | None = None
    period: str | None = None


class CorrectionPayload(BaseModel):
    changes: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = "贷后数据更正"
    metrics: dict[str, Any] | None = None
