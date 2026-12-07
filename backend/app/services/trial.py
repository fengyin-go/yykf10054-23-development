"""试诊记录模块：候选模型的实际试诊结果，详情中回写申诉/凭据编号用于反查。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class TrialService(BaseModuleService):
    MODULE = "trial"
    ENTITY = "试诊记录"
    OPERATION_TERM = "试诊结果核验"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "试诊编号", "候选模型", "样本编号", "试诊标签", "诊断结果",
        "置信度", "试诊状态", "发起人", "申诉编号", "凭据编号", "创建时间",
    ]
    REQUIRED_FIELDS = ["试诊编号", "候选模型", "样本编号"]
    STATUS_ORDER = ["已开启", "已完成", "已取消"]
    ACTION_RULES = {"试诊结果核验": "已完成", "取消试诊": "已取消"}
    NEGATIVE_ACTIONS = ["取消试诊"]
