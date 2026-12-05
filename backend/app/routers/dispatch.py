"""坑槽派工接口：按班次批量派工、查询派工批次、读取养护方案回执。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import ActionResult, DispatchPayload, EntryPayload
from app.services import service_for
from app.services.dispatch import dispatch_batch, list_dispatches, register_for_plan, receipts_for

router = APIRouter(prefix="/api", tags=["坑槽派工"])


@router.post("/pothole/dispatch", response_model=ActionResult)
def create_dispatch(payload: DispatchPayload) -> ActionResult:
    result = dispatch_batch(payload.values)
    return ActionResult(
        ok=bool(result.get("ok")),
        message=str(result.get("message")),
        entry=result.get("entry"),
        dispatch=result,
    )


# 班组从逐坑派工回执继续办方案；与资源路由里的
# /api/repair/{entry_id}/actions（action=登记派工回执）等价。
@router.post("/repair/{entry_id}/dispatch-receipt", response_model=ActionResult)
def register_repair_receipt(entry_id: int,
                            payload: EntryPayload | None = None) -> ActionResult:
    service = service_for("repair")
    entry = service.get_entry(entry_id) if service else None
    if entry is None:
        raise HTTPException(status_code=404, detail=f"养护方案 {entry_id} 不存在或已归档")
    result = register_for_plan({
        "方案编号": entry.get("方案编号"),
        **(payload.values if payload else {}),
    })
    refreshed = service.get_entry(entry_id) if result.get("ok") else entry
    return ActionResult(ok=bool(result.get("ok")), message=str(result.get("message")),
                        entry=refreshed)


@router.get("/pothole/dispatches", response_model=dict)
def list_dispatch_records(
    batch: str | None = Query(default=None),
    shift: str | None = Query(default=None),
    plan: str | None = Query(default=None),
    pothole: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    items, total = list_dispatches(
        batch=batch, shift=shift, plan_code=plan, pothole=pothole, page=page, size=size)
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/repair/{entry_id}/receipts", response_model=dict)
def repair_receipts(entry_id: int) -> dict[str, Any]:
    service = service_for("repair")
    entry = service.get_entry(entry_id) if service else None
    if entry is None:
        raise HTTPException(status_code=404, detail=f"养护方案 {entry_id} 不存在或已归档")
    return receipts_for(entry)
