# 标注申诉流转 / 候选模型暂停试诊凭据 / 试诊资格 的跨模块验收测试。
# 运行：cd backend && .venv/bin/python -m pytest tests/test_appeal_flow.py -v
import uuid

import pytest

from app.services import SERVICES
from app.services import dispute
from app.store import store

training_svc = SERVICES["training"]
model_svc = SERVICES["model"]
appeal_svc = SERVICES["appeal"]
credential_svc = SERVICES["credential"]
trial_svc = SERVICES["trial"]


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _make_howl_scene():
    """构造独立的啸叫样本 + 候选模型 + 值班模型，避免污染种子场景。"""
    tag = uuid.uuid4().hex[:8]
    sample, missing = training_svc.create_entry(
        {
            "样本编号": f"TRAI-HOWL-{tag}",
            "故障现象": "电机高速段出现持续高频啸叫，3.2kHz 频谱尖峰，驱动端轴承温度升高 12℃。",
            "标注类型": "轴承标注",
            "标注人员": "周屿（算法员）",
            "负责人": "沈砚（复核负责人）",
            "样本原文": "电机高速段出现持续高频啸叫，3.2kHz 频谱尖峰，驱动端轴承温度升高 12℃。",
            "样本资格": "正常",
        }
    )
    assert sample is not None and not missing
    candidate, missing = model_svc.create_entry(
        {
            "模型版本": f"HOWL-CAND-{tag}",
            "训练日期": "2026-12-01",
            "准确率值": "0.91",
            "部署状态": "候选试诊",
            "负责人": "周屿（算法员）",
            "模型编号": f"MODEL-HOWL-{tag}",
            "模型角色": "候选模型",
            "接单状态": "可接单",
        }
    )
    assert candidate is not None and not missing
    duty, missing = model_svc.create_entry(
        {
            "模型版本": f"DUTY-{tag}",
            "训练日期": "2026-10-01",
            "准确率值": "0.96",
            "部署状态": "值班在用",
            "负责人": "沈砚",
            "模型编号": f"MODEL-DUTY-{tag}",
            "模型角色": "值班模型",
            "接单状态": "接单中",
        }
    )
    assert duty is not None and not missing
    return sample, candidate, duty


def _appeals_of(sample_id):
    return [a for a in store.rows("appeal") if str(a.get("样本ID")) == str(sample_id)]


def _credentials_of_model(model_id):
    return [c for c in store.rows("credential") if str(c.get("模型ID")) == str(model_id)]


class TestSeedScenario:
    def test_howl_seed_has_bearing_label_and_original_text(self):
        sample = next(r for r in store.rows("training") if r.get("样本编号") == "TRAI-HOWL-01")
        assert "啸叫" in sample["故障现象"]
        assert sample["标注类型"] == "轴承标注"
        assert "啸叫" in sample["样本原文"] and "轴承" in sample["样本原文"]
        candidate = next(r for r in store.rows("model") if r.get("模型编号") == "MODEL-CAND-HOWL-01")
        assert candidate["模型角色"] == "候选模型" and candidate["接单状态"] == "可接单"
        duty = next(r for r in store.rows("model") if r.get("模型编号") == "MODEL-DUTY-01")
        assert duty["模型角色"] == "值班模型" and duty["接单状态"] == "接单中"

    def test_two_engineers_opposing_evidence_seed_scene(self):
        sample = next(r for r in store.rows("training") if r.get("样本编号") == "TRAI-GEAR-11")
        appeals = _appeals_of(sample["id"])
        assert len(appeals) == 2
        assert {a["申诉人"] for a in appeals} == {"陈墨（工程师）", "林岚（工程师）"}
        assert appeals[0]["status"] == "复核中"
        assert appeals[1]["status"] == "待复核"
        assert "相反" in appeals[1]["证据说明"] or "反对" in appeals[1]["证据说明"]
        candidate = next(r for r in store.rows("model") if r.get("模型编号") == "MODEL-CAND-GEAR-11")
        eligibility = model_svc.trial_eligibility(candidate["id"])
        assert eligibility["eligible"] is False
        assert len(eligibility["active_credentials"]) == 2

    def test_seed_trial_detail_locates_appeal(self):
        trace = dispute.appeal_trace(1)
        assert trace is not None
        assert trace["trial"]["试诊编号"] == "TRIAL-0001"
        assert trace["appeal"]["申诉编号"] == "APPEAL-0001"
        assert trace["credential"]["凭据编号"] == "CRED-0001"
        detail = trace["detail"]
        assert detail["appeal_no"] == "APPEAL-0001"


