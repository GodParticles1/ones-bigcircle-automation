"""Lossless, offline history capture. This is NOT a CASE_FEED or Spool envelope."""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from history_source_preview import confirmed_two_section_proposal, reconcile

PLAN = "ones.history-read-plan/v1"
SNAPSHOT = "ones.history-raw-pages/v1"
ARCHIVE = "ones.history-archive/v1"
TOKEN = re.compile(r"(?<![A-Za-z0-9-])([A-Za-z0-9]+-[0-9]+)(?![A-Za-z0-9-])")
CONTROL = {"EMPTY_PLACEHOLDER", "CHECKPOINT_MARKER", "CONTROL"}
INCOMPLETE = {"INCOMPLETE", "INCOMPLETE_CASE"}
MAX_INPUT = 128 * 1024 * 1024


def require(ok, code):
    if not ok:
        raise ValueError(code)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_FIELD")
        result[key] = value
    return result


def read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_INPUT + 1)
    require(0 < len(raw) <= MAX_INPUT, "INPUT_SIZE_INVALID")
    return raw, json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                           parse_constant=lambda _: require(False, "NON_JSON_NUMBER"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identifier(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def count(value):
    return type(value) is int and value >= 0


def key_info(row):
    explicit = row.get("sourceTicketKey")
    title = row.get("groupChatName")
    keys, hints = set(), set()
    values = [m.group(1).upper() for m in TOKEN.finditer(title if isinstance(title, str) else "")]
    for value in values:
        if reconcile.ONES_DISPLAY_ID_RE.fullmatch(value):
            hints.add(value)
        elif reconcile.EXTERNAL_TICKET_RE.fullmatch(value):
            keys.add(value)
    if isinstance(explicit, str) and explicit.strip():
        normalized = reconcile.normalize_source_key(explicit)
        # Do not silently fix embedded whitespace, or infer a key from an invalid
        # maintained explicit field. Preserve the original and require review.
        if not re.fullmatch(r"(?:[A-Za-z0-9]+-[0-9]+|\[[A-Za-z0-9]+-[0-9]+\]|【[A-Za-z0-9]+-[0-9]+】)",
                            explicit.strip()):
            return None, "INVALID_EXPLICIT_KEY", sorted(hints), sorted(keys)
        if reconcile.ONES_DISPLAY_ID_RE.fullmatch(normalized):
            hints.add(normalized)
        elif reconcile.EXTERNAL_TICKET_RE.fullmatch(normalized):
            keys.add(normalized)
            return normalized, "EXPLICIT", sorted(hints), sorted(keys)
        else:
            return None, "INVALID_EXPLICIT_KEY", sorted(hints), sorted(keys)
    elif explicit is not None and not isinstance(explicit, str):
        return None, "INVALID_EXPLICIT_KEY", sorted(hints), sorted(keys)
    if len(keys) == 1:
        return next(iter(keys)), "TITLE_UNIQUE", sorted(hints), sorted(keys)
    return None, ("AMBIGUOUS_KEY" if keys else "YF_ONLY" if hints else "MISSING_KEY"), sorted(hints), sorted(keys)


def build(plan, snapshot):
    require(isinstance(plan, dict) and plan.get("schema") == PLAN and
            identifier(plan.get("rootId")) and identifier(plan.get("person"))
            and isinstance(plan.get("weeks"), list), "PLAN_INVALID")
    start, end = day(plan.get("from")), day(plan.get("to"))
    require(start is not None and end is not None and start <= end, "PLAN_WINDOW_INVALID")
    starts = []
    cursor = start - timedelta(days=start.weekday())
    while cursor <= end:
        starts.append(cursor)
        require(len(starts) <= 520, "PLAN_WINDOW_TOO_WIDE")
        cursor += timedelta(days=7)
    require(all(isinstance(w, dict) for w in plan["weeks"]) and
            [day(w.get("weekStart")) for w in plan["weeks"]] == starts, "PLAN_WEEK_COVERAGE_INVALID")
    table_ids = [w.get("tableId") for w in plan["weeks"]]
    require(all(t is None or identifier(t) for t in table_ids)
            and len({t for t in table_ids if t is not None}) == sum(t is not None for t in table_ids),
            "PLAN_TABLE_ID_INVALID")
    require(isinstance(snapshot, dict) and snapshot.get("schema") == SNAPSHOT
            and isinstance(snapshot.get("tables"), list), "SNAPSHOT_INVALID")
    by_week = defaultdict(list)
    all_rows, coverage = [], []
    for i, table in enumerate(snapshot["tables"]):
        require(isinstance(table, dict) and isinstance(table.get("pages"), list), "TABLE_SHAPE_INVALID")
        for page_index, page in enumerate(table["pages"]):
            require(isinstance(page, dict) and isinstance(page.get("rows"), list), "PAGE_SHAPE_INVALID")
            for j, row in enumerate(page["rows"]):
                all_rows.append({"tableIndex": i, "pageIndex": page_index, "rowIndex": j,
                                 "tableId": table.get("tableId"), "raw": row})
        by_week[day(table.get("weekStart"))].append(i)

    verified = {}
    for week, table_id in zip(starts, table_ids):
        candidates = by_week.get(week, [])
        lo, hi = max(week, start), min(week + timedelta(days=6), end)
        status = "MISSING_WEEK"
        if candidates:
            status = "UNVERIFIED"
            if len(candidates) == 1 and table_id is not None:
                i = candidates[0]
                t = snapshot["tables"][i]
                pages = t["pages"]
                total = sum(len(p["rows"]) for p in pages)
                read_ids = [p.get("readId") for p in pages]
                ids = [r.get("recordId") if isinstance(r, dict) else None
                       for p in pages for r in p["rows"]]
                same_scope = (t.get("rootId") == plan["rootId"] and t.get("tableId") == table_id
                              and day(t.get("queryFrom")) == lo and day(t.get("queryTo")) == hi
                              and t.get("queryPerson") == plan["person"])
                page_chain = (bool(pages) and all(
                    type(p.get("index")) is int and p["index"] == n and
                    p.get("hasMore") is (n < len(pages)) and
                    (bool(p["rows"]) or n == len(pages) == 1)
                    for n, p in enumerate(pages, 1))
                    and all(identifier(x) for x in read_ids) and len(set(read_ids)) == len(read_ids))
                row_ids = all(identifier(x) for x in ids) and len(set(ids)) == len(ids)
                if (same_scope and t.get("readStatus") == "READ_COMPLETE"
                        and identifier(t.get("readProofId")) and count(t.get("totalRows"))
                        and count(t.get("pageCount")) and t["totalRows"] == total
                        and t["pageCount"] == len(pages) and page_chain and row_ids):
                    status = "VERIFIED_ZERO" if not total else "CAPTURE_COMPLETE"
                    verified[i] = (lo, hi)
        observed_rows = sum(len(p["rows"]) for i in candidates for p in snapshot["tables"][i]["pages"])
        coverage.append({"weekStart": week.isoformat(), "tableId": table_id, "status": status,
                         "observedRows": observed_rows, "observedTableCount": len(candidates)})
    unexpected = sum(len(indices) for w, indices in by_week.items() if w not in starts)
    # Duplicate external keys must block all claims, even if a competing row
    # failed another validation. Never drop the rows to deduplicate the archive.
    key_counts = Counter()
    for entry in all_rows:
        row = entry["raw"]
        key, derivation, hints, claims = key_info(row) if isinstance(row, dict) else (None, "INVALID_ROW", [], [])
        entry.update(sourceTicketKey=key, keyDerivation=derivation, manualOnesHints=hints,
                     possibleExternalClaims=claims)
        key_counts.update(claims)
    review = []
    for entry in all_rows:
        raw = entry["raw"]
        table_index = entry["tableIndex"]
        label = None
        reason = None
        if not isinstance(raw, dict) or not identifier(raw.get("recordId")):
            label = "INVALID_ROW"
        elif table_index not in verified or ("sourceTable" in raw and
                                            raw["sourceTable"] != entry["tableId"]):
            label = "UNVERIFIED_SOURCE"
        elif not isinstance(raw.get("caseStatus"), str):
            label = "UNCONFIRMED"
        elif raw.get("caseStatus") in CONTROL:
            label = "CONTROL"
        elif raw.get("caseStatus") in INCOMPLETE:
            label = "INCOMPLETE"
        elif raw.get("caseStatus") != "CONFIRMED_REAL_CASE":
            label = "UNCONFIRMED"
        else:
            when = day(raw.get("date"))
            lo, hi = verified[table_index]
            if when is None or ("dateDisplay" in raw and day(raw["dateDisplay"]) != when):
                label = "DATE_CONFLICT"
            elif not lo <= when <= hi:
                label = "OUTSIDE_WINDOW"
            elif not all(isinstance(raw.get(f), list) and all(identifier(x) for x in raw[f])
                         for f in ("handlerPersons", "dutyPersons", "contactPersons")):
                label = "INCOMPLETE"
            elif ((raw.get("remarks") is not None and not isinstance(raw["remarks"], str))
                  or not isinstance(raw.get("groupChatName"), str)):
                label = "INCOMPLETE"
            else:
                handlers = raw["handlerPersons"]
                owners = handlers or raw["dutyPersons"]
                if owners != [plan["person"]]:
                    label = "OTHER_OR_AMBIGUOUS_OWNER"
                elif entry["sourceTicketKey"] and key_counts[entry["sourceTicketKey"]] > 1:
                    label = "DUPLICATE_KEY"
                elif not entry["sourceTicketKey"]:
                    label = entry["keyDerivation"]
                else:
                    label = "UNIQUE_KEY"
                    reason = ("WAIT_SOURCE_AND_ONES_VERIFICATION" if handlers == [plan["person"]]
                              and confirmed_two_section_proposal(raw.get("remarks") or "") is not None
                              else "REMARKS_OR_PRIMARY_HANDLER_NOT_READY")
        entry["category"] = label
        entry["externalKeyConflict"] = any(key_counts[k] > 1 for k in entry["possibleExternalClaims"])
        if reason:
            review.append({"rowRef": [entry["tableIndex"], entry["pageIndex"], entry["rowIndex"]],
                           "status": reason})
    categories = dict(sorted(Counter(r["category"] for r in all_rows).items()))
    coverage_complete = (not unexpected and all(c["status"] in {"VERIFIED_ZERO", "CAPTURE_COMPLETE"}
                                                for c in coverage))
    fidelity_errors = sum(categories.get(k, 0) for k in
                          ("INVALID_ROW", "UNVERIFIED_SOURCE", "DATE_CONFLICT", "OUTSIDE_WINDOW",
                           "OTHER_OR_AMBIGUOUS_OWNER"))
    fidelity_errors += sum(r["category"] == "INCOMPLETE" and
                           r["raw"].get("caseStatus") == "CONFIRMED_REAL_CASE" for r in all_rows)
    complete = coverage_complete and not fidelity_errors
    for candidate in review:
        if candidate["status"] == "WAIT_SOURCE_AND_ONES_VERIFICATION" and not complete:
            candidate["status"] = "WAIT_COMPLETE_FIDELITY"
    require(sum(categories.values()) == len(all_rows), "COUNT_INVARIANT_FAILED")
    # A complete capture is not independently authenticated source authority.
    # The separate preview may only inspect a unique row after a fresh ONES proof.
    return {"schema": ARCHIVE, "sourceAuthority": "DECLARED_NOT_INDEPENDENTLY_VERIFIED",
            "mode": "LOCAL_ARCHIVE_ONLY", "coverageComplete": coverage_complete,
            "fidelityComplete": complete,
            "coverage": coverage, "unexpectedTableCount": unexpected,
            "rawRowCount": len(all_rows), "categories": categories, "rows": all_rows,
            "declaredConfirmedRowCount": sum(isinstance(r["raw"], dict) and
                r["raw"].get("caseStatus") == "CONFIRMED_REAL_CASE" for r in all_rows),
            "duplicateKeyCount": sum(n > 1 for n in key_counts.values()),
            "review": review, "verifiedPreview": [], "writeJobs": 0}


def write_atomic(path, payload):
    stage = path.with_suffix(path.suffix + ".part")
    with stage.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    # The output directory was exclusively created for this invocation.
    os.replace(stage, path)


def persist(output, plan_bytes, source_bytes, archive, *, extras=(), extra_summary=None):
    """Persist the exact validated inputs once; the receipt must be written last."""
    archive["planSha256"] = sha(plan_bytes)
    archive["rawSnapshotSha256"] = sha(source_bytes)
    wire = json.dumps(archive, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")
    summary = {k: archive[k] for k in ("rawRowCount", "categories", "coverageComplete", "fidelityComplete",
                                       "duplicateKeyCount", "writeJobs", "rawSnapshotSha256")}
    summary.update(archiveSha256=sha(wire), verifiedPreviewCount=0,
                   status="ARCHIVE_COMPLETE" if archive["fidelityComplete"] else "ARCHIVE_PARTIAL")
    if extra_summary:
        require(not (summary.keys() & extra_summary.keys()), "RECEIPT_FIELD_CONFLICT")
        summary.update(extra_summary)
    files = [("plan.original.json", plan_bytes), ("snapshot.original.json", source_bytes),
             ("history.archive.json", wire), *extras,
             ("archive.receipt.json", json.dumps(summary, sort_keys=True).encode("utf-8"))]
    require(len({n for n, _ in files}) == len(files), "ARCHIVE_FILENAME_CONFLICT")
    require(all(Path(n).name == n and n.endswith(".json") for n, _ in files), "ARCHIVE_FILENAME_INVALID")
    output.mkdir(exist_ok=False)
    for name, raw in files:
        write_atomic(output / name, raw)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New private directory; never a live inbox")
    args = parser.parse_args(argv)
    try:
        plan_bytes, plan = read(args.plan)
        source_bytes, source = read(args.snapshot)
        archive = build(plan, source)
        summary = persist(args.output, plan_bytes, source_bytes, archive)
        print(json.dumps(summary, sort_keys=True))
        return 0 if archive["fidelityComplete"] else 3
    except (ValueError, OSError, TypeError, KeyError, OverflowError):
        print("HISTORY_ARCHIVE_REJECTED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
