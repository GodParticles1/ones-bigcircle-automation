"""Describe missing source fields; keep operator drafts separate from reconciliation."""
from collections import defaultdict
import json
import re

import build_history_archive as history
from history_source_preview import extract, substantive
from history_private_path import local_root, read_leaf
from import_xlsx_history import wire

FILE = "history-completion-drafts.json"
SCHEMA = "ones.history-completion-drafts/v1"
LIMIT = 8 * 1024 * 1024
MAX_FIELD = 4000
REASONS = {
    "EMPTY_REMARKS": "备注为空",
    "ROOT_MISSING": "根因未明确",
    "TREATMENT_MISSING": "处理办法未明确",
    "KEY_MISSING": "编号缺失",
    "KEY_CONFLICT": "编号冲突或不唯一",
    "KEY_UNVERIFIED": "工单对应未核准",
    "SOURCE_CONFLICT": "数据来源或版本冲突",
    "SOURCE_CONTENT": "来源已有明确内容",
    "DRAFT": "有人工草稿",
}
SOURCE_CONFLICTS = {"CROSS_SOURCE_IDENTITY_CONFLICT", "VERSION_UNVERIFIED_CONFLICT",
                    "SAME_VERSION_CONFLICT", "OBSERVED_CHANGE_WAIT_VERSION"}
KEY_CONFLICTS = {"DUPLICATE_KEY", "DUPLICATE_KEY_IDENTITY_CONFLICT", "CROSS_SOURCE_IDENTITY_CONFLICT",
                 "DUPLICATE_OR_CONFLICTING_KEY", "AMBIGUOUS_EXTERNAL_CLAIMS", "AMBIGUOUS_KEY"}


def fields(remarks):
    # Recognize the workbook's alternate heading only for display. Keep the
    # source and the original proposal/confirmation rules unchanged.
    text = re.sub(r"(?m)^[ \t]*处理办法[ \t]*[：:]", "解决办法：", remarks)
    sections = extract.extract_sections(text)
    cause = extract.classify_remarks(text)
    root = cause["rootCauseText"]
    if (cause["rootCauseState"] != "CONFIRMED" or not root or not substantive(root)
            or not any(s["label"] in extract.ROOT_LABELS and s["text"] == root for s in sections)):
        root = None
    handling = {s["text"] for s in sections if s["label"] in {"解决办法", "解决方案"}
                and substantive(s["text"])}
    return {"rootCause": root or "", "treatment": next(iter(handling)) if len(handling) == 1 else ""}


def source_row(obs, person):
    body = obs["body"]
    if not isinstance(body, dict) or obs["category"] in {"EMPTY", "CHECKPOINT_MARKER", "CONTROL"}:
        return None
    if obs["sourceKind"] == "XLSX_BASELINE":
        if body.get("处理人") != person:
            return None
        group = body.get("群聊(方便跟踪)", body.get("群聊名称"))
        return body.get("备注"), {"groupChatName": group, "sourceTicketKey": None}
    if body.get("handlerPersons") != [person]:
        return None
    return body.get("remarks"), body


def queue(result, drafts):
    if not result or not result["snapshots"]:
        return []
    person = result["snapshots"][0]["scopePerson"]
    rows, claims = [], defaultdict(set)
    for row in result["rows"]:
        identity = row["identity"]
        for obs in row["observations"]:
            source = source_row(obs, person)
            if source is None:
                continue
            remarks, key_input = source
            remarks = remarks if isinstance(remarks, str) else ""
            key, derivation, _, possible = history.key_info(key_input)
            for number in possible:
                claims[number].add(tuple(identity))
            ref = obs["sourceRef"]
            digest = history.sha(wire([person, identity, obs["snapshotKey"], ref, obs["body"]]))
            rows.append((row, obs, remarks, key, derivation, possible, ref, digest))
    result_rows = []
    for row, obs, remarks, key, derivation, possible, ref, digest in rows:
        originals = fields(remarks)
        reasons = ["EMPTY_REMARKS"] if not remarks.strip() else []
        if not originals["rootCause"]:
            reasons.append("ROOT_MISSING")
        if not originals["treatment"]:
            reasons.append("TREATMENT_MISSING")
        if any(originals.values()):
            reasons.append("SOURCE_CONTENT")
        if (row["status"] in KEY_CONFLICTS or derivation == "AMBIGUOUS_KEY"
                or obs["detail"].get("externalKeyConflict") is True or any(len(claims[k]) > 1 for k in possible)):
            reasons.append("KEY_CONFLICT")
        elif key is None and derivation != "YF_ONLY":
            reasons.append("KEY_MISSING")
        if row["status"] in SOURCE_CONFLICTS:
            reasons.append("SOURCE_CONFLICT")
        # A recognisable source number is still not an independently verified ONES match.
        reasons.append("KEY_UNVERIFIED")
        draft = drafts.get(digest)
        if draft is not None:
            history.require(draft["identity"] == row["identity"] and draft["sourceRef"] == ref,
                            "DRAFT_SOURCE_MISMATCH")
            reasons.append("DRAFT")
        result_rows.append({"digest": digest, "identity": row["identity"], "ref": ref, "remarks": remarks,
                            "fields": originals, "number": key, "status": row["status"], "date": obs["date"],
                            "reasons": reasons, "draft": draft})
    return result_rows


def read_drafts(state):
    try:
        doc = json.loads(read_leaf(local_root(state), FILE, LIMIT))
    except FileNotFoundError:
        return {}
    history.require(isinstance(doc, dict) and set(doc) == {"schema", "drafts"} and doc["schema"] == SCHEMA
                    and isinstance(doc["drafts"], dict), "DRAFT_FILE_INVALID")
    for digest, item in doc["drafts"].items():
        history.require(re.fullmatch(r"[a-f0-9]{64}", digest) is not None and isinstance(item, dict) and
                        set(item) == {"manual", "identity", "sourceRef", "rootCause", "treatment"} and
                        item["manual"] is True and isinstance(item["identity"], list) and
                        isinstance(item["sourceRef"], dict) and
                        all(isinstance(item[k], str) and len(item[k]) <= MAX_FIELD
                            for k in ("rootCause", "treatment")), "DRAFT_FILE_INVALID")
    return doc["drafts"]


def save_draft(state, entry, root, treatment):
    history.require(max(len(root), len(treatment)) <= MAX_FIELD, "DRAFT_FIELD_TOO_LONG")
    state = local_root(state)
    history.require(state.is_dir(), "COMMITTED_HISTORY_REQUIRED")
    path = state / FILE
    lock = state / (FILE + ".lock")
    with lock.open("xb"):
        pass
    try:
        drafts = read_drafts(state)
        key = entry["digest"]
        history.require(drafts.get(key) == entry["draft"], "DRAFT_CHANGED_REPREVIEW")
        values = {"rootCause": root.strip(), "treatment": treatment.strip()}
        if any(values.values()):
            drafts[key] = {"manual": True, "identity": entry["identity"], "sourceRef": entry["ref"], **values}
        else:
            drafts.pop(key, None)
        payload = wire({"schema": SCHEMA, "drafts": drafts})
        history.require(len(payload) <= LIMIT, "DRAFT_FILE_TOO_LARGE")
        history.write_atomic(path, payload)
        return read_drafts(state)
    finally:
        lock.unlink()


def source_locator(entry):
    ref = entry["ref"]
    if "sheet" in ref:
        return f"{ref['sheet']} · 第 {ref['row']} 行"
    _, page, row = ref["position"]
    return f"{ref['tableId']} · 页索引 {page} / 行索引 {row}"