class TestHowlBearingFlow:
    def test_trial_then_appeal_blocks_and_review_restore_reenter(self):
        sample, candidate, duty = _make_howl_scene()

        # 1) 申诉前：用轴承标注对啸叫候选发起试诊，资格正常并产出实际结果。
        trial, msg = model_svc.start_trial(
            candidate["id"],
            {"training_sample_id": sample["id"], "label": "轴承标注", "engineer": "周屿（算法员）"},
        )
        assert trial is not None, msg
        assert trial["试诊标签"] == "轴承标注"
        assert trial["诊断结果"] == "轴承故障"
        assert trial["结果详情"]
        trial_id = trial["id"]

        # 2) 算法员在训练样本页发起申诉，关联候选与已产生的试诊。
        updated, msg = training_svc.file_appeal(
            sample["id"],
            {
                "candidate_model_id": candidate["id"],
                "evidence": "3.2kHz 尖峰符合电磁啸叫，轴承温升为伴随现象，请求复核轴承标注。",
                "engineer": "周屿（算法员）",
                "trial_id": trial_id,
            },
        )
        assert updated is not None, msg
        appeals = _appeals_of(sample["id"])
        assert len(appeals) == 1
        appeal = appeals[0]
        credential = next(c for c in store.rows("credential") if c["申诉ID"] == appeal["id"])

        # 争议标签与样本原文保留；样本原标注不被申诉改写。
        assert appeal["争议标签"] == "轴承标注"
        assert "高频啸叫" in appeal["样本原文"]
        assert store.find("training", sample["id"])["标注类型"] == "轴承标注"
        assert store.find("training", sample["id"])["争议标签"] == "轴承标注"
        assert store.find("training", sample["id"])["样本资格"] == "争议中"

        # 申诉生成独立的暂停试诊凭据，候选接单状态暂停。
        assert credential["status"] == dispute.CREDENTIAL_ACTIVE
        assert store.find("model", candidate["id"])["接单状态"] == "暂停接单"

        # 试诊结果详情回写申诉，可从实际结果定位这项申诉。
        trace = dispute.appeal_trace(trial_id)
        assert trace["appeal"]["id"] == appeal["id"]
        assert trace["credential"]["id"] == credential["id"]
        assert trace["detail"]["appeal_no"] == appeal["申诉编号"]

        # 3) 有待办申诉的候选不能用于新发起的试诊；资格检查使用暂停凭据。
        blocked, block_msg = model_svc.start_trial(
            candidate["id"], {"training_sample_id": sample["id"], "label": "轴承标注"}
        )
        assert blocked is None
        assert appeal["申诉编号"] in block_msg and credential["凭据编号"] in block_msg
        eligibility = model_svc.trial_eligibility(candidate["id"])
        assert eligibility["eligible"] is False
        assert eligibility["active_credentials"][0]["凭据编号"] == credential["凭据编号"]

        # 4) 申诉不得改变值班模型：向值班模型发起申诉被拒绝，值班行不变。
        duty_before = {k: duty.get(k) for k in ("status", "接单状态", "abnormal")}
        rejected, reject_msg = training_svc.file_appeal(
            sample["id"], {"candidate_model_id": duty["id"], "evidence": "不应允许"}
        )
        assert rejected is None
        assert "值班模型" in reject_msg
        duty_after = store.find("model", duty["id"])
        assert {k: duty_after.get(k) for k in ("status", "接单状态", "abnormal")} == duty_before

        # 5) 未复核不能恢复；复核驳回后仍需恢复操作才解除本次暂停。
        restored_early, early_msg = appeal_svc.restore(appeal["id"])
        assert restored_early is None and "复核" in early_msg
        reviewed, review_msg = appeal_svc.review(
            appeal["id"], {"decision": "驳回", "reviewer": "沈砚", "opinion": "证据维持轴承标注"}
        )
        assert reviewed is not None, review_msg
        assert reviewed["status"] == dispute.APPEAL_REJECTED
        assert model_svc.trial_eligibility(candidate["id"])["eligible"] is False

        restored, restore_msg = appeal_svc.restore(appeal["id"], {"remark": "驳回后恢复试诊资格"})
        assert restored is not None, restore_msg
        assert restored["status"] == dispute.APPEAL_RESTORED
        assert store.find("credential", credential["id"])["status"] == dispute.CREDENTIAL_RELEASED
        assert store.find("model", candidate["id"])["接单状态"] == dispute.ORDER_OPEN
        assert store.find("training", sample["id"])["样本资格"] == dispute.SAMPLE_RESTORED

        # 6) 复核后允许重新进入试诊。
        again, again_msg = model_svc.start_trial(
            candidate["id"], {"training_sample_id": sample["id"], "label": "轴承标注"}
        )
        assert again is not None, again_msg
        assert again["id"] != trial_id

    def test_generic_action_endpoint_style_dispatch(self):
        """通用动作契约 POST /api/{module}/{id}/actions 的服务层分派同样可用。"""
        sample, candidate, _ = _make_howl_scene()
        trial, _ = model_svc.run_action(
            candidate["id"], "开启试诊",
            {"training_sample_id": sample["id"], "试诊标签": "轴承标注"},
        )
        assert trial is not None
        result, msg = training_svc.run_action(
            sample["id"], "发起申诉",
            {"candidate_model_id": candidate["id"], "证据说明": "通用动作入口发起的申诉证据"},
        )
        assert result is not None, msg
        appeal = _appeals_of(sample["id"])[0]
        reviewed, _ = appeal_svc.run_action(
            appeal["id"], "复核", {"decision": "支持", "复核人": "沈砚"}
        )
        assert reviewed["status"] == dispute.APPEAL_UPHELD
        restored, restore_msg = appeal_svc.run_action(appeal["id"], "恢复资格", {})
        assert restored is not None, restore_msg
        assert model_svc.trial_eligibility(candidate["id"])["eligible"] is True


