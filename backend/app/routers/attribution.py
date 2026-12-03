"""归因业务联接口：预测详情领用、材料下载、补领和送审共用同一套归属核验。

预测详情与预测 CSV 仍由通用资源路由提供，本路由只在新对象上承载
“业务联—预测—材料”的对应关系，避免改动旧接口的请求和响应字段。
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.services import SERVICES
from app.services.attribution import AttributionService, material_csv
from app.store import store

router = APIRouter(prefix="/api", tags=["归因业务联"])


def attribution() -> AttributionService:
    service = SERVICES["attribution"]
    assert isinstance(service, AttributionService)
    return service


def _claim_payload(
    prediction_id: int,
    payload: dict[str, Any] | None = None,
    *,
    reviewer: str | None = None,
    remark: str | None = None,
    case_no: str | None = None,
    model_version: str | None = None,
) -> dict[str, Any]:
    values = payload or {}
    result = attribution().claim(
        prediction_id,
        reviewer=reviewer or str(values.get("复核人员") or values.get("reviewer") or ""),
        remark=remark or str(values.get("附注") or values.get("remark") or ""),
        case_no=case_no or values.get("案例编号") or values.get("case_no"),
        model_version=model_version or values.get("模型版本") or values.get("model_version"),
    )
    return result


def _list_slips() -> list[dict[str, Any]]:
    slips, _total = attribution().list_entries(page=1, size=1_000_000)
    return slips


# ----------------------------------------------------------------------
# 领用：从预测详情取得业务联
# ----------------------------------------------------------------------
@router.post("/prediction/{prediction_id}/claim")
def claim_prediction(
    prediction_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """复核员从预测详情领用案件，业务联冻结当时的模型版本与原类别。"""
    return _claim_payload(prediction_id, payload)


@router.post("/prediction/{prediction_id}/attribution-claim")
def claim_prediction_alias(
    prediction_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return _claim_payload(prediction_id, payload)


@router.get("/attribution/claims")
def list_claims() -> dict[str, Any]:
    slips = _list_slips()
    return {"items": slips, "claims": slips, "total": len(slips)}


@router.post("/attribution/claim")
def claim_by_body(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    raw = (
        payload.get("预测记录编号") or payload.get("prediction_id")
        or payload.get("预测编号") or payload.get("reference")
    )
    if raw is None or not str(raw).strip():
        raise HTTPException(status_code=422, detail="缺少可核验的预测记录编号")
    text = str(raw).strip()
    if text.isdigit():
        return _claim_payload(int(text), payload)
    # 非数字编号按登记编号 / 案例编号查找，找不到时登记待补依据。
    return attribution().claim_reference(
        text,
        reviewer=str(payload.get("复核人员") or payload.get("reviewer") or ""),
        remark=str(payload.get("附注") or payload.get("remark") or ""),
        case_no=payload.get("案例编号"),
        model_version=payload.get("模型版本"),
        prediction_category=payload.get("原类别"),
    )


@router.get("/attribution/{slip_id}/candidates")
def slip_candidates(slip_id: int) -> dict[str, Any]:
    slip = attribution().get_raw(slip_id)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"归因业务联 {slip_id} 不存在")
    prediction = None
    original_id = slip.get("_original_prediction") or slip.get("_prediction_id")
    if original_id:
        prediction = store.find("prediction", int(original_id))
    candidates = attribution().candidates(prediction, slip) if prediction else []
    return {
        "业务联编号": slip.get("业务联编号"),
        "预测记录编号": slip.get("预测记录编号"),
        "candidates": candidates,
        "items": candidates,
    }


# ----------------------------------------------------------------------
# 材料下载、受理、恢复
# ----------------------------------------------------------------------
def _slip_or_404(slip_id: int) -> dict[str, Any]:
    slip = attribution().get_raw(slip_id)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"归因业务联 {slip_id} 不存在")
    return slip


def _material_response(slip: dict[str, Any]) -> StreamingResponse:
    original, later = attribution().material_rows(slip)
    rows = original + later
    return StreamingResponse(
        iter([material_csv(rows)]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{slip.get("业务联编号") or "attribution"}.csv"'
            ),
            # 头字段只能放 ASCII；中文原类别按 UTF-8 百分号编码，保持可核对。
            "X-Material-No": quote(str(slip.get("材料编号") or "")),
            "X-Original-Prediction": quote(str(slip.get("预测记录编号") or "")),
            "X-Original-Version": quote(str(slip.get("模型版本") or "")),
            "X-Original-Category": quote(str(slip.get("原类别") or "")),
            "X-Original-Category-Encoding": "utf-8-percent",
        },
    )


@router.get("/attribution/{slip_id}/material")
def download_material(slip_id: int) -> StreamingResponse:
    return _material_response(_slip_or_404(slip_id))


@router.get("/attribution/{slip_id}/materials")
def download_materials(slip_id: int) -> StreamingResponse:
    return _material_response(_slip_or_404(slip_id))


@router.get("/attribution/{slip_id}/download")
def download_material_alias(slip_id: int) -> StreamingResponse:
    return _material_response(_slip_or_404(slip_id))


@router.get("/attribution/materials/{material_no}")
def download_material_by_no(
    material_no: str,
    resume: bool = Query(default=False),
) -> StreamingResponse:
    slip = attribution().find_material_slip(material_no)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"材料 {material_no} 不存在")
    return _material_response(slip)


@router.post("/attribution/{slip_id}/material/accept")
def accept_material(slip_id: int) -> dict[str, Any]:
    return attribution().accept_material(slip_id)


@router.post("/attribution/{slip_id}/accept")
def accept_material_alias(slip_id: int) -> dict[str, Any]:
    return attribution().accept_material(slip_id)


@router.post("/attribution/materials/{material_no}/accept")
def accept_material_by_no(material_no: str) -> dict[str, Any]:
    slip = attribution().find_material_slip(material_no)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"材料 {material_no} 不存在")
    return attribution().accept_material(int(slip.get("id")))


@router.get("/attribution/materials/{material_no}/resume")
def resume_material(
    material_no: str,
    token: str | None = Query(default=None),
    resume: bool = Query(default=True),
) -> StreamingResponse:
    slip = attribution().find_material_slip(material_no)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"材料 {material_no} 不存在")
    attribution().material_for_resume(slip, "已恢复")
    full = attribution().find_material_slip(material_no)
    return _material_response(full or slip)


@router.get("/attribution/{slip_id}/material/resume")
def resume_material_by_slip(slip_id: int) -> StreamingResponse:
    slip = _slip_or_404(slip_id)
    attribution().material_for_resume(slip, "已恢复")
    full = attribution().find_material_slip(str(slip.get("材料编号") or ""))
    return _material_response(full or slip)


# ----------------------------------------------------------------------
# 补领与送审
# ----------------------------------------------------------------------
@router.post("/attribution/{slip_id}/supplement")
def supplement_material(
    slip_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    result = attribution().supplement_claim(
        slip_id,
        payload.get("预测记录编号") or payload.get("prediction_id")
        or payload.get("预测编号") or "",
        remark=str(payload.get("附注") or payload.get("remark") or ""),
    )
    entry = result.get("entry") or {}
    result["补领材料编号"] = str(entry.get("材料编号") or "")
    return result


@router.post("/attribution/{slip_id}/supplemental-claim")
def supplement_material_alias(
    slip_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return supplement_material(slip_id, payload)


@router.post("/attribution/{slip_id}/pending-basis")
def pending_basis(
    slip_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    entry, message = attribution().register_pending_basis(
        slip_id,
        str(payload.get("待补依据") or payload.get("basis") or payload.get("remark") or ""),
    )
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.post("/attribution/{slip_id}/basis")
def pending_basis_alias(
    slip_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return pending_basis(slip_id, payload)


@router.post("/prediction/{reference}/submit")
def submit_prediction(
    reference: str,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """用统一归因业务联办理送审；未取得资格的预测不能确认。

    reference 可以是预测记录编号、登记编号或业务联所在的案例编号。
    """
    text = reference.strip()
    if not text.isdigit():
        entry, message = attribution().submit_by_case(text)
        if entry is None:
            return {"ok": False, "message": message, "entry": None}
        return {"ok": True, "message": message, "entry": entry}
    qualified, slip, reason = attribution().is_qualified(int(text))
    if not qualified:
        return {"ok": False, "message": reason, "entry": slip}
    entry, message = attribution().run_action(int(slip.get("id")), "办结送审")
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.post("/prediction/{reference}/review-submit")
def submit_prediction_alias(
    reference: str,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return submit_prediction(reference, payload)


@router.post("/attribution/submit")
def submit_by_slip(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    raw = (
        payload.get("业务联编号") or payload.get("案例编号")
        or payload.get("预测记录编号") or payload.get("reference")
    )
    if raw is None or not str(raw).strip():
        raise HTTPException(status_code=422, detail="缺少业务联编号或案例编号")
    entry, message = attribution().submit_by_case(str(raw).strip())
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.post("/prediction/{prediction_id}/qualification")
def check_qualification(
    prediction_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    qualified, slip, reason = attribution().is_qualified(prediction_id)
    return {
        "ok": qualified,
        "qualified": qualified,
        "message": reason or f"已取得业务联 {slip.get('业务联编号')} 的送审资格",
        "entry": slip,
    }
