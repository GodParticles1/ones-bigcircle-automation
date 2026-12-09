"""Local operator import for the read-only batch preview."""
import hashlib
import json
from pathlib import Path
import sys

from batch_preview import paired_preview, proposals, read_self_receipt, required

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows-agent"))
from materialize_case_feed import envmod, validate_case_feed_bytes


def choose_export():
    try:
        from tkinter import Tk, TclError, filedialog
    except ImportError as error:
        raise ValueError("FILE_PICKER_UNAVAILABLE_USE_EXPORT_PATH") from error
    try:
        root = Tk()
        try:
            root.withdraw()
            return filedialog.askopenfilename(parent=root, title="选择大圆案例导出",
                                              filetypes=[("JSON", "*.json")])
        finally:
            root.destroy()
    except TclError as error:
        raise ValueError("FILE_PICKER_UNAVAILABLE_USE_EXPORT_PATH") from error


def two_ticket_handoff(result, scope, owner, requested):
    required(len(requested) == 2 and len(set(requested)) == 2, "TWO_DISTINCT_TICKETS_REQUIRED")
    for display_id in requested:
        matches = [row for row in result["items"] if row["displayId"] == display_id]
        required(len(matches) == 1 and matches[0]["reason"] == "PREVIEW_ONLY"
                 and matches[0]["initialOwnerMatch"] == "STABLE_ID", "TICKET_NOT_ELIGIBLE")
    return {
        "mode": "OPERATOR_REVIEW_REQUIRED",
        "operatorUuid": owner,
        "fieldId": scope["rootCauseFieldId"],
        "sequence": [{"position": position, "displayId": display_id}
                     for position, display_id in enumerate(requested, 1)],
    }


