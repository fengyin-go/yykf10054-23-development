"""标注申诉 / 暂停试诊凭据 / 候选试诊的专用流转接口。

通用资源动作接口 ``POST /api/{module}/{id}/actions`` 已能驱动同一套状态机，
这里补充按业务名词命名的只读查询与直达动作，方便训练样本页和验收脚本调用。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import SERVICES
from app.services import dispute

router = APIRouter(prefix="/api", tags=["申诉试诊流转"])


class AppealFileBody(BaseModel):
    # 既支持扁平字段，也支持把参数放在 values 里（与通用动作载荷一致）。
    candidate_model_id: int | None = None
    model_id: int | None = None
    模型编号: str | None = None
    候选模型: str | None = None
    evidence: str | None = None
    证据说明: str | None = None
    engineer: str | None = None
    申诉人: str | None = None
    trial_id: int | None = None
    trial_no: str | None = None
    reviewer: str | None = None
    复核人: str | None = None
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)

    def options(self) -> dict[str, Any]:
        merged = dict(self.values)
        for key in (
            "candidate_model_id", "model_id", "模型编号", "候选模型",
            "evidence", "证据说明", "engineer", "申诉人",
            "trial_id", "trial_no", "reviewer", "复核人",
        ):
            value = getattr(self, key)
            if value not in (None, ""):
                merged.setdefault(key, value)
        if self.remark and not merged.get("remark"):
            merged["remark"] = self.remark
        return merged


class ReviewBody(BaseModel):
    decision: str | None = None
    结论: str | None = None
    reviewer: str | None = None
    复核人: str | None = None
    opinion: str | None = None
    复核意见: str | None = None
    correct_label: str | None = None
    复核更正标签: str | None = None
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)

    def options(self) -> dict[str, Any]:
        merged = dict(self.values)
        for key in (
            "decision", "结论", "reviewer", "复核人", "opinion",
            "复核意见", "correct_label", "复核更正标签",
        ):
            value = getattr(self, key)
            if value not in (None, ""):
                merged.setdefault(key, value)
        if self.remark:
            merged.setdefault("remark", self.remark)
        return merged


class TrialBody(BaseModel):
    training_sample_id: int | None = None
    sample_id: int | None = None
    样本编号: str | None = None
    label: str | None = None
    试诊标签: str | None = None
    engineer: str | None = None
    发起人: str | None = None
    trial_no: str | None = None
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)

    def options(self) -> dict[str, Any]:
        merged = dict(self.values)
        for key in (
            "training_sample_id", "sample_id", "样本编号", "label",
            "试诊标签", "engineer", "发起人", "trial_no",
        ):
            value = getattr(self, key)
            if value not in (None, ""):
                merged.setdefault(key, value)
        if self.remark:
            merged.setdefault("remark", self.remark)
        return merged


def _training_service():
    return SERVICES["training"]


def _appeal_service():
    return SERVICES["appeal"]


def _model_service():
    return SERVICES["model"]


@router.get("/training/{sample_id}/appeals")
def list_sample_appeals(sample_id: int) -> dict[str, Any]:
    """训练样本页：读取该样本的全部申诉（含争议标签、原文快照、凭据与试诊关联）。"""
    service = _training_service()
    sample = service.get_entry(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail=f"样本 {sample_id} 不存在或已归档")
    appeals = service.appeals_of(sample_id)
    credential_rows = [
        c for c in SERVICES["credential"].list_entries(page=1, size=200)[0]
        if str(c.get("样本ID")) == str(sample_id)
    ]
    return {
        "sample": sample,
        "items": appeals,
        "total": len(appeals),
        "credentials": credential_rows,
    }


@router.post("/training/{sample_id}/appeals", response_model=ActionResult)
def file_sample_appeal(sample_id: int, body: AppealFileBody) -> ActionResult:
    entry, message = _training_service().file_appeal(sample_id, body.options(), body.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/appeal/{appeal_id}/review", response_model=ActionResult)
def review_appeal(appeal_id: int, body: ReviewBody) -> ActionResult:
    entry, message = _appeal_service().review(appeal_id, body.options(), body.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/appeal/{appeal_id}/restore", response_model=ActionResult)
def restore_appeal(appeal_id: int, body: ReviewBody | None = None) -> ActionResult:
    options = body.options() if body is not None else {}
    remark = body.remark if body is not None else None
    entry, message = _appeal_service().restore(appeal_id, options, remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/model/{model_id}/eligibility")
def model_trial_eligibility(model_id: int) -> dict[str, Any]:
    """诊断模型用候选模型的暂停试诊凭据检查试诊资格。"""
    result = _model_service().trial_eligibility(model_id)
    if not result.get("found"):
        raise HTTPException(status_code=404, detail=f"模型 {model_id} 不存在或已归档")
    return result


@router.post("/model/{model_id}/trials", response_model=ActionResult)
def start_model_trial(model_id: int, body: TrialBody) -> ActionResult:
    entry, message = _model_service().start_trial(model_id, body.options(), body.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/trial/{trial_id}/appeal")
def trial_appeal_trace(trial_id: int) -> dict[str, Any]:
    """从实际模型结果的详情定位这项申诉与暂停凭据。"""
    trace = dispute.appeal_trace(trial_id)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"试诊记录 {trial_id} 不存在或已归档")
    return trace
