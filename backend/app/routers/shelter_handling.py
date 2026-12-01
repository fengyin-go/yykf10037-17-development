"""避难场所办理路由：准备依据联、家庭接纳、资格核对、班次办理页。

路由只做参数解析和错误包装，状态判断都在 app/services/shelter_handling.py。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import shelter_handling as handling
from app.services.shelter import ShelterService
from app.store import store

router = APIRouter(prefix="/api/shelter-handling", tags=["避难场所办理"])
_shelter_service = ShelterService()


class BasisPayload(BaseModel):
    warning_id: int | None = None
    warning_no: str | None = None
    basis: str = ""
    operator: str = ""
    shift_id: int | None = None


class AdmissionPayload(BaseModel):
    family: str
    people: int = 1
    slip_no: str | None = None
    warning_id: int | None = None
    operator: str = ""


class AdmissionStatusPayload(BaseModel):
    status: str


class EligibilityPayload(BaseModel):
    shelter_ids: list[int] = Field(default_factory=list)


def _require_shelter(shelter_id: int) -> None:
    if store.find("shelter", shelter_id) is None:
        raise HTTPException(status_code=404, detail=f"场所 {shelter_id} 不存在或已归档")


@router.get("/shifts")
def list_shifts() -> dict[str, Any]:
    return {"items": store.aux_rows("shifts")}


@router.get("/warning-facts")
def list_warning_facts(
    warning_id: int | None = None, shelter_id: int | None = None
) -> dict[str, Any]:
    """预警发布持续给出的已生效 / 解除事实。"""
    return {"items": handling.facts_view(warning_id, shelter_id)}


@router.get("/shelters/{shelter_id}/view")
def shelter_view(shelter_id: int, shift_id: int | None = None) -> dict[str, Any]:
    """场所办理页：指定班次时读该班快照，默认本班实时数据。"""
    _require_shelter(shelter_id)
    result = handling.handling_view(shelter_id, shift_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/shelters/{shelter_id}/eligibility")
def shelter_eligibility(shelter_id: int) -> dict[str, Any]:
    _require_shelter(shelter_id)
    result = handling.eligibility(shelter_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/shelters/{shelter_id}/basis")
def list_basis(shelter_id: int) -> dict[str, Any]:
    _require_shelter(shelter_id)
    return {"items": _shelter_service.list_basis(shelter_id)}


@router.post("/shelters/{shelter_id}/basis")
def create_basis(shelter_id: int, payload: BasisPayload) -> dict[str, Any]:
    """值班员登记准备依据，生成准备依据联。"""
    _require_shelter(shelter_id)
    slip, message = _shelter_service.register_basis(
        shelter_id,
        warning_id=payload.warning_id,
        warning_no=payload.warning_no,
        basis=payload.basis,
        operator=payload.operator,
        shift_id=payload.shift_id,
    )
    return {"ok": slip is not None, "message": message, "slip": slip}


@router.get("/shelters/{shelter_id}/admissions")
def list_admissions(shelter_id: int) -> dict[str, Any]:
    _require_shelter(shelter_id)
    return {"items": handling.list_admissions(shelter_id)}


@router.post("/shelters/{shelter_id}/admissions")
def create_admission(shelter_id: int, payload: AdmissionPayload) -> dict[str, Any]:
    """按依据联办理一家人进门登记。"""
    _require_shelter(shelter_id)
    row, message = handling.register_admission(
        shelter_id,
        family=payload.family,
        people=payload.people,
        slip_no=payload.slip_no,
        warning_id=payload.warning_id,
        operator=payload.operator,
    )
    return {"ok": row is not None, "message": message, "admission": row}


@router.post("/shelters/{shelter_id}/admissions/{admission_id}")
def update_admission(
    shelter_id: int, admission_id: int, payload: AdmissionStatusPayload
) -> dict[str, Any]:
    _require_shelter(shelter_id)
    row, message = handling.update_admission_status(shelter_id, admission_id, payload.status)
    return {"ok": row is not None, "message": message, "admission": row}


@router.post("/close-check")
def close_check(payload: EligibilityPayload) -> dict[str, Any]:
    """批量核对关场和收人资格：仍有一份有效预警或仍在接收的家庭就不能关。"""
    results = [handling.eligibility(shelter_id) for shelter_id in payload.shelter_ids]
    return {
        "items": results,
        "全部可关闭": all(item.get("可关闭") for item in results) if results else True,
    }


@router.post("/shifts/{shift_id}/snapshot")
def capture_snapshot(shift_id: int) -> dict[str, Any]:
    """交班时固化场所状态与纳入的预警编号，供下个班核对。"""
    result = handling.capture_shift_snapshot(shift_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return {"ok": True, **result}
