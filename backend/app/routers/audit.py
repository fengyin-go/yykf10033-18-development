"""内审稽核证据包路由：只做参数转发与 HTTP 适配，业务判断全部在 AuditPackService。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas import (
    ActionResult,
    CorrectionPayload,
    RecalcPayload,
    SignInPayload,
    WithdrawPayload,
)
from app.services.audit_pack import AuditPackService

router = APIRouter(prefix="/api/audit", tags=["内审稽核证据包"])
service = AuditPackService()


def _ok(entry: object, message: str) -> ActionResult:
    return ActionResult(ok=True, message=message, entry=entry)


def _fail(message: str) -> ActionResult:
    return ActionResult(ok=False, message=message, entry=None)


@router.get("/rounds")
def list_rounds() -> dict[str, object]:
    return {"items": service.list_rounds()}


@router.get("/evidence")
def list_evidence(round_id: int | None = None) -> dict[str, object]:
    return {"items": service.list_evidence(round_id)}


@router.get("/versions")
def list_versions(report_id: int | None = None) -> dict[str, object]:
    return {"items": service.list_versions(report_id)}


@router.get("/todos")
def list_todos() -> dict[str, object]:
    return {"items": service.list_todos()}


@router.get("/corrections")
def list_corrections() -> dict[str, object]:
    return {"items": service.list_corrections()}


@router.get("/packs/{round_id}")
def get_pack(round_id: int) -> dict[str, object]:
    try:
        return service.evidence_pack(round_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/packs/{round_id}/export")
def export_pack(round_id: int) -> StreamingResponse:
    try:
        filename, content = service.export_pack_csv(round_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/evidence/{evidence_id}/sign-in", response_model=ActionResult)
def sign_in(evidence_id: int, payload: SignInPayload) -> ActionResult:
    entry, message = service.sign_in(evidence_id, operator=payload.operator or "审计专员")
    return _ok(entry, message) if entry is not None else _fail(message)


@router.post("/evidence/{evidence_id}/withdraw", response_model=ActionResult)
def withdraw(evidence_id: int, payload: WithdrawPayload) -> ActionResult:
    entry, message = service.withdraw(evidence_id, reason=payload.reason or "")
    return _ok(entry, message) if entry is not None else _fail(message)


@router.post("/recalc", response_model=ActionResult)
def recalc(payload: RecalcPayload) -> ActionResult:
    if payload.receipt_no:
        entry, message = service.recalc_by_receipt(payload.receipt_no, payload.period)
    elif payload.evidence_id is not None:
        entry, message = service.recalc_evidence(payload.evidence_id, payload.period)
    else:
        return _fail("请提供回执编号或证据ID后发起复算")
    return _ok(entry, message) if entry is not None else _fail(message)


@router.post("/reports/{report_id}/corrections", response_model=ActionResult)
def create_correction(report_id: int, payload: CorrectionPayload) -> ActionResult:
    entry, message = service.create_correction(
        report_id, payload.changes, reason=payload.reason or "贷后数据更正",
        metrics=payload.metrics,
    )
    return _ok(entry, message) if entry is not None else _fail(message)


@router.post("/versions/{version_id}/confirm-correction", response_model=ActionResult)
def confirm_correction(version_id: int) -> ActionResult:
    entry, message = service.confirm_correction(version_id)
    return _ok(entry, message) if entry is not None else _fail(message)
