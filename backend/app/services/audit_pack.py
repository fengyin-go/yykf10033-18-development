"""内审稽核证据包领域服务。

承载审计证据包归档、签入/撤回、凭回执复算和贷后更正的全部业务规则，
路由层只做参数转发，不做业务判断。

核心不变量：
1. 报表版本（report_versions）是不可变快照；贷后更正只追加「待确认」新版本，
   永不覆盖已签认版本，已签审计结论始终可按历史原值复核。
2. 每条审计证据绑定「抽查轮次 + 审批版本 + 抽样依据」，复算永远读取签入时
   绑定的版本快照，不混用更正前后的值。
3. 证据撤回后不能再签入本轮抽样，但其回执与已签意见仍可按原依据复算。
4. 内审确认的复算结果回写到复算待办，待办同步接收报表的统计期间。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

import app.store as _store_mod

# 证据签入后的活跃状态（可在本轮抽样中继续使用）
ACTIVE_EVIDENCE_STATUS = ("已签入", "已核验")
# 持有回执、可凭原依据复算的状态（含已撤回）
RECEIPT_STATUSES = ("已签入", "已核验", "已撤回")


def _store():
    return _store_mod.store


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _next_id(table: str) -> int:
    rows = _store().rows(table)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _normalize_period(period: str | None) -> str:
    """把「2026-11」「2026-11-01至2026-11-30」「2026年11月」统一归到 YYYY-MM。"""
    if not period:
        return ""
    text = str(period).strip()
    digits = ""
    for ch in text:
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    if len(digits) >= 6:
        return f"{digits[:4]}-{digits[4:6]}"
    return text[:7]


def _percent_value(text: Any) -> float | None:
    """把「12.5%」解析成 12.5；无法解析时返回 None。"""
    try:
        return round(float(str(text).strip().rstrip("%")), 4)
    except (TypeError, ValueError):
        return None


class AuditPackService:
    """审计证据包：归档、签查、复算、更正全流程。"""

    MODULE = "audit_pack"
    ENTITY = "审计证据"

    # ------------------------------------------------------------------
    # 基础查询
    # ------------------------------------------------------------------
    def list_rounds(self) -> list[dict[str, Any]]:
        return list(_store().rows("audit_rounds"))

    def get_round(self, round_id: int) -> dict[str, Any] | None:
        return _store().find("audit_rounds", round_id)

    def list_evidence(self, round_id: int | None = None) -> list[dict[str, Any]]:
        rows = _store().rows("audit_evidence")
        if round_id is not None:
            rows = [row for row in rows if int(row.get("round_id", 0)) == round_id]
        return list(rows)

    def list_versions(self, report_id: int | None = None) -> list[dict[str, Any]]:
        rows = _store().rows("report_versions")
        if report_id is not None:
            rows = [row for row in rows if int(row.get("report_id", 0)) == report_id]
        return list(rows)

    def list_todos(self) -> list[dict[str, Any]]:
        return list(_store().rows("recalc_todo"))

    def list_corrections(self) -> list[dict[str, Any]]:
        return [
            row for row in _store().rows("report_versions")
            if row.get("status") == "待确认"
        ]

    def _find_evidence(self, evidence_id: int) -> dict[str, Any] | None:
        return _store().find("audit_evidence", evidence_id)

    def _find_evidence_by_receipt(self, receipt_no: str) -> dict[str, Any] | None:
        for row in _store().rows("audit_evidence"):
            if row.get("回执编号") == receipt_no:
                return row
        return None

    def _find_version(self, version_id: int | None) -> dict[str, Any] | None:
        if version_id is None:
            return None
        return _store().find("report_versions", int(version_id))

    def _signed_version_of_report(self, report_id: int) -> dict[str, Any] | None:
        """取报表当前已签认（含已更正）的最新版本；待确认更正不参与。"""
        candidates = [
            row for row in _store().rows("report_versions")
            if int(row.get("report_id", 0)) == report_id
            and row.get("status") in ("已签认", "已更正")
        ]
        return candidates[-1] if candidates else None

    def _pending_correction_of_report(self, report_id: int) -> dict[str, Any] | None:
        for row in _store().rows("report_versions"):
            if int(row.get("report_id", 0)) == report_id and row.get("status") == "待确认":
                return row
        return None

    def _todo_of_evidence(self, evidence_id: int) -> dict[str, Any] | None:
        for row in _store().rows("recalc_todo"):
            if int(row.get("evidence_id", 0)) == evidence_id:
                return row
        return None

    # ------------------------------------------------------------------
    # 证据包组装与导出
    # ------------------------------------------------------------------
    def evidence_pack(self, round_id: int) -> dict[str, Any]:
        """组装某抽查轮次的审计证据包：每条证据与轮次、审批版本、抽样依据匹配。"""
        round_row = self.get_round(round_id)
        if round_row is None:
            raise ValueError(f"抽查轮次 {round_id} 不存在")
        items: list[dict[str, Any]] = []
        ready_count = 0
        for evidence in self.list_evidence(round_id):
            version = self._find_version(evidence.get("version_id"))
            report = _store().find("report", int(evidence.get("report_id", 0))) or {}
            pending_correction = self._pending_correction_of_report(
                int(evidence.get("report_id", 0)))
            todo = self._todo_of_evidence(int(evidence.get("id", 0)))
            can_recalc = (
                evidence.get("status") in RECEIPT_STATUSES
                and version is not None
                and bool(evidence.get("回执编号"))
            )
            if can_recalc:
                ready_count += 1
            item = {
                "evidence_id": evidence.get("id"),
                "evidence_no": evidence.get("evidence_no"),
                "证据状态": evidence.get("status"),
                "已撤回": bool(evidence.get("withdrawn")),
                "轮次编号": round_row.get("轮次编号"),
                "抽样依据": evidence.get("抽样依据"),
                "抽样说明": evidence.get("抽样说明"),
                "报表ID": evidence.get("report_id"),
                "报表名称": report.get("报表名称"),
                "报表统计周期": report.get("统计周期"),
                "版本ID": evidence.get("version_id"),
                "版本号": version.get("version") if version else None,
                "版本状态": version.get("status") if version else None,
                "版本快照": dict(version.get("快照字段", {})) if version else None,
                "复算指标": dict(version.get("复算指标", {})) if version else None,
                "版本统计期间": version.get("统计周期") if version else None,
                "签认人": evidence.get("签认人"),
                "签认时间": evidence.get("签认时间"),
                "回执编号": evidence.get("回执编号"),
                "核验结论": evidence.get("核验结论"),
                "可立即复算": can_recalc,
                "待确认更正": {
                    "version_id": pending_correction.get("id"),
                    "version": pending_correction.get("version"),
                    "快照字段": dict(pending_correction.get("快照字段", {})),
                } if pending_correction else None,
                "复算待办状态": todo.get("status") if todo else None,
                "备注说明": evidence.get("备注说明"),
            }
            items.append(item)
        blocked = []
        for item in items:
            if item["可立即复算"]:
                continue
            if item["待确认更正"]:
                reason = (
                    f"贷后更正{item['待确认更正']['version']}待确认，"
                    "证据尚未签入；确认后可接入新值，当前仍可签入原签认版本"
                )
            elif item["证据状态"] == "已撤回":
                reason = "证据已撤回，不能再签入本轮抽样（历史回执仍可复算）"
            else:
                reason = "证据待签入，签入并取得回执后即可复算"
            blocked.append({
                "evidence_no": item["evidence_no"],
                "报表名称": item["报表名称"],
                "原因": reason,
            })
        return {
            "round": dict(round_row),
            "exported_at": _now(),
            "summary": {
                "证据总数": len(items),
                "已签认证据": sum(1 for i in items if i["证据状态"] in ACTIVE_EVIDENCE_STATUS),
                "待签入证据": sum(1 for i in items if i["证据状态"] == "待签入"),
                "已撤回证据": sum(1 for i in items if i["已撤回"]),
                "可立即复算": ready_count,
                "暂不可复算": blocked,
            },
            "items": items,
            "pending_corrections": self.list_corrections(),
            "recalc_todo": self.list_todos(),
        }

    def export_pack_csv(self, round_id: int) -> tuple[str, str]:
        """导出证据包归档文件（CSV，含报表版本与抽样依据），返回 (文件名, 内容)。"""
        import csv
        import io

        pack = self.evidence_pack(round_id)
        round_row = pack["round"]
        output = io.StringIO()
        output.write("﻿")
        writer = csv.writer(output, lineterminator="\n")

        def safe(value: Any) -> Any:
            text = "" if value is None else str(value)
            return "'" + text if text.startswith(("=", "+", "-", "@")) else text

        writer.writerow(["# 内审稽核审计证据包"])
        writer.writerow(["轮次编号", round_row.get("轮次编号")])
        writer.writerow(["轮次名称", round_row.get("轮次名称")])
        writer.writerow(["统计期间", round_row.get("统计期间")])
        writer.writerow(["抽样依据", round_row.get("抽样依据")])
        writer.writerow(["负责人", round_row.get("负责人")])
        writer.writerow(["稽核员", round_row.get("稽核员")])
        writer.writerow(["导出时间", pack["exported_at"]])
        writer.writerow([])
        writer.writerow([
            "证据编号", "证据状态", "已撤回", "报表名称", "报表统计周期",
            "审批版本", "版本状态", "版本统计期间", "版本快照", "复算指标",
            "抽样依据", "签认人", "签认时间", "回执编号", "核验结论",
            "可立即复算", "待确认更正", "复算待办状态", "备注说明",
        ])
        for item in pack["items"]:
            writer.writerow([
                safe(item["evidence_no"]),
                safe(item["证据状态"]),
                "是" if item["已撤回"] else "否",
                safe(item["报表名称"]),
                safe(item["报表统计周期"]),
                safe(item["版本号"]),
                safe(item["版本状态"]),
                safe(item["版本统计期间"]),
                safe("；".join(f"{k}={v}" for k, v in (item["版本快照"] or {}).items())),
                safe("；".join(f"{k}={v}" for k, v in (item["复算指标"] or {}).items())),
                safe(item["抽样依据"]),
                safe(item["签认人"]),
                safe(item["签认时间"]),
                safe(item["回执编号"]),
                safe(item["核验结论"]),
                "是" if item["可立即复算"] else "否",
                safe("；".join(
                    f"{k}={v}" for k, v in
                    (item["待确认更正"]["快照字段"] if item["待确认更正"] else {}).items()
                )),
                safe(item["复算待办状态"]),
                safe(item["备注说明"]),
            ])
        filename = f"audit_pack_{round_row.get('轮次编号')}.csv"
        return filename, output.getvalue()

    # ------------------------------------------------------------------
    # 签入与撤回
    # ------------------------------------------------------------------
    def sign_in(self, evidence_id: int, operator: str = "审计专员") -> tuple[dict[str, Any] | None, str]:
        """把待签入证据签入本轮抽样，绑定报表当前已签认版本并生成回执与待办。"""
        evidence = self._find_evidence(evidence_id)
        if evidence is None:
            return None, f"审计证据 {evidence_id} 不存在"
        if evidence.get("status") == "已撤回" or evidence.get("withdrawn"):
            return None, "证据已撤回，不能再签入本轮抽样；其历史意见仍可凭原回执复算"
        if evidence.get("status") in ACTIVE_EVIDENCE_STATUS:
            return None, f"证据已签入（{evidence.get('回执编号')}），不得重复签入"
        if evidence.get("status") != "待签入":
            return None, f"证据状态为「{evidence.get('status')}」，不可签入"

        report_id = int(evidence.get("report_id", 0))
        round_id = int(evidence.get("round_id", 0))
        # 同一轮次同一报表只允许一条活跃证据，防止更正前后版本混用
        for other in self.list_evidence(round_id):
            if (
                int(other.get("report_id", 0)) == report_id
                and other.get("status") in ACTIVE_EVIDENCE_STATUS
                and int(other.get("id", 0)) != evidence_id
            ):
                return None, "本轮抽样已存在该报表的活跃证据，不能混用更正前后版本"
        version = self._signed_version_of_report(report_id)
        if version is None:
            return None, "报表尚无已签认版本，无法签入证据包"
        pending = self._pending_correction_of_report(report_id)
        if pending is not None:
            # 待确认更正不参与签入：明确绑定原签认版本，留痕区分
            evidence["备注说明"] = (
                f"{evidence.get('备注说明') or ''}"
                f"｜签入绑定原签认版本{version.get('version')}，"
                f"待确认更正{pending.get('version')}未纳入本证据"
            ).strip("｜")

        receipt_no = f"RCV-{_dt.date.today():%Y%m}-{evidence_id:03d}"
        evidence.update({
            "version_id": version.get("id"),
            "status": "已签入",
            "pending": True,
            "签认人": operator,
            "签认时间": _now(),
            "回执编号": receipt_no,
        })
        todo = {
            "id": _next_id("recalc_todo"),
            "evidence_id": evidence_id,
            "round_id": round_id,
            "report_id": report_id,
            "version_id": version.get("id"),
            # 待办同步接收报表（版本快照）的统计期间
            "统计期间": version.get("统计周期"),
            "指标字段": version.get("复算指标", {}).get("指标字段", "逾期率"),
            "原值": version.get("快照字段", {}).get(
                version.get("复算指标", {}).get("指标字段", "逾期率")),
            "复算值": None,
            "status": "待复算",
            "pending": True,
            "abnormal": False,
            "最近结果": None,
            "最近复算时间": None,
            "回执编号": receipt_no,
            "备注说明": "证据签入后生成，等待内审复算确认并回写结果",
        }
        _store().rows("recalc_todo").append(todo)
        return evidence, f"证据已签入本轮抽样并绑定{version.get('version')}，回执编号 {receipt_no}"

    def withdraw(self, evidence_id: int, reason: str = "") -> tuple[dict[str, Any] | None, str]:
        """撤回证据：退出本轮抽样且不能再签入，历史回执与意见保留可复算。"""
        evidence = self._find_evidence(evidence_id)
        if evidence is None:
            return None, f"审计证据 {evidence_id} 不存在"
        if evidence.get("withdrawn"):
            return None, "证据已撤回，无需重复撤回"
        if evidence.get("status") == "待签入":
            return None, "证据尚未签入，无需撤回"
        evidence.update({
            "status": "已撤回",
            "withdrawn": True,
            "pending": False,
            "撤回时间": _now(),
            "备注说明": f"{evidence.get('备注说明') or ''}｜撤回原因：{reason or '未填写'}".strip("｜"),
        })
        todo = self._todo_of_evidence(evidence_id)
        if todo is not None:
            todo["备注说明"] = f"{todo.get('备注说明') or ''}｜证据已撤回，历史回执仍可复算".strip("｜")
        return evidence, "证据已从本轮抽样撤回，不能再签入；历史意见仍可凭原回执复算"

    # ------------------------------------------------------------------
    # 复算
    # ------------------------------------------------------------------
    def _compute_metric(self, version: dict[str, Any]) -> tuple[float | None, str]:
        """按版本快照里的复算指标重算目标字段（逾期率 = 逾期笔数 / 总笔数）。"""
        metrics = version.get("复算指标", {})
        field = metrics.get("指标字段", "逾期率")
        total = metrics.get("总笔数")
        overdue = metrics.get("逾期笔数")
        if not isinstance(total, (int, float)) or not isinstance(overdue, (int, float)) or total == 0:
            return None, field
        return round(overdue / total * 100, 1), field

    def recalc_by_receipt(
        self, receipt_no: str, period: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """稽核员凭原回执发起复算；可显式指定统计期间，月份不合时返回正确周期。"""
        evidence = self._find_evidence_by_receipt(receipt_no.strip())
        if evidence is None:
            return None, f"回执 {receipt_no} 不存在，无法复算"
        return self._recalc(evidence, period)

    def recalc_evidence(
        self, evidence_id: int, period: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        evidence = self._find_evidence(evidence_id)
        if evidence is None:
            return None, f"审计证据 {evidence_id} 不存在"
        return self._recalc(evidence, period)

    def _recalc(
        self, evidence: dict[str, Any], period: str | None,
    ) -> tuple[dict[str, Any] | None, str]:
        evidence_id = int(evidence.get("id", 0))
        if evidence.get("status") not in RECEIPT_STATUSES or not evidence.get("回执编号"):
            return None, "证据尚未签入本轮抽样，没有回执，不能复算；请先签入或等待更正确认"
        version = self._find_version(evidence.get("version_id"))
        if version is None:
            return None, "证据绑定的审批版本快照缺失，无法按原依据复算"

        correct_period = str(version.get("统计周期", ""))
        if period:
            if _normalize_period(period) != _normalize_period(correct_period):
                todo = self._todo_of_evidence(evidence_id)
                if todo is not None:
                    todo["status"] = "复算失败"
                    todo["abnormal"] = True
                    todo["最近结果"] = f"月份不合：请求期间{period}≠快照期间{correct_period}"
                    todo["最近复算时间"] = _now()
                return None, (
                    f"统计期间不合：请求「{period}」与证据绑定版本的期间「{correct_period}」不一致，"
                    "复算失败；请回到正确周期后重新发起核对"
                )

        computed, field = self._compute_metric(version)
        snapshot_value = version.get("快照字段", {}).get(field)
        expected = _percent_value(snapshot_value)
        if computed is None or expected is None:
            return None, "版本快照缺少可复算指标，无法复算"
        consistent = abs(computed - expected) < 0.05
        result_text = "一致" if consistent else "不一致"

        # 回写复算待办（撤回证据的待办同样回写，按原依据留痕）
        todo = self._todo_of_evidence(evidence_id)
        if todo is None:
            return None, "复算待办缺失，结果无法回写"
        todo.update({
            "复算值": f"{computed}%",
            "status": "已复算" if consistent else "复算异常",
            "pending": not consistent,
            "abnormal": not consistent,
            "最近结果": (
                f"{result_text}：按{version.get('version')}快照（{correct_period}）"
                f"复算{field}={computed}%，签认原值={snapshot_value}"
            ),
            "最近复算时间": _now(),
        })
        # 已核验/已签入的活跃证据记录核验结论；撤回证据保留原意见不覆盖
        if evidence.get("status") in ACTIVE_EVIDENCE_STATUS and consistent:
            evidence["status"] = "已核验"
            evidence["pending"] = False
            evidence["核验结论"] = todo["最近结果"]
            evidence["核验时间"] = _now()
        message = (
            f"复算{result_text}：{version.get('报表名称')} {version.get('version')}"
            f"（{correct_period}）{field} 复算值 {computed}% / 签认原值 {snapshot_value}"
        )
        return {"evidence": dict(evidence), "todo": dict(todo), "version": dict(version)}, message

    # ------------------------------------------------------------------
    # 贷后更正：追加待确认版本，确认前不覆盖任何已签认数据
    # ------------------------------------------------------------------
    def create_correction(
        self,
        report_id: int,
        changes: dict[str, Any],
        reason: str = "贷后数据更正",
        metrics: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        report = _store().find("report", report_id)
        if report is None:
            return None, f"报表 {report_id} 不存在"
        if not changes:
            return None, "更正内容为空，未生成新版本"
        if self._pending_correction_of_report(report_id) is not None:
            return None, "该报表已有待确认更正，请先确认或撤回后再发起"
        base = self._signed_version_of_report(report_id)
        if base is None:
            return None, "报表尚无已签认版本，不能发起贷后更正"
        snapshot = dict(base.get("快照字段", {}))
        snapshot.update({k: v for k, v in changes.items() if v is not None and str(v) != ""})
        new_metrics = dict(base.get("复算指标", {}))
        if metrics:
            new_metrics.update({k: v for k, v in metrics.items() if v is not None})
        versions = _store().rows("report_versions")
        next_version = f"V{len([v for v in versions if int(v.get('report_id', 0)) == report_id]) + 1}"
        entry = {
            "id": _next_id("report_versions"),
            "report_id": report_id,
            "version": next_version,
            "status": "待确认",
            "pending": True,
            "abnormal": True,
            "报表名称": report.get("报表名称"),
            "统计周期": base.get("统计周期"),
            "快照字段": snapshot,
            "复算指标": new_metrics,
            "签认人": None,
            "签认时间": None,
            "版本说明": f"贷后更正（待确认）：{reason}",
            "superseded_by": None,
            "correction_reason": reason,
        }
        versions.append(entry)
        return entry, (
            f"已生成待确认更正版本 {next_version}，原签认版本 {base.get('version')} 保持不变；"
            "确认前不会覆盖任何已签审计结论"
        )

    def confirm_correction(self, version_id: int) -> tuple[dict[str, Any] | None, str]:
        """确认更正：新版本转正并回写报表当前值；判定是否需要另行交付证据包。"""
        version = self._find_version(version_id)
        if version is None:
            return None, f"报表版本 {version_id} 不存在"
        if version.get("status") != "待确认":
            return None, f"版本状态为「{version.get('status')}」，不是待确认更正"
        report_id = int(version.get("report_id", 0))
        report = _store().find("report", report_id)
        if report is None:
            return None, f"报表 {report_id} 不存在"
        base = self._signed_version_of_report(report_id)

        version.update({
            "status": "已更正",
            "pending": False,
            "abnormal": False,
            "签认人": "审计主管",
            "签认时间": _now(),
        })
        # 回写报表当前值（仅影响报表台账，不动历史版本快照与历史证据）
        for field, value in version.get("快照字段", {}).items():
            report[field] = value
        if base is not None and int(base.get("id", 0)) != version_id:
            base["superseded_by"] = version_id

        # 是否需要另行交付：本轮抽样中存在绑定旧版本、且未撤回的活跃证据
        affected: list[dict[str, Any]] = []
        for evidence in _store().rows("audit_evidence"):
            if (
                int(evidence.get("report_id", 0)) == report_id
                and evidence.get("version_id") == (base.get("id") if base else None)
                and not evidence.get("withdrawn")
            ):
                affected.append(evidence)
        delivery_required = bool(affected)
        if delivery_required:
            numbers = "、".join(str(e.get("evidence_no")) for e in affected)
            message = (
                f"更正版本{version.get('version')}已确认；证据 {numbers} 仍按原版本留痕复算，"
                "需另行交付补充证据包（新版本证据）后才能纳入本轮抽样的新值核对"
            )
        else:
            message = (
                f"更正版本{version.get('version')}已确认；本轮抽样无绑定旧版本的活跃证据，"
                "无需另行交付"
            )
        return {
            "version": dict(version),
            "delivery_required": delivery_required,
            "affected_evidence": [dict(e) for e in affected],
        }, message
