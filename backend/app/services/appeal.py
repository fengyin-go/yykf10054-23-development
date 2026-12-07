"""标注申诉领域服务：复核与恢复资格的状态流转，规则集中在 dispute 领域模块。"""
from __future__ import annotations

from typing import Any

from app.services import dispute
from app.services.base import BaseModuleService
from app.store import store


class AppealService(BaseModuleService):
    MODULE = "appeal"
    ENTITY = "申诉"
    OPERATION_TERM = "申诉复核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "申诉编号", "样本编号", "争议标签", "候选模型", "申诉人",
        "证据说明", "复核人", "复核结论", "关联凭据", "关联试诊", "提交时间",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["待复核", "复核中", "已驳回", "已成立", "已恢复"]
    # 申诉动作不走基类的固定目标映射，全部由 run_action 按领域状态机分派。
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        options: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        normalized = action.strip()
        kind = dispute.ACTION_ALIASES.get(normalized)
        opts = dict(options or {})
        if kind == "start_review":
            opts["_kind"] = "start_review"
            with store.transaction("appeal"):
                return dispute.review_appeal(entry_id, opts, remark)
        if kind == "review":
            opts["_kind"] = "review"
            # 兼容把复核结论放在 remark 的调用写法（如 {action:"复核", remark:"驳回"}）。
            if not opts.get("decision") and remark and remark.strip() in dispute.DECISION_ALIASES:
                opts["decision"] = remark.strip()
                remark = None
            with store.transaction("appeal"):
                return dispute.review_appeal(entry_id, opts, remark)
        if kind == "restore":
            with store.transaction("appeal", "credential", "model", "training"):
                return dispute.restore_appeal(entry_id, opts, remark)
        return None, f"动作「{normalized}」不属于申诉可执行范围（支持：开始复核、复核、恢复资格）"

    def file_appeal(
        self, sample_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """申诉服务视角的发起入口：内部仍由训练样本的争议流转统一编排。"""
        with store.transaction("training", "appeal", "credential", "model", "trial"):
            return dispute.file_appeal(sample_id, options, remark)

    create_appeal = file_appeal

    def start_review(
        self, appeal_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        opts = dict(options or {})
        opts["_kind"] = "start_review"
        with store.transaction("appeal"):
            return dispute.review_appeal(appeal_id, opts, remark)

    def review(
        self, appeal_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        opts = dict(options or {})
        opts["_kind"] = "review"
        with store.transaction("appeal"):
            return dispute.review_appeal(appeal_id, opts, remark)

    def restore(
        self, appeal_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction("appeal", "credential", "model", "training"):
            return dispute.restore_appeal(appeal_id, options, remark)
