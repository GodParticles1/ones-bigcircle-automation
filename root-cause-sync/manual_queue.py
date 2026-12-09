"""Build a local manual ONES queue from an Excel workbench preview and verified reads."""
import argparse
from contextlib import closing
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from batch_page import page_model
from batch_preview import collect, inspect_image, paired_preview, required, scope_key
from plan import CASE_FEED_SCHEMA

TOKEN = r"[A-Za-z0-9_-]{1,128}"
TICKET = r"[A-Za-z][A-Za-z0-9_-]*-[0-9]+"
HEX = r"[0-9a-f]{64}"


def read_json(path):
    limit = 128 * 1024 * 1024
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    required(len(data) <= limit, "LOCAL_INPUT_TOO_LARGE")
    return json.loads(data)


def excel_feed(preview):
    required(preview.get("schema") == "ones.local-history-workbench/v1", "EXCEL_PREVIEW_REQUIRED")
    baseline = [s for s in preview["snapshots"] if s.get("kind") == "XLSX_BASELINE"]
    required(len(baseline) == 1, "ONE_EXCEL_BASELINE_REQUIRED")
    person, source_sha = baseline[0]["scopePerson"], baseline[0]["sourceSha256"]
    required(isinstance(person, str) and person.strip() and re.fullmatch(HEX, source_sha), "EXCEL_SOURCE_SCOPE_REQUIRED")
    cases = []
    for row in preview["rows"]:
        obs = row.get("current")
        if row.get("status") != "SOURCE_ID_PENDING" or not obs or obs.get("sourceKind") != "XLSX_BASELINE":
            continue
        key = obs.get("externalKey")
        if obs.get("category") != "UNIQUE_EXTERNAL_KEY_WAIT_ONES" or not key or obs.get("externalClaims") != [key]:
            continue
        cells, ref = obs["body"], obs["sourceRef"]
        required(isinstance(cells, dict) and cells.get("处理人") == person and
                 ref.get("workbookSha256") == source_sha and re.fullmatch(HEX, obs["localId"]), "EXCEL_ROW_SCOPE_MISMATCH")
        day = obs.get("date")
        legacy = re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日", day or "")
        normalized = date(*(int(k) for k in legacy.groups())) if legacy else date.fromisoformat(day)
        cases.append(dict(localCaseId=obs["localId"], sourceTicketKey=key, caseStatus="CONFIRMED_REAL_CASE",
                          date=normalized.isoformat(), handlerPersons=[person], dutyPersons=[],
                          remarks=cells.get("备注") or ""))
    return dict(schema=CASE_FEED_SCHEMA, complete=True, exportedCaseCount=len(cases), cases=cases)


def detail_url(template, origin, team, ticket):
    expected, link = urlsplit(origin), urlsplit(template)
    required(expected.scheme == "https" and expected.geturl() == expected.scheme + "://" + expected.netloc
             and link.scheme == expected.scheme and link.netloc == expected.netloc and not expected.username
             and not expected.password and not link.query and re.fullmatch(r"[!-~]+", template)
             and "\\" not in template and "%" not in template and re.fullmatch(TOKEN, team)
             and re.fullmatch(TICKET, ticket), "NORMAL_ONES_DETAIL_TEMPLATE_REQUIRED")
    route = link.fragment if link.path == "/project/" else link.path if not link.fragment else ""
    required(re.fullmatch(r"/team/" + re.escape(team) + r"/(?:" + TOKEN + r"/)*issue/\{ticket\}/?", route)
             and template.count("{ticket}") == 1, "NORMAL_ONES_DETAIL_TEMPLATE_REQUIRED")
    return template.replace("{ticket}", ticket)


def pending_in_ledger(path):
    if path is None:
        return set()
    required(path.is_file(), "OPERATION_LEDGER_REQUIRED")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return set(db.execute("SELECT task, field FROM desired WHERE job IS NOT NULL AND verified = 0"))


