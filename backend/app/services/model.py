"""诊断模型领域服务：通用确认流转之外，承担候选模型试诊资格校验与发起试诊。"""
from __future__ import annotations

from typing import Any

from app.services import dispute
from app.services.base import BaseModuleService
from app.store import store


class ModelService(BaseModuleService):
    MODULE = "model"
    ENTITY = "模型"
    OPERATION_TERM = "模型确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "模型版本", "训练日期", "准确率值", "部署状态", "负责人", "附注",
        "模型编号", "模型角色", "接单状态", "暂停凭据",
    ]
    REQUIRED_FIELDS = ["模型版本", "训练日期", "准确率值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"模型确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(
        self,
        entry_id: int,
        action: str,
        options: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if dispute.ACTION_ALIASES.get(action.strip()) == "trial":
            with store.transaction("model", "trial", "training", "appeal", "credential"):
                return dispute.start_trial(entry_id, options, remark)
        return super().run_action(entry_id, action)

    def trial_eligibility(self, model_id: int) -> dict[str, Any]:
        """诊断模型用候选模型的暂停试诊凭据检查试诊资格。"""
        return dispute.check_trial_eligibility(model_id)

    def start_trial(
        self, model_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction("model", "trial", "training", "appeal", "credential"):
            return dispute.start_trial(model_id, options, remark)