class TestTwoIndependentAppeals:
    def test_first_restore_does_not_revive_while_second_pending(self):
        sample, candidate, _ = _make_howl_scene()

        # 两名工程师就同一故障样本提交相反证据，形成两笔独立申诉。
        _, m1 = training_svc.file_appeal(
            sample["id"],
            {"candidate_model_id": candidate["id"], "engineer": "陈墨（工程师）",
             "evidence": "证据 A：齿面点蚀与啮合边带支持轴承/齿轮原标注方向。"},
        )
        assert _appeals_of(sample["id"])
        a1 = _appeals_of(sample["id"])[0]
        c1 = next(c for c in store.rows("credential") if c["申诉ID"] == a1["id"])

        _, m2 = training_svc.file_appeal(
            sample["id"],
            {"candidate_model_id": candidate["id"], "engineer": "林岚（工程师）",
             "evidence": "证据 B：铁谱颗粒与外圈特征频率证明是轴承剥落，与证据 A 相反。"},
        )
        a2 = _appeals_of(sample["id"])[1]
        c2 = next(c for c in store.rows("credential") if c["申诉ID"] == a2["id"])
        assert a1["id"] != a2["id"] and c1["id"] != c2["id"]
        assert c1["凭据编号"] != c2["凭据编号"]
        assert model_svc.trial_eligibility(candidate["id"])["eligible"] is False

        # 第一笔完成复核并执行恢复：只能解除 C1 这一次争议的暂停。
        appeal_svc.review(a1["id"], {"decision": "驳回", "reviewer": "沈砚"})
        restored, msg = appeal_svc.restore(a1["id"])
        assert restored is not None, msg
        assert store.find("credential", c1["id"])["status"] == dispute.CREDENTIAL_RELEASED
        assert store.find("credential", c2["id"])["status"] == dispute.CREDENTIAL_ACTIVE
        # 第二笔独立申诉尚未办结 -> 候选接单状态不得复活。
        assert store.find("model", candidate["id"])["接单状态"] == dispute.ORDER_SUSPENDED
        eligibility = model_svc.trial_eligibility(candidate["id"])
        assert eligibility["eligible"] is False
        assert [c["凭据编号"] for c in eligibility["active_credentials"]] == [c2["凭据编号"]]
        blocked, _ = model_svc.start_trial(candidate["id"], {"training_sample_id": sample["id"]})
        assert blocked is None

        # 训练样本页的恢复入口按 appeal_id 精确恢复第二笔。
        appeal_svc.review(a2["id"], {"decision": "支持", "reviewer": "沈砚"})
        restored2, msg2 = training_svc.restore_eligibility(
            sample["id"], {"appeal_id": a2["id"]}
        )
        assert restored2 is not None, msg2
        assert store.find("credential", c2["id"])["status"] == dispute.CREDENTIAL_RELEASED
        assert store.find("model", candidate["id"])["接单状态"] == dispute.ORDER_OPEN
        assert model_svc.trial_eligibility(candidate["id"])["eligible"] is True

    def test_restore_is_idempotent_and_scoped(self):
        sample, candidate, _ = _make_howl_scene()
        training_svc.file_appeal(
            sample["id"], {"candidate_model_id": candidate["id"], "evidence": "幂等恢复测试证据"}
        )
        appeal = _appeals_of(sample["id"])[0]
        appeal_svc.review(appeal["id"], {"decision": "驳回"})
        first, _ = appeal_svc.restore(appeal["id"])
        second, msg = appeal_svc.restore(appeal["id"])
        assert second is not None and "已解除" in msg
        assert first["status"] == dispute.APPEAL_RESTORED


class TestModuleRegistry:
    def test_new_modules_registered_and_listable(self):
        for key in ("appeal", "credential", "trial"):
            svc = SERVICES.get(key)
            assert svc is not None
            items, total = svc.list_entries(page=1, size=200)
            assert total >= 1 and isinstance(items, list)
        assert len(store.module_names()) >= 21


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
