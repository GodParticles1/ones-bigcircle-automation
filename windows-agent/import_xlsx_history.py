"""Offline selected weekly XLSX reconciliation; no Relay, writes or native ID claims."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import re
import zipfile

from openpyxl import load_workbook
from build_history_archive import key_info, require, sha, write_atomic, confirmed_two_section_proposal

SCHEMA = "ones.xlsx-weekly-history-reconciliation/v1"
HEADERS = ("日期", "值班人", "处理人", "对接人", "群聊(方便跟踪)", "备注")
LEGACY_HEADERS = ("日期", "值班人", "处理人", "对接人", "群聊名称", "备注")
BEIJING = timezone(timedelta(hours=8))
TIMESTAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2})?")
MAX_XLSX = 128 * 1024 * 1024


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def parse_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_source_day(value):
    """Exact legacy date display; never change the stored source text."""
    parsed = parse_day(value)
    if parsed is not None or not isinstance(value, str):
        return parsed
    match = re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日", value)
    if match is None:
        return None
    try:
        return date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def week_bounds(name):
    m = re.fullmatch(r"ZXD([0-9]{6})-([0-9]{6})", name)
    require(m is not None, "WEEK_NAME_INVALID")
    start, end = (datetime.strptime("20"+part, "%Y%m%d").date() for part in m.groups())
    require(start.weekday() == 0 and end == start + timedelta(days=6), "WEEK_NAME_RANGE_INVALID")
    return start, end


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def classify(sheet_rows, source_sha, person, lower, cutoff):
    entries = []
    all_claims = Counter()
    selected = [(part[0], part[1], part[2] if len(part) == 3 else HEADERS) for part in sheet_rows]
    for name, rows, headers in selected:
        require(headers in (HEADERS, LEGACY_HEADERS), "EXACT_COLUMNS_REQUIRED")
        start, end = week_bounds(name)
        for number, values in rows:
            require(len(values) == len(HEADERS), "ROW_SHAPE_MISMATCH")
            require(all(v is None or isinstance(v, str) for v in values), "SOURCE_VALUE_TYPE_UNSUPPORTED")
            d, duty, handler, contact, group, remarks = values
            raw_digest = sha(wire(values))
            row_ref = {"workbookSha256": source_sha, "sheet": name, "row": number, "rowSha256": raw_digest}
            record = {"rowRef": row_ref, "localRecordId": sha(wire(row_ref)),
                      "nativeRecordId": None, "nativeTableId": None, "dateOriginal": d}
            when = parse_source_day(d)
            scope_date = (when is not None and start <= when <= end and lower <= when <= cutoff.date())
            record["dateScope"] = "IN_WINDOW_DATE" if scope_date else "DATE_INVALID_OR_OUTSIDE"
            key, derivation, hints, claims = key_info({"groupChatName": group, "sourceTicketKey": None})
            control = all(blank(x) for x in (handler, contact, group)) and isinstance(remarks, str) and "CHECKPOINT_MARKER" in remarks
            # A partly populated row can still claim an external key. Do not
            # promote a complete row when that competing source is incomplete.
            if not control:
                all_claims.update(claims)
            if control:
                record.update(kind="CHECKPOINT_MARKER", category="CHECKPOINT_MARKER",
                              checkpointTimestamps=TIMESTAMP.findall(remarks))
                if duty == person:
                    record["rawCells"] = dict(zip(headers, values))
            elif all(blank(x) for x in values):
                record.update(kind="EMPTY", category="EMPTY")
            elif not blank(group) and not blank(remarks) and not blank(handler):
                record["kind"] = "WORKBOOK_CASE_ROW"
                if handler != person:
                    record["category"] = "OTHER_OR_AMBIGUOUS_HANDLER"
                else:
                    record.update(rawCells=dict(zip(headers, values)), sourceTicketKey=key,
                                  keyDerivation=derivation, manualOnesHints=hints,
                                  possibleExternalClaims=claims, category="PENDING_CLASSIFICATION",
                                  remarksSha256=sha(remarks.encode("utf-8")),
                                  twoSectionProposalAvailable=confirmed_two_section_proposal(remarks) is not None)
            else:
                record.update(kind="INCOMPLETE_OR_OTHER", category="INCOMPLETE_OR_OTHER")
                if handler == person:
                    record["rawCells"] = dict(zip(headers, values))
            entries.append(record)
    for r in entries:
        if r["category"] != "PENDING_CLASSIFICATION":
            continue
        when = parse_source_day(r["dateOriginal"])
        if r["dateScope"] != "IN_WINDOW_DATE":
            r["category"] = "OUTSIDE_OR_UNKNOWN_DATE"
        elif when == cutoff.date():
            # This export contains only local calendar dates, not row instants.
            r["category"] = "CUTOFF_INTRADAY_UNVERIFIED"
        elif r["sourceTicketKey"] is None:
            r["category"] = r["keyDerivation"]
        elif any(all_claims[k] > 1 for k in r["possibleExternalClaims"]):
            r["category"] = "DUPLICATE_OR_CONFLICTING_KEY"
        else:
            r["category"] = "UNIQUE_EXTERNAL_KEY_WAIT_ONES"
    summaries = []
    for name, rows, headers in selected:
        records = [r for r in entries if r["rowRef"]["sheet"] == name]
        categories = Counter(r["category"] for r in records)
        target_cases = [r for r in records if r["kind"] == "WORKBOOK_CASE_ROW" and "rawCells" in r]
        # Non-target rows have local source locators/digests, never their business content.
        summaries.append({"sheet": name, "sourceRows": len(rows), "retainedLocators": len(records),
                          "workbookCaseRows": sum(r["kind"] == "WORKBOOK_CASE_ROW" for r in records),
                          "targetCaseRows": len(target_cases), "targetRowsWithExactRawCells": len(target_cases),
                          "checkpointRows": categories["CHECKPOINT_MARKER"], "emptyRows": categories["EMPTY"],
                          "otherOrAmbiguousHandlerRows": categories["OTHER_OR_AMBIGUOUS_HANDLER"],
                          "outsideOrUnknownDateRows": sum(r["dateScope"] != "IN_WINDOW_DATE" for r in records),
                          "uniqueExternalKeyCandidates": categories["UNIQUE_EXTERNAL_KEY_WAIT_ONES"],
                          "targetMissingKeyRows": categories["MISSING_KEY"], "targetYfOnlyRows": categories["YF_ONLY"],
                          "targetDuplicateOrConflictRows": categories["DUPLICATE_OR_CONFLICTING_KEY"],
                          "targetIntradayUnverifiedRows": categories["CUTOFF_INTRADAY_UNVERIFIED"],
                          "targetNeedsKeyOrScopeReview": len(target_cases)-categories["UNIQUE_EXTERNAL_KEY_WAIT_ONES"],
                          "strictTwoSectionAvailable": sum(r["twoSectionProposalAvailable"] for r in target_cases),
                          "actualOnesMatches": 0, "categories": dict(sorted(categories.items()))})
        require(sum(categories.values()) == len(rows), "XE_ROW_COUNT_MISMATCH")
    return entries, summaries


def load_selected(raw, names, *, allow_legacy=False, with_headers=False):
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        parts = archive.infolist()
        require(len(parts) <= 10000 and sum(p.file_size for p in parts) <= 1024*1024*1024 and
                not any("externallinks/" in p.filename.lower() or "vbaproject" in p.filename.lower()
                        for p in parts), "XLSX_UNSUPPORTED_CONTENT")
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        require(len(names) == len(set(names)) and all(book.sheetnames.count(n) == 1 for n in names),
                "EXACT_SHEET_REQUIRED")
        result = []
        for name in names:
            sheet = book[name]
            require(sheet.sheet_state == "visible", "TARGET_SHEET_HIDDEN")
            # Some native exports declare A1:A1 although real cells extend further.
            sheet.reset_dimensions()
            rows = sheet.iter_rows()
            first = next(rows, ())
            headers = tuple(c.value for c in first)
            require(headers == HEADERS or (allow_legacy and headers == LEGACY_HEADERS), "EXACT_COLUMNS_REQUIRED")
            values = []
            for number, row in enumerate(rows, 2):
                require(len(row) <= len(HEADERS), "ROW_EXTRA_COLUMNS")
                require(not any(c.data_type in {"f", "e"} for c in row), "FORMULA_OR_ERROR_IN_SOURCE")
                vals = [c.value for c in row] + [None] * (len(HEADERS)-len(row))
                values.append((number, vals))
            result.append((name, values, headers) if with_headers else (name, values))
        return result
    finally:
        book.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xlsx", type=Path, required=True)
    parser.add_argument("--sheet", action="append", required=True)
    parser.add_argument("--person", required=True)
    parser.add_argument("--from-date", required=True)
    parser.add_argument("--cutoff", required=True)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        lower = parse_day(args.from_date)
        cutoff = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00"))
        require(lower is not None and cutoff.utcoffset() is not None, "SCOPE_DATE_INVALID")
        cutoff = cutoff.astimezone(BEIJING)
        require(lower <= cutoff.date(), "SCOPE_DATE_INVALID")
        require(len(args.sheet) == 2, "TWO_EXACT_WEEKS_REQUIRED")
        first, second = [week_bounds(n) for n in args.sheet]
        require(first[0] == lower and first[1]+timedelta(days=1) == second[0]
                and second[0] <= cutoff.date() <= second[1], "TWO_WEEK_WINDOW_MISMATCH")
        with args.xlsx.open("rb") as f:
            raw = f.read(MAX_XLSX+1)
        digest = sha(raw)
        require(0 < len(raw) <= MAX_XLSX and digest == args.expected_sha.lower(), "XLSX_BYTES_MISMATCH")
        rows = load_selected(raw, args.sheet)
        entries, summaries = classify(rows, digest, args.person, lower, cutoff)
        archive = {"schema": SCHEMA, "sourceAuthority": "USER_EXPORTED_XLSX_NATIVE_IDS_UNAVAILABLE",
                   "sourceWorkbookSha256": digest, "sourceWorkbookBytes": len(raw),
                   "identityKind": "WORKBOOK_SHA256_SHEET_ROW_ROW_SHA256", "scopePerson": args.person,
                   "scanWindow": {"from": lower.isoformat(), "toCutoff": cutoff.isoformat()},
                   "intradayRowTimesAvailable": False, "sourceSheets": args.sheet,
                   "sourceRows": len(entries), "sheets": summaries, "rows": entries,
                   "verifiedOnesMatches": 0, "writeJobs": 0}
        data = wire(archive)
        receipt = {"sourceWorkbookSha256": digest, "sourceWorkbookBytes": len(raw),
                   "archiveSha256": sha(data), "archiveBytes": len(data), "sheets": summaries,
                   "sourceRows": len(entries), "retainedLocators": len(entries),
                   "nativeIdsAvailable": False, "verifiedOnesMatches": 0, "writeJobs": 0}
        args.output.mkdir(exist_ok=False)
        write_atomic(args.output/"two-week-reconciliation.json", data)
        write_atomic(args.output/"receipt.json", wire(receipt))
        print(json.dumps(receipt, sort_keys=True))
        return 0
    except (ValueError, OSError, KeyError, TypeError, OverflowError, zipfile.BadZipFile):
        print("XLSX_RECONCILIATION_BLOCKED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
