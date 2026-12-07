"""训练样本领域服务：通用字段/状态骨架复用基类，申诉与资格恢复走争议流转。"""
from __future__ import annotations

from typing import Any

from app.services import dispute
from app.services.base import BaseModuleService
from app.store import store


class TrainingService(BaseModuleService):
    MODULE = "training"
    ENTITY = "样本"
    OPERATION_TERM = "样本确认"
    ACTION_HOLD = None
    # 末尾追加申诉流转保留字段：样本原文、争议标签、样本资格。
    LIST_FIELDS = [
        "样本编号", "故障现象", "标注类型", "标注人员", "负责人", "附注",
        "样本原文", "争议标签", "样本资格",
    ]
    REQUIRED_FIELDS = ["样本编号", "故障现象", "标注类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"样本确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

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
        if kind == "file":
            with store.transaction("training", "appeal", "credential", "model", "trial"):
                return dispute.file_appeal(entry_id, opts, remark)
        if kind == "restore":
            with store.transaction("training", "appeal", "credential", "model"):
                return dispute.restore_sample_eligibility(entry_id, opts, remark)
        if kind in ("review", "start_review"):
            # 训练样本页也可以直接复核该样本下的申诉：指定 appeal_id/申诉编号，
            # 否则取该样本最近一笔未恢复的申诉。
            target_id = opts.get("appeal_id") or opts.get("appealId") or opts.get("申诉ID")
            appeal_no = opts.get("appeal_no") or opts.get("申诉编号")
            with store.transaction("training", "appeal"):
                target = None
                if target_id not in (None, ""):
                    target = store.find("appeal", int(target_id))
                elif appeal_no:
                    target = next(
                        (a for a in store.rows("appeal") if a.get("申诉编号") == str(appeal_no)),
                        None,
                    )
                else:
                    sample = store.find("training", entry_id)
                    candidates = [
                        a for a in store.rows("appeal")
                        if sample is not None
                        and (str(a.get("样本ID")) == str(entry_id)
                             or a.get("样本编号") == sample.get("样本编号"))
                        and a.get("status") != dispute.APPEAL_RESTORED
                    ]
                    if candidates:
                        target = max(candidates, key=lambda a: int(a.get("id", 0)))
                if target is None:
                    return None, f"样本 {entry_id} 下没有可复核的申诉，请先发起申诉或指定 appeal_id"
                if kind == "start_review":
                    opts["_kind"] = "start_review"
                else:
                    opts["_kind"] = "review"
                return dispute.review_appeal(target["id"], opts, remark)
        return super().run_action(entry_id, action)

    # ---- 供专用申诉路由调用的显式入口 ----
    def file_appeal(
        self, sample_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction("training", "appeal", "credential", "model", "trial"):
            return dispute.file_appeal(sample_id, options, remark)

    def restore_eligibility(
        self, sample_id: int, options: dict[str, Any] | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction("training", "appeal", "credential", "model"):
            return dispute.restore_sample_eligibility(sample_id, options, remark)

    def appeals_of(self, sample_id: int) -> list[dict[str, Any]]:
        sample = self.get_entry(sample_id)
        if sample is None:
            return []
        return [
            appeal
            for appeal in store.rows("appeal")
            if str(appeal.get("样本ID")) == str(sample_id)
            or appeal.get("样本编号") == sample.get("样本编号")
        ]
