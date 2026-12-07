"""暂停试诊凭据模块：每张凭据对应一次标注争议，是候选试诊资格的唯一闸门。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CredentialService(BaseModuleService):
    MODULE = "credential"
    ENTITY = "试诊凭据"
    OPERATION_TERM = "凭据核验"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "凭据编号", "候选模型", "样本编号", "争议标签",
        "暂停原因", "创建时间", "解除时间", "解除动作",
    ]
    REQUIRED_FIELDS = ["凭据编号"]
    STATUS_ORDER = ["暂停中", "已解除"]
    ACTION_RULES = {"凭据核验": "已解除"}
    NEGATIVE_ACTIONS: list[str] = []
