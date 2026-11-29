"""内审稽核证据包端到端业务测试。

按业务剧本顺序覆盖：
  1. 证据包试取：前两条可立即复算，第三条因待确认更正挂起；
  2. 第三条 5%→8% 贷后更正（仅生成待确认版本，不覆盖原值，不确认 8%）；
  3. 将第三条原签认版本（5%）签入本轮抽样，生成回执与复算待办；
  4. 凭原回执复算第三条 5%，结果回写待办；
  5. 统计期间不合时复算失败，可回到正确周期恢复核对；
  6. 撤回证据后不能再签入，但原回执仍可复算；
  7. 确认 8% 更正后判定是否另行交付，且历史证据仍按 5% 原值复核。
"""
from __future__ import annotations

import importlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app.seed as seed_mod  # noqa: E402
import app.store as store_mod  # noqa: E402


def _fresh_service():
    """重新装载种子数据，返回绑定干净仓库的证据包服务。"""
    importlib.reload(seed_mod)
    importlib.reload(store_mod)
    from app.services.audit_pack import AuditPackService
    return AuditPackService()


def test_pack_lists_two_ready_and_one_blocked():
    svc = _fresh_service()
    pack = svc.evidence_pack(1)
    summary = pack["summary"]
    assert summary["证据总数"] == 3
    assert summary["可立即复算"] == 2
    assert summary["待签入证据"] == 1
    blocked_numbers = [item["evidence_no"] for item in summary["暂不可复算"]]
    assert blocked_numbers == ["EV-202611-003"]

    ready = {item["evidence_no"]: item for item in pack["items"] if item["可立即复算"]}
    assert set(ready) == {"EV-202611-001", "EV-202611-002"}
    # 每条证据都带审批版本、抽查轮次与抽样依据
    for item in ready.values():
        assert item["轮次编号"] == "AUD-R202611-01"
        assert item["版本号"] == "V1"
        assert "内审稽核计划" in item["抽样依据"]
        assert item["版本快照"]["逾期率"] in ("12.5%", "8.0%")

    third = next(item for item in pack["items"] if item["evidence_no"] == "EV-202611-003")
    assert third["可立即复算"] is False
    assert third["版本号"] is None


def test_pack_export_csv_contains_version_and_sampling_basis():
    svc = _fresh_service()
    filename, content = svc.export_pack_csv(1)
    assert filename == "audit_pack_AUD-R202611-01.csv"
    assert "审批版本" in content and "抽样依据" in content and "回执编号" in content
    assert "EV-202611-001" in content and "EV-202611-003" in content
    assert content.startswith("﻿")


def test_correction_creates_pending_version_without_overwriting_5pct():
    svc = _fresh_service()
    entry, message = svc.create_correction(
        7, {"逾期率": "8.0%"}, reason="贷后更正：补录逾期贷款",
        metrics={"总笔数": 60, "逾期笔数": 5},
    )
    assert entry is not None
    assert entry["version"] == "V2"
    assert entry["status"] == "待确认"
    assert entry["快照字段"]["逾期率"] == "8.0%"
    assert "待确认" in message

    # 原 V1 快照保持 5%，报表台账当前值也未被覆盖
    v1 = svc._find_version(3)
    assert v1["快照字段"]["逾期率"] == "5.0%"
    report = store_mod.store.find("report", 7)
    assert report["逾期率"] == "5.0%"
    # 待确认更正与原签认可明确区分
    pending = svc.list_corrections()
    assert len(pending) == 1 and pending[0]["version"] == "V2"

    # 已有待确认更正时不允许重复发起
    again, msg2 = svc.create_correction(7, {"逾期率": "9.0%"})
    assert again is None and "待确认" in msg2


def test_sign_in_third_evidence_binds_v1_not_pending_v2():
    svc = _fresh_service()
    svc.create_correction(7, {"逾期率": "8.0%"}, metrics={"逾期笔数": 5})
    evidence, message = svc.sign_in(3)
    assert evidence is not None
    assert evidence["status"] == "已签入"
    assert evidence["version_id"] == 3  # 绑定 V1（id=3），不是待确认的 V2
    assert evidence["回执编号"].startswith("RCV-")
    assert "待确认更正V2未纳入" in evidence["备注说明"]

    # 复算待办同步生成，并接收版本快照的统计期间
    todo = svc._todo_of_evidence(3)
    assert todo is not None
    assert todo["统计期间"] == "2026-11"
    assert todo["原值"] == "5.0%"
    assert todo["status"] == "待复算"
    assert todo["回执编号"] == evidence["回执编号"]

    # 重复签入被拒绝
    again, msg = svc.sign_in(3)
    assert again is None and "重复签入" in msg


def test_recalc_third_evidence_at_5pct_by_original_receipt():
    svc = _fresh_service()
    svc.create_correction(7, {"逾期率": "8.0%"}, metrics={"逾期笔数": 5})
    evidence, _ = svc.sign_in(3)
    receipt = evidence["回执编号"]

    result, message = svc.recalc_by_receipt(receipt)
    assert result is not None
    # 复算永远取签入绑定的 V1：3/60 = 5.0%，与 8% 待确认值无关
    assert result["todo"]["复算值"] == "5.0%"
    assert result["todo"]["status"] == "已复算"
    assert "签认原值 5.0%" in message
    assert result["version"]["version"] == "V1"
    # 待确认的 8% 未被混入
    assert "8.0%" not in result["todo"]["最近结果"]


