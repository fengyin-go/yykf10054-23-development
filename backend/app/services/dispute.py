"""标注申诉流转领域逻辑。

业务链路（验收场景的唯一事实来源）：

训练样本（争议标签 + 样本原文永久保留）
  └─ 算法员对已提交标注发起「发起申诉」
       ├─ 快照争议标签 / 样本原文到申诉与暂停凭据
       ├─ 为关联的【候选模型】生成一张独立的「暂停试诊凭据」
       └─ 候选模型接单状态汇总为「暂停接单」
             ├─ 有待办（暂停中凭据）的候选不能新发起试诊
             └─ 试诊结果详情回写申诉/凭据编号，可从结果定位申诉
  └─ 复核（驳回 / 支持）后执行「恢复资格」
       └─ 只解除【本笔申诉】对应的那张凭据
            └─ 按候选模型剩余的暂停中凭据重新汇总接单状态：
               第二笔独立申诉未办结时，第一次恢复不会复活接单状态。

硬约束：申诉链路只读写候选模型，任何情况下都不修改值班模型。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from app.store import store

# 申诉生命周期状态
APPEAL_PENDING = "待复核"
APPEAL_REVIEWING = "复核中"
APPEAL_REJECTED = "已驳回"
APPEAL_UPHELD = "已成立"
APPEAL_RESTORED = "已恢复"
REVIEWED_STATUSES = {APPEAL_REJECTED, APPEAL_UPHELD}

CREDENTIAL_ACTIVE = "暂停中"
CREDENTIAL_RELEASED = "已解除"

MODEL_CANDIDATE = "候选模型"
MODEL_DUTY = "值班模型"
ORDER_OPEN = "可接单"
ORDER_SUSPENDED = "暂停接单"
ORDER_DUTY = "接单中"

SAMPLE_NORMAL = "正常"
SAMPLE_DISPUTED = "争议中"
SAMPLE_RESTORED = "资格已恢复"

DECISION_ALIASES = {
    "驳回": APPEAL_REJECTED,
    "驳回申诉": APPEAL_REJECTED,
    "拒绝": APPEAL_REJECTED,
    "reject": APPEAL_REJECTED,
    "rejected": APPEAL_REJECTED,
    "不支持": APPEAL_REJECTED,
    "维持原标注": APPEAL_REJECTED,
    "支持": APPEAL_UPHELD,
    "支持申诉": APPEAL_UPHELD,
    "成立": APPEAL_UPHELD,
    "申诉成立": APPEAL_UPHELD,
    "通过": APPEAL_UPHELD,
    "核准": APPEAL_UPHELD,
    "uphold": APPEAL_UPHELD,
    "upheld": APPEAL_UPHELD,
    "approve": APPEAL_UPHELD,
}

ACTION_ALIASES = {
    "发起申诉": "file",
    "标注申诉": "file",
    "申诉": "file",
    "提交申诉": "file",
    "开始复核": "start_review",
    "受理复核": "start_review",
    "复核": "review",
    "复核申诉": "review",
    "申诉复核": "review",
    "裁定": "review",
    "恢复资格": "restore",
    "资格恢复": "restore",
    "恢复": "restore",
    "解除暂停": "restore",
    "发起试诊": "trial",
    "开启试诊": "trial",
    "试诊": "trial",
    "新试诊": "trial",
}


def today() -> str:
    return date.today().isoformat()


def next_code(rows: list[dict[str, Any]], prefix: str, field: str) -> str:
    """按指定编号字段的现有 ``PREFIX-0001`` 取最大序号 +1，避免与种子编号冲突。

    不能在整行里“任意找一个编号字段”：试诊/凭据行上也带有 ``申诉编号`` 等跨模块引用。
    """
    biggest = 0
    pattern = re.compile(r"(\d+)\s*$")
    for row in rows:
        code = str(row.get(field) or "")
        if code.startswith(prefix):
            match = pattern.search(code)
            if match:
                biggest = max(biggest, int(match.group(1)))
    return f"{prefix}-{biggest + 1:04d}"


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0) or 0) for row in rows), default=0) + 1


def _as_text(value: Any) -> str:
    return str(value or "").strip()


def find_sample(ref: Any) -> dict[str, Any] | None:
    """按 id / 样本编号定位训练样本。"""
    if ref in (None, ""):
        return None
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        row = store.find("training", int(ref))
        if row:
            return row
    text = str(ref).strip()
    return next(
        (row for row in store.rows("training") if row.get("样本编号") == text),
        None,
    )


def find_model(ref: Any) -> dict[str, Any] | None:
    """按 id / 模型编号 / 模型版本定位模型。"""
    if ref in (None, ""):
        return None
    if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
        row = store.find("model", int(ref))
        if row:
            return row
    text = str(ref).strip()
    return next(
        (
            row
            for row in store.rows("model")
            if row.get("模型编号") == text or row.get("模型版本") == text
        ),
        None,
    )


def model_role(model: dict[str, Any]) -> str:
    role = _as_text(model.get("模型角色"))
    if role:
        return role
    if "值班" in _as_text(model.get("部署状态")):
        return MODEL_DUTY
    return MODEL_CANDIDATE


def active_credentials(
    *, model_id: Any = None, sample_id: Any = None
) -> list[dict[str, Any]]:
    result = []
    for cred in store.rows("credential"):
        if cred.get("status") != CREDENTIAL_ACTIVE and cred.get("状态") != CREDENTIAL_ACTIVE:
            continue
        if model_id is not None and str(cred.get("模型ID")) != str(model_id):
            continue
        if sample_id is not None and str(cred.get("样本ID")) != str(sample_id):
            continue
        result.append(cred)
    return result


def recompute_model_status(model_id: Any) -> dict[str, Any] | None:
    """按该候选模型剩余的暂停中凭据汇总接单状态；值班模型绝不改写。"""
    model = store.find("model", int(model_id)) if str(model_id).isdigit() else find_model(model_id)
    if model is None:
        return None
    if model_role(model) == MODEL_DUTY:
        # 值班模型保持值班状态，申诉恢复也不允许改动它。
        model["接单状态"] = ORDER_DUTY
        return model
    active = active_credentials(model_id=model["id"])
    model["接单状态"] = ORDER_SUSPENDED if active else ORDER_OPEN
    model["暂停凭据"] = "、".join(str(c.get("凭据编号")) for c in active)
    model["abnormal"] = bool(active)
    return model


def recompute_sample_qualification(sample_id: Any) -> dict[str, Any] | None:
    sample = store.find("training", int(sample_id)) if str(sample_id).isdigit() else find_sample(sample_id)
    if sample is None:
        return None
    active = active_credentials(sample_id=sample["id"])
    sample["样本资格"] = SAMPLE_DISPUTED if active else SAMPLE_RESTORED
    sample["abnormal"] = bool(active)
    return sample


def check_trial_eligibility(model_id: Any) -> dict[str, Any]:
    """诊断模型用候选模型的暂停试诊凭据检查试诊资格。"""
    model = find_model(model_id)
    if model is None:
        return {"found": False, "eligible": False, "model_id": model_id}
    active = active_credentials(model_id=model["id"])
    appeals = []
    for cred in active:
        appeal = store.find("appeal", int(cred["申诉ID"])) if cred.get("申诉ID") is not None else None
        appeals.append(
            {
                "申诉编号": cred.get("申诉编号"),
                "凭据编号": cred.get("凭据编号"),
                "争议标签": cred.get("争议标签"),
                "申诉人": (appeal or {}).get("申诉人", ""),
                "申诉状态": (appeal or {}).get("status", ""),
            }
        )
    is_duty = model_role(model) == MODEL_DUTY
    eligible = not active and not is_duty
    reasons: list[str] = []
    if is_duty:
        reasons.append("值班模型不参与候选试诊")
    if active:
        nos = "、".join(str(c.get("凭据编号")) for c in active)
        appeal_nos = "、".join(str(c.get("申诉编号")) for c in active)
        reasons.append(f"存在待办申诉 {appeal_nos}，暂停试诊凭据 {nos} 尚未解除")
    return {
        "found": True,
        "eligible": eligible,
        "model_id": model["id"],
        "模型编号": model.get("模型编号", ""),
        "模型版本": model.get("模型版本", ""),
        "模型角色": model_role(model),
        "接单状态": model.get("接单状态", ""),
        "active_credentials": [
            {
                "凭据编号": c.get("凭据编号"),
                "申诉编号": c.get("申诉编号"),
                "争议标签": c.get("争议标签"),
                "暂停原因": c.get("暂停原因"),
                "创建时间": c.get("创建时间"),
            }
            for c in active
        ],
        "pending_appeals": appeals,
        "reasons": reasons,
        "message": "试诊资格正常" if eligible else "；".join(reasons),
    }


def _diagnose(label: str, original: str, model: dict[str, Any]) -> dict[str, Any]:
    """本地确定性分类：试诊以所用标注标签决定主结论，样本原文提供判断依据。"""
    rules = [
        (["啸叫", "高频尖叫", "尖叫", "howl"], "高频啸叫异常", 0.88,
         ["高频段持续啸叫", "频谱尖峰"]),
        (["轴承"], "轴承故障", 0.86, ["轴承标注", "轴承温度/特征频率异常"]),
        (["齿轮", "啮合", "点蚀"], "齿轮磨损/啮合故障", 0.84,
         ["周期冲击", "啮合频率边带"]),
        (["过热", "温度", "热像"], "过热异常", 0.80, ["温度偏高/热像异常"]),
        (["振动", "振幅", "频率"], "振动异常", 0.78, ["振动特征超限"]),
    ]

    def match_in(text: str) -> tuple[str, float, list[str]] | None:
        for keywords, result, conf, basis in rules:
            hits = [kw for kw in keywords if kw in text]
            if hits:
                return result, conf, basis
        return None

    # 1) 试诊使用的标注标签优先（“用轴承标注试诊”应得到轴承故障结论）。
    primary = match_in(label)
    if primary is not None:
        fault, confidence, basis = primary
    else:
        # 2) 标签没有可识别类别时，再由样本原文推断。
        primary = match_in(original)
        if primary is not None:
            fault, confidence, basis = primary
        else:
            fault, confidence, basis = "待人工研判", 0.6, ["依据训练标签与样本原文的本地规则匹配"]

    # 原文中命中的其他征象补充进判断依据（如啸叫样本里的轴承温度/频谱信号）。
    extra_basis = [
        b for keywords, _r, _c, basis in rules
        for b in basis
        if any(k in original for k in keywords) and b not in basis
    ]
    return {
        "fault": fault,
        "confidence": confidence,
        "basis": sorted(set(basis + extra_basis)),
        "model_version": model.get("模型版本", ""),
    }


def _trial_detail(trial: dict[str, Any]) -> dict[str, Any]:
    raw = trial.get("结果详情")
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(str(raw)) if raw else {}
    except (json.JSONDecodeError, TypeError):
        return {"raw": raw}


def _write_trial_detail(trial: dict[str, Any], detail: dict[str, Any]) -> None:
    trial["结果详情"] = json.dumps(detail, ensure_ascii=False)


def file_appeal(
    sample_id: int, options: dict[str, Any] | None = None, remark: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """对已提交标注发起申诉：快照保留争议标签/原文，并生成候选模型暂停凭据。"""
    options = options or {}
    sample = store.find("training", sample_id)
    if sample is None:
        return None, f"训练样本 {sample_id} 不存在或已归档"

    model_ref = (
        options.get("candidate_model_id")
        or options.get("model_id")
        or options.get("候选模型ID")
        or options.get("模型ID")
        or options.get("模型编号")
        or options.get("候选模型")
    )
    model = find_model(model_ref) if _as_text(model_ref) else None
    if model is None:
        return None, "发起标注申诉必须指定关联的候选模型（candidate_model_id / 模型编号）"
    if model_role(model) == MODEL_DUTY:
        return None, (
            f"「{model.get('模型版本')}」是值班模型，标注申诉只能关联候选模型的暂停试诊凭据，"
            "申诉不会改变值班模型"
        )

    evidence = _as_text(
        options.get("evidence")
        or options.get("证据说明")
        or options.get("证据")
        or options.get("opposing_evidence")
    )
    if not evidence:
        return None, "请填写申诉证据说明；两名工程师的相反证据需分别作为独立申诉留档"
    engineer = _as_text(
        options.get("engineer")
        or options.get("申诉人")
        or options.get("提交人")
        or options.get("标注人员")
    ) or "算法员"

    disputed_label = _as_text(options.get("争议标签") or sample.get("标注类型"))
    original_text = _as_text(options.get("样本原文") or sample.get("样本原文") or sample.get("故障现象"))
    if not disputed_label:
        return None, "样本缺少已提交的标注类型，无法发起标注申诉"

    appeals = store.rows("appeal")
    credentials = store.rows("credential")
    trials = store.rows("trial")

    appeal_id = next_id(appeals)
    credential_id = next_id(credentials)
    appeal_no = _as_text(options.get("申诉编号")) or next_code(appeals, "APPEAL", "申诉编号")
    credential_no = next_code(credentials, "CRED", "凭据编号")
    submitted_at = today()

    appeal = {
        "id": appeal_id,
        "status": APPEAL_PENDING,
        "pending": True,
        "abnormal": True,
        "申诉编号": appeal_no,
        "样本编号": sample.get("样本编号", ""),
        "样本ID": sample["id"],
        # 争议标签与样本原文只做快照保留，后续任何复核/恢复都不改写它们。
        "争议标签": disputed_label,
        "样本原文": original_text,
        "候选模型": model.get("模型版本", ""),
        "模型编号": model.get("模型编号", ""),
        "模型ID": model["id"],
        "申诉人": engineer,
        "证据说明": evidence,
        "复核人": _as_text(options.get("reviewer") or options.get("复核人")),
        "复核结论": "",
        "复核意见": _as_text(options.get("review_opinion") or options.get("复核意见")),
        "关联凭据": credential_no,
        "凭据ID": credential_id,
        "关联试诊": "",
        "试诊ID": None,
        "提交时间": submitted_at,
        "复核时间": "",
        "恢复时间": "",
        "备注": remark or _as_text(options.get("remark")),
    }
    appeals.append(appeal)

    credential = {
        "id": credential_id,
        "status": CREDENTIAL_ACTIVE,
        "pending": True,
        "abnormal": True,
        "凭据编号": credential_no,
        "模型ID": model["id"],
        "模型编号": model.get("模型编号", ""),
        "候选模型": model.get("模型版本", ""),
        "样本ID": sample["id"],
        "样本编号": sample.get("样本编号", ""),
        "争议标签": disputed_label,
        "样本原文": original_text,
        "申诉ID": appeal_id,
        "申诉编号": appeal_no,
        "暂停原因": (
            f"标注申诉 {appeal_no} 对争议标签「{disputed_label}」申请复核，"
            f"暂停候选模型 {model.get('模型版本')} 的新试诊凭据"
        ),
        "创建时间": submitted_at,
        "解除时间": "",
        "解除动作": "",
        "解除备注": "",
    }
    credentials.append(credential)

    # 样本侧保留争议标签/原文，并把样本资格流转为争议中；原标注字段不改写。
    sample["样本原文"] = original_text
    sample["争议标签"] = disputed_label
    sample["样本资格"] = SAMPLE_DISPUTED
    sample["abnormal"] = True
    linked_list = sample.setdefault("申诉编号列表", [])
    if appeal_no not in linked_list:
        linked_list.append(appeal_no)

    # 模型侧汇总暂停状态（只动候选模型）。
    recompute_model_status(model["id"])

    # 关联已存在的实际试诊结果：显式指定优先，否则自动关联同样本同候选最新未关联试诊。
    trial = None
    trial_ref = (
        options.get("trial_id")
        or options.get("trial_no")
        or options.get("试诊ID")
        or options.get("试诊编号")
    )
    if trial_ref:
        if isinstance(trial_ref, int) or str(trial_ref).isdigit():
            trial = store.find("trial", int(trial_ref))
        else:
            trial = next((t for t in trials if t.get("试诊编号") == str(trial_ref)), None)
    if trial is None:
        same_scene = [
            t
            for t in trials
            if str(t.get("模型ID")) == str(model["id"])
            and str(t.get("样本ID")) == str(sample["id"])
            and not t.get("申诉编号")
        ]
        if same_scene:
            trial = max(same_scene, key=lambda t: int(t.get("id", 0)))
    if trial is not None:
        trial["申诉编号"] = appeal_no
        trial["凭据编号"] = credential_no
        detail = _trial_detail(trial)
        detail.update(
            {
                "appeal_id": appeal_id,
                "appeal_no": appeal_no,
                "credential_no": credential_no,
                "disputed_label": disputed_label,
                "trace": f"由试诊结果详情可定位标注申诉 {appeal_no} 与暂停凭据 {credential_no}",
            }
        )
        _write_trial_detail(trial, detail)
        appeal["关联试诊"] = trial.get("试诊编号", "")
        appeal["试诊ID"] = trial.get("id")

    message = (
        f"已为样本 {sample.get('样本编号')} 的争议标签「{disputed_label}」发起申诉 {appeal_no}，"
        f"并关联候选模型「{model.get('模型版本')}」生成暂停试诊凭据 {credential_no}；"
        "该候选在本申诉恢复前不能新发起试诊，争议标签与样本原文已保留"
    )
    if trial is not None:
        message += f"，已回写试诊结果 {trial.get('试诊编号')} 的详情以定位本申诉"
    return sample, message


def review_appeal(
    appeal_id: int, options: dict[str, Any] | None = None, remark: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """复核申诉：开始复核，或录入复核结论（驳回 / 支持）。复核本身不解除凭据。"""
    options = options or {}
    appeal = store.find("appeal", appeal_id)
    if appeal is None:
        return None, f"标注申诉 {appeal_id} 不存在或已归档"

    action_kind = _as_text(options.get("_kind"))  # 由服务层按动作别名填入
    decision_raw = _as_text(
        options.get("decision")
        or options.get("结论")
        or options.get("复核结论")
        or options.get("result")
    )
    reviewer = _as_text(options.get("reviewer") or options.get("复核人"))
    opinion = _as_text(options.get("opinion") or options.get("复核意见") or remark)

    if action_kind == "start_review" or (not decision_raw and appeal.get("status") == APPEAL_PENDING and reviewer):
        if appeal.get("status") not in (APPEAL_PENDING, APPEAL_REVIEWING):
            return None, f"申诉 {appeal.get('申诉编号')} 当前为「{appeal.get('status')}」，不能再受理复核"
        appeal["status"] = APPEAL_REVIEWING
        appeal["pending"] = True
        if reviewer:
            appeal["复核人"] = reviewer
        if opinion:
            appeal["复核意见"] = opinion
        return appeal, f"申诉 {appeal.get('申诉编号')} 已进入复核中（复核人：{appeal.get('复核人') or '待指派'}）"

    if not decision_raw:
        return None, "复核需要给出结论 decision：驳回（维持原标注）或支持（申诉成立）"
    target = DECISION_ALIASES.get(decision_raw.casefold()) or DECISION_ALIASES.get(decision_raw)
    if target is None:
        return None, f"无法识别的复核结论「{decision_raw}」，请使用：驳回 / 支持"
    if appeal.get("status") not in (APPEAL_PENDING, APPEAL_REVIEWING):
        return None, (
            f"申诉 {appeal.get('申诉编号')} 已办结为「{appeal.get('status')}」，"
            "如需恢复资格请执行恢复操作"
        )

    appeal["status"] = target
    appeal["pending"] = True  # 凭据解除、资格恢复前仍算未闭环
    appeal["abnormal"] = True
    appeal["复核结论"] = target
    appeal["复核时间"] = today()
    if reviewer:
        appeal["复核人"] = reviewer
    if opinion:
        appeal["复核意见"] = opinion
    corrected = _as_text(options.get("correct_label") or options.get("复核更正标签"))
    if corrected:
        appeal["复核更正标签"] = corrected

    if target == APPEAL_REJECTED:
        message = (
            f"申诉 {appeal.get('申诉编号')} 复核结论为驳回，原争议标签「{appeal.get('争议标签')}」维持；"
            "请执行「恢复资格」解除本次争议对应的暂停凭据"
        )
    else:
        message = (
            f"申诉 {appeal.get('申诉编号')} 复核结论为支持（申诉成立），争议标签「{appeal.get('争议标签')}」"
            "与样本原文已留档；请执行「恢复资格」解除本次争议对应的暂停凭据"
        )
    return appeal, message


def restore_appeal(
    appeal_id: int, options: dict[str, Any] | None = None, remark: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """恢复资格：只解除这一笔申诉对应的暂停凭据，再按剩余凭据汇总接单状态。"""
    options = options or {}
    appeal = store.find("appeal", appeal_id)
    if appeal is None:
        return None, f"标注申诉 {appeal_id} 不存在或已归档"

    appeal_no = appeal.get("申诉编号", "")
    credential = next(
        (c for c in store.rows("credential") if c.get("申诉ID") == appeal["id"] or c.get("申诉编号") == appeal_no),
        None,
    )

    if appeal.get("status") == APPEAL_RESTORED or (
        credential is not None and credential.get("status") == CREDENTIAL_RELEASED
    ):
        return appeal, f"申诉 {appeal_no} 的恢复操作已完成，凭据 {appeal.get('关联凭据')} 此前已解除（幂等）"

    if appeal.get("status") not in REVIEWED_STATUSES:
        return None, (
            f"申诉 {appeal_no} 当前状态为「{appeal.get('status')}」，"
            "需先完成复核（驳回或支持）后才能执行恢复资格"
        )
    if credential is None:
        return None, f"申诉 {appeal_no} 缺少对应的暂停试诊凭据，无法恢复"

    # 关键边界：只解除本笔申诉这一张凭据，绝不批量解除同样本/同模型的其他独立申诉。
    credential["status"] = CREDENTIAL_RELEASED
    credential["pending"] = False
    credential["abnormal"] = False
    credential["解除时间"] = today()
    credential["解除动作"] = "恢复资格"
    credential["解除备注"] = remark or _as_text(options.get("remark")) or f"申诉 {appeal_no} 复核办结后恢复"

    appeal["status"] = APPEAL_RESTORED
    appeal["pending"] = False
    appeal["abnormal"] = False
    appeal["恢复时间"] = today()
    if remark:
        appeal["备注"] = f"{appeal.get('备注', '')} | 恢复说明：{remark}".strip(" |")

    model = recompute_model_status(appeal.get("模型ID"))
    sample = recompute_sample_qualification(appeal.get("样本ID"))
    remaining = active_credentials(model_id=appeal.get("模型ID"))

    credential_no = credential.get("凭据编号", "")
    if remaining:
        remaining_nos = "、".join(str(c.get("凭据编号")) for c in remaining)
        remaining_appeals = "、".join(str(c.get("申诉编号")) for c in remaining)
        message = (
            f"恢复操作仅解除申诉 {appeal_no} 这一次争议造成的暂停凭据 {credential_no}；"
            f"候选模型「{model.get('模型版本') if model else appeal.get('候选模型')}」仍有 "
            f"{len(remaining)} 笔未办结独立申诉（{remaining_appeals}，凭据 {remaining_nos}），"
            f"接单状态保持「{ORDER_SUSPENDED}」，不能新发起试诊"
        )
    else:
        message = (
            f"申诉 {appeal_no} 对应的暂停凭据 {credential_no} 已解除；"
            f"候选模型「{model.get('模型版本') if model else appeal.get('候选模型')}」已无未办结申诉，"
            f"接单状态恢复「{ORDER_OPEN}」，允许重新进入试诊；样本 {sample.get('样本编号') if sample else appeal.get('样本编号')} 资格恢复"
        )
    return appeal, message


def restore_sample_eligibility(
    sample_id: int, options: dict[str, Any] | None = None, remark: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """训练样本页的恢复入口：可指定申诉，否则恢复该样本最近一笔已复核、凭据仍暂停的申诉。"""
    options = options or {}
    sample = store.find("training", sample_id)
    if sample is None:
        return None, f"训练样本 {sample_id} 不存在或已归档"

    appeal_ref = options.get("appeal_id") or options.get("appeal_no") or options.get("申诉编号") or options.get("申诉ID")
    target = None
    if _as_text(appeal_ref):
        if isinstance(appeal_ref, int) or str(appeal_ref).isdigit():
            target = store.find("appeal", int(appeal_ref))
        else:
            target = next((a for a in store.rows("appeal") if a.get("申诉编号") == str(appeal_ref)), None)
        if target is None or str(target.get("样本ID")) != str(sample_id):
            return None, f"样本 {sample.get('样本编号')} 下找不到指定申诉 {appeal_ref}"
    else:
        candidates = [
            a
            for a in store.rows("appeal")
            if str(a.get("样本ID")) == str(sample_id)
            and a.get("status") in REVIEWED_STATUSES
            and any(
                c.get("申诉ID") == a["id"] and c.get("status") == CREDENTIAL_ACTIVE
                for c in store.rows("credential")
            )
        ]
        if not candidates:
            active = [
                a for a in store.rows("appeal")
                if str(a.get("样本ID")) == str(sample_id) and a.get("status") != APPEAL_RESTORED
            ]
            if active:
                latest = max(active, key=lambda a: int(a.get("id", 0)))
                return None, (
                    f"样本 {sample.get('样本编号')} 最近的申诉 {latest.get('申诉编号')} "
                    f"仍处于「{latest.get('status')}」，需先复核办结才能恢复资格"
                )
            return None, f"样本 {sample.get('样本编号')} 没有待恢复的申诉"
        target = max(candidates, key=lambda a: int(a.get("id", 0)))

    return restore_appeal(target["id"], options, remark)


def start_trial(
    model_id: int, options: dict[str, Any] | None = None, remark: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """为候选模型新发起一次试诊；先用暂停试诊凭据检查资格，再落实际模型结果。"""
    options = options or {}
    model = find_model(model_id)
    if model is None:
        return None, f"诊断模型 {model_id} 不存在或已归档"

    eligibility = check_trial_eligibility(model["id"])
    if not eligibility["eligible"]:
        return None, f"候选模型「{model.get('模型版本')}」试诊资格校验未通过：{eligibility['message']}"

    sample_ref = (
        options.get("training_sample_id")
        or options.get("sample_id")
        or options.get("样本ID")
        or options.get("样本编号")
        or options.get("sample_no")
    )
    sample = find_sample(sample_ref) if _as_text(sample_ref) else None
    if sample is None:
        return None, "发起试诊必须指定训练样本（training_sample_id 或 样本编号）"

    label = _as_text(options.get("label") or options.get("试诊标签") or sample.get("标注类型"))
    if not label:
        return None, f"样本 {sample.get('样本编号')} 缺少标注标签，无法按标注试诊"
    engineer = _as_text(options.get("engineer") or options.get("发起人") or options.get("申请人")) or "算法员"
    original_text = _as_text(sample.get("样本原文") or sample.get("故障现象"))

    result = _diagnose(label, original_text, model)
    trials = store.rows("trial")
    trial_id = next_id(trials)
    trial_no = _as_text(options.get("trial_no") or options.get("试诊编号")) or next_code(
        trials, "TRIAL", "试诊编号"
    )

    detail = {
        "model_id": model["id"],
        "model_version": model.get("模型版本", ""),
        "model_role": model_role(model),
        "sample_id": sample["id"],
        "sample_no": sample.get("样本编号", ""),
        "label": label,
        "disputed_label": sample.get("争议标签") or label,
        "original_text": original_text,
        "fault": result["fault"],
        "confidence": result["confidence"],
        "basis": result["basis"],
        "engineer": engineer,
        "created_at": today(),
        # 新试诊发起时若该样本/候选存在已办结链接的申诉，也在此保留定位线索。
        "appeal_no": "",
        "credential_no": "",
        "trace": "试诊结果详情保留模型、样本、标注标签与判断依据；申诉发起后会回写申诉编号",
    }
    trial = {
        "id": trial_id,
        "status": "已完成",
        "pending": False,
        "abnormal": False,
        "试诊编号": trial_no,
        "模型ID": model["id"],
        "模型编号": model.get("模型编号", ""),
        "候选模型": model.get("模型版本", ""),
        "样本ID": sample["id"],
        "样本编号": sample.get("样本编号", ""),
        "试诊标签": label,
        "样本原文": original_text,
        "诊断结果": result["fault"],
        "置信度": str(result["confidence"]),
        "试诊状态": "已完成",
        "发起人": engineer,
        "创建时间": today(),
        "申诉编号": "",
        "凭据编号": "",
        "结果详情": json.dumps(detail, ensure_ascii=False),
        "备注": remark or _as_text(options.get("remark")),
    }
    trials.append(trial)

    # 若该样本上已有（历史）申诉关联同一候选且凭据已解除，把最近一笔写入结果详情以便追溯。
    linked = next(
        (
            a
            for a in sorted(
                (a for a in store.rows("appeal") if str(a.get("样本ID")) == str(sample["id"])
                 and str(a.get("模型ID")) == str(model["id"])),
                key=lambda a: int(a.get("id", 0)),
                reverse=True,
            )
            if a.get("status") == APPEAL_RESTORED
        ),
        None,
    )
    if linked is not None:
        trial["申诉编号"] = linked.get("申诉编号", "")
        trial["凭据编号"] = linked.get("关联凭据", "")
        detail["appeal_no"] = linked.get("申诉编号", "")
        detail["credential_no"] = linked.get("关联凭据", "")
        detail["appeal_id"] = linked.get("id")
        detail["trace"] = f"本结果可定位标注申诉 {linked.get('申诉编号')}（已恢复）"
        _write_trial_detail(trial, detail)

    return trial, (
        f"候选模型「{model.get('模型版本')}」已通过暂停凭据资格校验，按「{label}」对样本 "
        f"{sample.get('样本编号')} 完成试诊 {trial_no}：诊断结果「{result['fault']}」"
        f"（置信度 {result['confidence']}），结果详情已留存"
    )


def appeal_trace(trial_id: int) -> dict[str, Any] | None:
    """从实际模型结果详情反查这项申诉。"""
    trial = store.find("trial", trial_id)
    if trial is None:
        return None
    detail = _trial_detail(trial)
    appeal = None
    appeal_id = detail.get("appeal_id")
    if appeal_id is not None:
        appeal = store.find("appeal", int(appeal_id))
    if appeal is None and trial.get("申诉编号"):
        appeal = next(
            (a for a in store.rows("appeal") if a.get("申诉编号") == trial.get("申诉编号")),
            None,
        )
    credential = None
    if trial.get("凭据编号"):
        credential = next(
            (c for c in store.rows("credential") if c.get("凭据编号") == trial.get("凭据编号")),
            None,
        )
    return {"trial": trial, "detail": detail, "appeal": appeal, "credential": credential}