def import_cases(path, grant_path, job_path, fields_path, flow=None, requested=None, page_output=None, selection=None, desired_path=None, ledger=None):
    # The observer is local and receives only fixed outcome codes.
    # These are observations of already-verified receipts, not upstream echoes.
    def observed(stage, code):
        if flow is not None:
            flow.observe({"runId": flow.trace.run_id, "stage": stage, "code": code})

    data = path.read_bytes()
    header = json.loads(data.decode("utf-8-sig"))
    if isinstance(header, dict) and header.get("schema") == envmod.SCHEMA:
        required(header.get("kind") == "CASE_FEED", "CASE_FEED_ENVELOPE_REQUIRED")
        data = envmod.decode_payload_bytes(header)
    feed = validate_case_feed_bytes(data)
    claims = proposals(feed)
    unique = sum(len(values) == 1 and values[0] is not None for values in claims.values())
    conflicts = sum(len(values) for values in claims.values() if len(values) > 1)
    count = len(feed["cases"])
    report = {"status": "OWNER_RECEIPT_REQUIRED", "sourceCases": count, "uniqueProposals": unique,
              "conflictingSourceCases": conflicts, "otherSkippedSourceCases": count - unique - conflicts,
              "writeJobs": 0}
    observed("IMPORT", "OK")
    if not grant_path or not job_path:
        observed("OWNER_RECEIPT", "MISSING")
        return report
    try:
        job_id, _, ids = read_self_receipt(grant_path, job_path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        report["status"] = "OWNER_RECEIPT_UNVERIFIED"
        observed("OWNER_RECEIPT", "UNVERIFIED")
        return report
    observed("OWNER_RECEIPT", "OK")
    report["pairedTaskCount"] = len(ids)
    if not fields_path:
        report["status"] = "FIELD_READ_RECEIPTS_REQUIRED"
        observed("FIELD_RECEIPT", "MISSING")
        return report
    with fields_path.open(encoding="utf-8-sig") as stream:
        snapshots = json.load(stream)
    required(isinstance(snapshots, dict) and snapshots.get("ownerJobId") == job_id and
             snapshots.get("feedSha256") == hashlib.sha256(data).hexdigest(), "RECEIPT_HANDOFF_MISMATCH")
    result = paired_preview(dict(snapshots, feed=feed), grant_path, job_path, desired_review=bool(desired_path))
    observed("FIELD_RECEIPT", "OK")
    report.update(status="PREVIEW_READY", preview=result)
    if page_output or selection:
        from batch_page import eligible_ids, page_model, write_page
        required(path.name == "case-feed-" + hashlib.sha256(data).hexdigest() + ".json", "MATERIALIZED_FEED_REQUIRED")
        model = page_model(feed, snapshots, result)
        if page_output:
            write_page(model, page_output)
        if selection:
            allowed = eligible_ids(model, *selection)
            required(requested and set(requested) <= allowed, "OUTSIDE_PAGE_SELECTION")
    if desired_path:
        from desired_state import review
        report["desiredBatch"] = review(json.loads(desired_path.read_text(encoding="utf-8-sig")), ledger,
                                         snapshots["feedSha256"], snapshots, result, requested)
    elif requested is not None:
        # paired_preview already verified the one scope and bound operator.
        report["twoTicketHandoff"] = two_ticket_handoff(result, snapshots["scopes"][0],
                                                        snapshots["ownerUuid"], requested)
    observed("PREVIEW", "CONFLICT" if result["reasons"].get("CONFLICTING_SOURCE_CASES") else "COMPLETE")
    return report


STATUS = {
    "OWNER_RECEIPT_REQUIRED": "仅显示大圆来源。缺少当前配对许可或本人盘点回执。",
    "OWNER_RECEIPT_UNVERIFIED": "仅显示大圆来源。配对许可或本人盘点回执未通过核验。",
    "FIELD_READ_RECEIPTS_REQUIRED": "本人盘点回执已核验。缺少独立获准的字段只读回执，无法比较两段文字。",
    "PREVIEW_READY": "以下结果来自两次已完成的只读盘点。",
}

REASON = {
    "PREVIEW_ONLY": "可预览差异", "UNCHANGED": "内容相同", "REASSIGNED": "已转派",
    "FIELD_CHANGED": "复核时字段已变", "NO_SOURCE_CASE": "无对应大圆案例",
    "CONFLICTING_SOURCE_CASES": "多个案例争用同一编号", "AMBIGUOUS_IDENTITY": "工单身份有歧义",
    "MISSING_ON_RECHECK": "复核时未找到", "NO_UNIQUE_CONFIRMED_SOURCE": "缺少唯一确认来源",
    "FIELD_UNVERIFIED": "字段原像未核实", "SECTION_DIFF_UNVERIFIED": "两段文字的差异未核实",
}
CHANGE = {"ADD": "新增", "SAME": "相同", "CHANGE": "变化"}


def show(report):
    lines = [f"导入 {report['sourceCases']} 条案例：唯一双段来源 {report['uniqueProposals']}，"
             f"来源冲突 {report['conflictingSourceCases']}，其他跳过 {report['otherSkippedSourceCases']}。",
             STATUS[report["status"]]]
    if "pairedTaskCount" in report:
        lines.append(f"配对盘点中属于本人的工单：{report['pairedTaskCount']}。")
    if "preview" in report:
        for item in report["preview"]["items"]:
            line = f"{item['displayId']}  {REASON[item['reason']]}"
            if "sections" in item:
                changes = item["sections"]
                line += f"  根因：{CHANGE[changes['rootCause']]}；解决办法：{CHANGE[changes['solution']]}"
            lines.append(line)
    if "desiredBatch" in report:
        batch = report["desiredBatch"]
        labels = {"PLAN": "计划", "SKIP": "跳过", "CONFLICT": "冲突", "VERIFIED": "已核验", "MANUAL_REVIEW": "待人工核对"}
        lines.append(f"期望版本 {batch['generation']}")
        lines.extend(f"{row['displayId']}  {labels[row['status']]}  {row['reason']}" for row in batch["items"])
    return "\n".join(lines)