def has_native_intent(directory, origin, task, field):
    if not directory:
        return False
    key = sha256(json.dumps([origin, task, field], separators=(",", ":")).encode()).hexdigest()
    log = directory / (key + ".jsonl")
    if not log.exists():
        return False
    try:
        with log.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384 or not raw.endswith(b"\n"):
            return True
        entries = [json.loads(line) for line in raw.splitlines()]
        return not entries or entries[-1].get("stage") != "SAVE_READ_BACK"
    except (OSError, ValueError, TypeError, AttributeError):
        return True


def queue_model(preview, snapshots, grant, job, template, ledger=None, journal=None):
    feed = excel_feed(preview)
    report = paired_preview({**snapshots, "feed":feed}, grant, job)
    model = page_model(feed, snapshots, report)
    scope, = snapshots["scopes"]
    origin, team, field = snapshots["sourceOrigin"], scope["teamUuid"], scope["rootCauseFieldId"]
    key = scope_key(scope)
    roster, _, jobs = collect(snapshots["after"]["jobs"], {key:field})
    by_display = {entry[0]:uuid for uuid,entry in roster.items() if entry[1] == model["owner"]}
    pending = pending_in_ledger(ledger)
    queue = []
    for row in model["rows"]:
        task = by_display.get(row["id"])
        if not row["date"] or not task or row["reason"] in {"REASSIGNED", "AMBIGUOUS_IDENTITY", "MISSING_ON_RECHECK",
                "NO_SOURCE_CASE", "CONFLICTING_SOURCE_CASES", "SOURCE_DATE_UNVERIFIED", "SOURCE_HANDLER_MISMATCH"}:
            continue
        image = inspect_image(snapshots["after"]["proofs"], task, roster[task], field, jobs[key][0])
        if image is None:
            continue
        url = detail_url(template, origin, team, row["id"])
        target = row.get("nativeTarget")
        if (task, field) in pending or has_native_intent(journal, origin, task, field):
            state = "PENDING"
        elif row["reason"] in {"FIELD_CHANGED", "FIELD_UNVERIFIED"}:
            state = "STALE"
        elif target:
            state = "REVIEW"
        elif row["reason"] == "UNCHANGED":
            state = "SAME"
        else:
            state = "INCOMPLETE"
        queue.append(dict(id=row["id"], date=row["date"], url=url, state=state, current=row.get("current"),
                          desired=target["desired"] if state == "REVIEW" else None, task=task,
                          field=field, digest=image["digest"]))
    return dict(owner=model["owner"], name=model["name"], rows=queue)


def write_queue(model, path):
    template = Path(__file__).with_name("manual_queue.html").read_text(encoding="utf-8")
    projection = json.dumps(model, ensure_ascii=True).replace("<", "\\u003c")
    with path.open("x", encoding="utf-8") as stream:
        stream.write(template.replace("__MODEL__", projection))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--excel-preview", required=True, type=Path)
    parser.add_argument("--field-receipts", required=True, type=Path)
    parser.add_argument("--self-grant", required=True, type=Path)
    parser.add_argument("--self-job", required=True, type=Path)
    parser.add_argument("--ones-detail-template", required=True)
    parser.add_argument("--operation-ledger", type=Path)
    parser.add_argument("--native-journal", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        required(args.output.suffix.lower() == ".html" and
                 (args.native_journal is None or args.native_journal.is_dir()), "LOCAL_QUEUE_PATH_INVALID")
        model = queue_model(read_json(args.excel_preview), read_json(args.field_receipts),
                            args.self_grant, args.self_job, args.ones_detail_template,
                            args.operation_ledger, args.native_journal)
        write_queue(model, args.output)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, sqlite3.Error) as err:
        reason = str(err)
        parser.exit(1, "Queue preview blocked: " +
                    (reason if re.fullmatch(r"[A-Z_]{3,80}", reason) else "INVALID_LOCAL_INPUT") + "\n")
    print(json.dumps({"manualQueueRows":len(model["rows"]), "writeJobs":0}))


if __name__ == "__main__":
    main()