def test_recalc_existing_two_receipts_write_back_todos():
    svc = _fresh_service()
    for receipt in ("RCV-202611-001", "RCV-202611-002"):
        result, message = svc.recalc_by_receipt(receipt)
        assert result is not None, message
        assert result["todo"]["status"] == "已复算"
    todos = {t["回执编号"]: t for t in svc.list_todos()}
    assert todos["RCV-202611-001"]["复算值"] == "12.5%"  # 10/80
    assert todos["RCV-202611-002"]["复算值"] == "8.0%"   # 4/50
    # 已核验证据保留按原值复算的结论
    evidence = svc._find_evidence_by_receipt("RCV-202611-001")
    assert evidence["status"] == "已核验"


def test_period_mismatch_fails_and_correct_period_recovers():
    svc = _fresh_service()
    # 用错误月份（2026-10）复算 11 月证据
    result, message = svc.recalc_by_receipt("RCV-202611-001", period="2026-10")
    assert result is None
    assert "统计期间不合" in message and "2026-11" in message
    todo = svc._todo_of_evidence(1)
    assert todo["status"] == "复算失败" and todo["abnormal"] is True

    # 回到正确周期后恢复核对
    result2, message2 = svc.recalc_by_receipt("RCV-202611-001", period="2026-11")
    assert result2 is not None
    assert result2["todo"]["status"] == "已复算"
    assert result2["todo"]["复算值"] == "12.5%"


def test_withdrawn_evidence_cannot_sign_in_but_receipt_still_recalcs():
    svc = _fresh_service()
    evidence, _ = svc.withdraw(1, reason="材料补齐后重抽")
    assert evidence["withdrawn"] is True and evidence["status"] == "已撤回"

    again, msg = svc.sign_in(1)
    assert again is None and "不能再签入" in msg

    # 历史回执仍可按原依据复算，结果继续回写
    result, message = svc.recalc_by_receipt("RCV-202611-001")
    assert result is not None
    assert result["todo"]["复算值"] == "12.5%"
    assert result["evidence"]["status"] == "已撤回"  # 复算不改变撤回状态、不覆盖原意见


def test_signed_conclusion_survives_later_correction():
    """已签审计结论按历史原值复核，随后出现的更正不能覆盖它。"""
    svc = _fresh_service()
    svc.create_correction(5, {"逾期率": "15.0%"}, metrics={"逾期笔数": 12})
    pending = svc.list_corrections()[0]
    svc.confirm_correction(pending["id"])

    # 报表台账已更新为新值，但 V1 快照与证据仍按 12.5% 原值复算
    assert store_mod.store.find("report", 5)["逾期率"] == "15.0%"
    v1 = svc._find_version(1)
    assert v1["快照字段"]["逾期率"] == "12.5%"
    result, _ = svc.recalc_by_receipt("RCV-202611-001")
    assert result["todo"]["复算值"] == "12.5%"


def test_confirm_8pct_requires_separate_delivery_for_active_evidence():
    svc = _fresh_service()
    # 第三条签入 V1（5%），再确认 8% 更正
    svc.create_correction(7, {"逾期率": "8.0%"}, metrics={"逾期笔数": 5})
    evidence, _ = svc.sign_in(3)
    receipt = evidence["回执编号"]
    svc.recalc_by_receipt(receipt)

    pending_v2 = svc._pending_correction_of_report(7)
    outcome, message = svc.confirm_correction(pending_v2["id"])
    assert outcome is not None
    assert outcome["delivery_required"] is True
    affected = {e["evidence_no"] for e in outcome["affected_evidence"]}
    assert "EV-202611-003" in affected
    assert "另行交付" in message

    # 报表当前值更新为 8%，V1 仍为 5%，历史证据复算仍得 5%
    assert store_mod.store.find("report", 7)["逾期率"] == "8.0%"
    assert svc._find_version(3)["快照字段"]["逾期率"] == "5.0%"
    result, _ = svc.recalc_by_receipt(receipt)
    assert result["todo"]["复算值"] == "5.0%"


def test_confirm_correction_without_active_evidence_needs_no_delivery():
    svc = _fresh_service()
    # 报表 7 在第三条证据签入前确认更正：本轮没有绑定旧版本的活跃证据
    svc.create_correction(7, {"逾期率": "8.0%"}, metrics={"逾期笔数": 5})
    pending_v2 = svc._pending_correction_of_report(7)
    outcome, message = svc.confirm_correction(pending_v2["id"])
    assert outcome["delivery_required"] is False
    assert "无需另行交付" in message
    # 此时第三条再签入会绑定已确认的 V2（8%），不混用 5%
    evidence, _ = svc.sign_in(3)
    assert evidence["version_id"] == pending_v2["id"]


def test_unknown_receipt_and_missing_round_are_rejected():
    svc = _fresh_service()
    result, msg = svc.recalc_by_receipt("RCV-NOT-EXIST")
    assert result is None and "不存在" in msg
    with pytest.raises(ValueError):
        svc.evidence_pack(999)
    # 待签入证据没有回执，不能复算
    result, msg = svc.recalc_evidence(3)
    assert result is None and "没有回执" in msg


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
