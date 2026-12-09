"""Offline owner-scoped preview over completed, trusted local Bridge receipts. Never enqueues jobs."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

from plan import load_json, unique_index, validate_case_feed
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconciliation"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "root-cause"))
import extract
import reconcile

SCOPE = ("teamUuid", "projectUuid", "issueTypeUuid", "assigneeDepartmentUuid")


def required(test, reason):
    if not test:
        raise ValueError(reason)


def scope_key(scope):
    return tuple(scope[k] for k in SCOPE)


def substantive(value):
    placeholder = re.fullmatch(r"(?:无|暂无|不详|未知|待定|待补充|待确认|未填写|无解决方案|暂无解决办法|N/?A|TBD|TODO|[-—.?？]+)[。.]?", value.strip(), re.I)
    return not placeholder and not extract.uncertainty_cues(value)


def proposals(feed):
    cases = validate_case_feed(feed)
    unique_index(cases, "localCaseId", "CASE")
    by_key = defaultdict(list)
    for case in cases:
        key = case.get("sourceTicketKey")
        if not isinstance(key, str) or not reconcile.EXTERNAL_TICKET_RE.fullmatch(key) or reconcile.ONES_DISPLAY_ID_RE.fullmatch(key):
            continue
        # Count even an unconfirmed or incomplete second claim against this same ticket.
        lines = [s.strip() for s in case["remarks"].splitlines() if s.strip()]
        sections = extract.extract_sections(case["remarks"])
        proposed = None
        if len(lines) == len(sections) == 2:
            root, solution = sections
            if (root["label"] in extract.ROOT_LABELS and solution["label"] in {"解决办法", "解决方案"}
                    and all(re.fullmatch(re.escape(s["label"]) + r"\s*[:：]\s*" + re.escape(s["text"]), line)
                            for line, s in zip(lines, sections))
                    and extract.classify_remarks(lines[0])["rootCauseState"] == "CONFIRMED"
                    and all(substantive(section["text"]) for section in sections)):
                proposed = "根因：" + root["text"] + "\n解决办法：" + solution["text"]
        by_key[key].append(proposed)
    return by_key


def collect(jobs, fields):
    rows, seen_jobs, scopes = {}, {}, {}
    duplicates = 0
    for job in jobs:
        inv = job["result"]
        ident = job["jobId"]
        scope = scope_key(inv["scope"])
        required(ident and job["executorId"] and job["jobType"] == "ONES_INVENTORY_READ" and
                 scope in fields and job["state"] == "INVENTORY_VERIFIED" and inv["relayJobId"] == ident
                 and inv["ok"] is True and inv["readOnly"] is True, "INVENTORY_BINDING_INVALID")
        errors, _, _ = reconcile.validate_inventory(inv)
        pages = inv["pages"]
        required(not errors and inv["queryMode"] == "page_native_cursor_pagination_limit_10000_50"
                 and inv["pageCount"] == len(pages) > 0 and inv["httpStatuses"] == [200]*len(pages),
                 "INCOMPLETE_INVENTORY")
        pos, cursor, cursors = 0, None, set()
        for n, p in enumerate(pages, 1):
            required(p["pageNumber"] == n and p["totalCount"] == inv["ticketCount"] and p["startPos"] == pos
                     and p["cursorIn"] == cursor and p["httpStatus"] == 200 and 0 <= p["pageCount"] <= 50
                     and p["hasNextPage"] is (n < len(pages)), "PAGE_CHAIN_INVALID")
            pos += p["pageCount"]
            cursor = p["endCursor"]
            required(p["endPos"] == pos and (n == len(pages) or
                     (p["pageCount"] and cursor and cursor not in cursors)), "PAGE_CHAIN_INVALID")
            cursors.add(cursor)
        required(pos == inv["ticketCount"], "PAGE_POSITION_MISMATCH")
        if ident in seen_jobs:
            required(job == seen_jobs[ident], "JOB_RECEIPT_CHANGED")
            duplicates += len(inv["tickets"])
            continue
        required(scope not in scopes, "AMBIGUOUS_SCOPE_SNAPSHOT")
        finished = datetime.fromisoformat(inv["relayExecutedAt"].replace("Z", "+00:00"))
        required(finished.utcoffset() is not None, "INVALID_SCAN_TIME")
        scopes[scope] = (ident, job["executorId"], finished)
        seen_jobs[ident] = job
        for t in inv["tickets"]:
            uid = t["onesTaskUuid"]
            required(uid and t["onesDisplayId"] and t["project"]["uuid"] == scope[1], "INCOMPLETE_TARGET")
            row = (t["onesDisplayId"], (t.get("assignee") or {}).get("uuid"), t.get("sourceTicketKey"), scope)
            if uid in rows:
                previous = rows[uid]
                other_scope = previous[3]
                required(previous[:3] == row[:3] and other_scope[:3] == scope[:3]
                         and fields[other_scope] == fields[scope], "AMBIGUOUS_TASK_UUID")
                duplicates += 1
                # Overlapping department inventories can return the same task. Use a stable proof scope.
                if other_scope < scope:
                    continue
            rows[uid] = row
    required(scopes.keys() == fields.keys(), "MISSING_SCOPE")
    return rows, duplicates, scopes


def inspect_image(proofs, uid, row, field, job_id):
    matches = [p for p in proofs if p.get("taskUuid") == uid]
    if len(matches) != 1 or matches[0].get("inventoryJobId") != job_id:
        return None
    p = matches[0]
    display, owner, _, scope = row
    b, img = p.get("binding", {}), p.get("image", {})
    if (b.get("taskUuid") == b.get("resolvedTaskUuid") == uid and b.get("accountUuid") == b.get("assigneeUuid") == owner
            and b.get("teamUuid") == scope[0] and b.get("projectUuid") == scope[1] and b.get("issueTypeUuid") == scope[2]
            and b.get("fieldId") == field and img.get("status") == "FIELD_IMAGE_VERIFIED"
            and img.get("displayId") == b.get("displayId") == display
            and img.get("rawState") in ("NULL","EMPTY_STRING","NONEMPTY_STRING")
            and img.get("representation") in ("SCALAR","VALUE_OBJECT") and re.fullmatch("[0-9a-f]{64}", img.get("digest",""))):
        return img
    return None


def section_changes(proof, field_job, uid, field, executor, proposed):
    """Compare plain canonical sections only after reproducing the bound field image."""
    if not isinstance(field_job, dict):
        return None
    result = field_job.get("result") or {}
    if not isinstance(result, dict):
        return None
    rows = result.get("reads", [])
    if not (field_job.get("jobType") == "ONES_FIELD_READ" and field_job.get("state") == "FIELD_READ_VERIFIED"
            and field_job.get("executorId") == executor and field_job.get("jobId")
            and result.get("relayJobId") == field_job["jobId"] and result.get("readOnly") is True
            and field_job.get("payload") == {"fieldId":field, "onesTaskUuids":[uid]}
            and result.get("schema") == "ones.root-cause-field-read/v1alpha1"
            and result.get("status") == "FIELD_READ_VERIFIED" and result.get("ok") is True
            and result.get("complete") is True and result.get("fieldId") == field
            and isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)):
        return None
    row = rows[0]
    if row.get("status") != "READ_VERIFIED" or row.get("onesTaskUuid") != uid or row.get("fieldId") != field:
        return None
    value = row.get("value")
    if not isinstance(value, str):
        return None
    original = None if proof["rawState"] == "NULL" and value == "" else value
    stored = {"value":original} if proof["representation"] == "VALUE_OBJECT" else original
    if hashlib.sha256(json.dumps(stored, ensure_ascii=False, separators=(",",":")).encode()).hexdigest() != proof["digest"]:
        return None
    def sections(text):
        return re.fullmatch(r"根因：([^\r\n]+)\n解决办法：([^\r\n]+)", text)
    desired = sections(proposed)
    if not desired:
        return None
    # V1 saves a single paragraph. Recognize only the exact compact projection
    # of this same proposal, after reproducing the authoritative field digest.
    if value == proposed.replace("\n", "；", 1):
        return {"rootCause": "SAME", "solution": "SAME"}
    current = sections(value)
    if value and not current:
        return None
    return {name:("ADD" if not current else "SAME" if current[i] == desired[i] else "CHANGE")
            for i, name in enumerate(("rootCause","solution"), 1)}


def preview(doc, paired_ids=None, desired_review=False):
    owner = doc["ownerUuid"]
    required(isinstance(owner,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}",owner), "OWNER_ID_REQUIRED")
    fields = {scope_key(s): s["rootCauseFieldId"] for s in doc["scopes"]}
    required(fields and len(fields) == len(doc["scopes"]) and all(all(k) and v for k,v in fields.items()), "INVALID_SCOPES")
    old, repeats, first_jobs = collect(doc["before"]["jobs"], fields)
    new, latest_repeats, last_jobs = collect(doc["after"]["jobs"], fields)
    first_ids = {job[0] for job in first_jobs.values()}
    last_ids = {job[0] for job in last_jobs.values()}
    required(first_ids.isdisjoint(last_ids), "FRESH_SCAN_REQUIRED")
    required(max(job[2] for job in first_jobs.values()) < min(job[2] for job in last_jobs.values()),
             "SCAN_ORDER_INVALID")
    required(all(first_jobs[k][1] == last_jobs[k][1] for k in fields), "EXECUTOR_CHANGED")
    claims = proposals(doc["feed"])
    old_keys = Counter(r[2] for r in old.values())
    new_keys = Counter(r[2] for r in new.values())
    displays = Counter(r[0] for r in old.values())
    latest_displays = Counter(r[0] for r in new.values())
    items = []
    for uid, row in sorted(old.items()):
        display, assignee, key, scope = row
        if assignee != owner or (paired_ids is not None and uid not in paired_ids):
            continue
        changes = None
        metadata = {}
        current = new.get(uid)
        if not current:
            reason = "MISSING_ON_RECHECK"
        elif current[1] != owner:
            reason = "REASSIGNED"
        elif current != row or displays[display] != 1 or latest_displays[display] != 1:
            reason = "AMBIGUOUS_IDENTITY"
        elif not key or old_keys[key] != 1 or new_keys[key] != 1 or len(claims[key]) != 1 or not claims[key][0]:
            reason = "NO_UNIQUE_CONFIRMED_SOURCE"
            if paired_ids is not None and key and old_keys[key] == new_keys[key] == 1:
                if not claims[key]:
                    reason = "NO_SOURCE_CASE"
                elif len(claims[key]) > 1:
                    reason = "CONFLICTING_SOURCE_CASES"
        else:
            field = fields[scope]
            first = inspect_image(doc["before"]["proofs"], uid, row, field, first_jobs[scope][0])
            last = inspect_image(doc["after"]["proofs"], uid, current, field, last_jobs[scope][0])
            if not first or not last:
                reason = "FIELD_UNVERIFIED"
            elif first != last:
                reason = "FIELD_CHANGED"
            else:
                text = claims[key][0]
                stored = {"value":text} if last["representation"] == "VALUE_OBJECT" else text
                encoded = json.dumps(stored,ensure_ascii=False,separators=(",",":")).encode()
                reason = "UNCHANGED" if hashlib.sha256(encoded).hexdigest() == last["digest"] else "PREVIEW_ONLY"
                if paired_ids is not None:
                    changes = section_changes(last, doc["after"].get("fieldJobs", {}).get(uid),
                                              uid, field, last_jobs[scope][1], text)
                    if changes is None:
                        reason = "SECTION_DIFF_UNVERIFIED"
                    elif all(change == "SAME" for change in changes.values()):
                        reason = "UNCHANGED"
                    if desired_review and changes is not None:
                        from desired_state import digest
                        compact = text.replace("\n", "\uff1b", 1)
                        metadata["desiredReview"] = dict(taskUuid=uid, rawState=last["rawState"],
                            representation=last["representation"], executorId=last_jobs[scope][1],
                            desiredSha256=hashlib.sha256(compact.encode()).hexdigest(),
                            observedFingerprint=digest([last["rawState"], last["representation"], last["digest"]]))
        items.append({**metadata,"displayId":display,"initialOwnerMatch":"STABLE_ID","reason":reason,
                      **({"sections":changes} if changes is not None else {})})
    other_owners = sum(row[1] != owner for row in old.values())
    return {"mode":"READ_ONLY_PREVIEW","scopeCount":len(fields),"uniqueObserved":len(old),
            "deduplicatedRows":repeats + latest_repeats,"matchedOwner":len(items),"ownerMismatchOrUnknown":other_owners,
            **({"ownedOutsidePairedPreview":len(old)-other_owners-len(items)} if paired_ids is not None else {}),
            "reasons":dict(Counter(r["reason"] for r in items)),"items":items,"writeJobs":0}


def read_self_receipt(grant_path, job_path, expected_job=None, expected_nonce=None):
    # Files come from the local issuer and a direct Relay readback, never the site.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "local-relay"))
    from owner_inventory_receipt import OWNER_INVENTORY, ReadGrant, valid_self_preview
    entry = ReadGrant(grant_path, OWNER_INVENTORY).current()
    required(entry, "SELF_GRANT_UNAVAILABLE")
    key, grant = entry
    required(expected_job is None or key == expected_job, "SELF_JOB_MISMATCH")
    required(expected_nonce is None or grant["nonce"] == expected_nonce, "SELF_RUN_MISMATCH")
    job = load_json(job_path)
    p = grant["payload"]
    required(p.get("ownerMode") == "SIGNED_IN_SELF", "SELF_SCOPE_MISMATCH")
    required(job["jobType"] == OWNER_INVENTORY and job["state"] == "INVENTORY_SELF_PREVIEW"
             and job["jobId"] == job["idempotencyKey"] == key and job["payload"] == p
             and job["executorId"] == p["executorId"] and valid_self_preview(job["result"]), "SELF_RECEIPT_INVALID")
    return key, p, set(job["result"]["taskUuids"])


def verified_self_ids(doc, grant_path, job_path, expected_job=None, expected_nonce=None):
    _, payload, ids = read_self_receipt(grant_path, job_path, expected_job, expected_nonce)
    required(payload["ownerUuid"] == doc["ownerUuid"] and payload["onesOrigin"] == doc["sourceOrigin"]
             and len(doc["scopes"]) == 1 and scope_key(payload) == scope_key(doc["scopes"][0]), "SELF_SCOPE_MISMATCH")
    return ids


def paired_preview(doc, grant_path, job_path, desired_review=False):
    ids = verified_self_ids(doc, grant_path, job_path)
    out = preview(doc, ids, desired_review)
    out["pairedTaskCount"] = len(ids)
    out["pairedAbsentOrNoLongerOwnedAtFirstScan"] = len(ids) - out["matchedOwner"]
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["synthetic-page"]:
        import subprocess
        demo = argparse.ArgumentParser(description="Open the isolated batch page, or drive the same controls automatically.")
        demo.add_argument("--check", action="store_true")
        demo.add_argument("--receipt", required=True, type=Path, help="new local JSON file")
        opt = demo.parse_args(sys.argv[2:])
        runner = Path(__file__).resolve().parents[1] / "release/root-cause-native-diagnostic/tests/test_case_batch.py"
        sys.exit(subprocess.call([sys.executable, "-B", str(runner), "--batch-page",
                                  "check" if opt.check else "manual", "--receipt", str(opt.receipt.resolve())]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?")
    parser.add_argument("--import-cases", nargs="?", const="", metavar="EXPORT",
                        help="import a Big-circle export locally; omit EXPORT to choose a JSON file")
    parser.add_argument("--field-receipts", type=Path, help="trusted local field and inventory snapshots for this owner job")
    parser.add_argument("--page-output", type=Path, help="write a new private offline review page for the materialized feed")
    parser.add_argument("--selection", nargs=3, metavar=("OWNER", "START", "END"), help="bind the two-ticket handoff to this case-date selection")
    parser.add_argument("--json", action="store_true", help="show the import result as JSON")
    parser.add_argument("--two-ticket", nargs=2, metavar=("FIRST", "SECOND"),
                        help="prepare an ordered local handoff for two eligible tickets; requires --import-cases --json")
    parser.add_argument("--supervised-marker", nargs=2, metavar=("FIRST", "SECOND"),
                        help="prepare a read-only two-ticket marker pilot from paired snapshots")
    parser.add_argument("--self-grant", type=Path)
    parser.add_argument("--self-job", type=Path)
    parser.add_argument("--diagnostic", type=Path, help="export local redacted import events to a new JSON file")
    parser.add_argument("--diagnostic-run-id", help="existing workflow UUIDv4 for correlation")
    parser.add_argument("--desired-state", type=Path, help="local versioned expectation for the imported feed")
    parser.add_argument("--desired-ledger", type=Path, help="private local review and operation journal")
    args = parser.parse_args()
    if args.desired_state or args.desired_ledger:
        if not (args.desired_state and args.desired_ledger and args.two_ticket and args.import_cases is not None):
            parser.error("versioned review requires --desired-state, --desired-ledger, --import-cases and --two-ticket")
    if args.supervised_marker and (not args.input or not args.self_grant or not args.self_job or
                                   args.two_ticket or args.import_cases is not None):
        parser.error("--supervised-marker requires the snapshot input, --self-grant and --self-job")
    if (args.page_output or args.selection) and args.import_cases is None:
        parser.error("the local page requires --import-cases")
    if args.selection and not args.two_ticket:
        parser.error("--selection requires --two-ticket")
    if args.two_ticket and (args.import_cases is None or (not args.json and not args.desired_state)):
        parser.error("--two-ticket requires --import-cases --json")
    if args.import_cases is not None:
        if args.input:
            parser.error("choose either the import mode or a legacy input")
        from case_import import import_cases, choose_export, show
        from local_trace import Trace
        from receipt_flow import ReceiptFlow
        from uuid import UUID
        trace = Trace(args.diagnostic)
        if args.diagnostic_run_id:
            try:
                run_id = UUID(args.diagnostic_run_id)
            except ValueError:
                parser.error("diagnostic run ID must be a canonical UUIDv4")
            if not args.diagnostic or run_id.version != 4 or str(run_id) != args.diagnostic_run_id:
                parser.error("diagnostic run ID requires --diagnostic and a canonical UUIDv4")
            trace.run_id = str(run_id)
        try:
            selected = args.import_cases or choose_export()
            if not selected:
                sys.exit(0)
            report = import_cases(Path(selected), args.self_grant, args.self_job, args.field_receipts,
                                  ReceiptFlow(trace) if args.diagnostic else None, args.two_ticket, args.page_output, args.selection, args.desired_state, args.desired_ledger)
            print(json.dumps(report, ensure_ascii=True) if args.json else show(report))
            sys.exit(0 if report["status"] == "PREVIEW_READY" else 2)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            reason = str(error).partition(":")[0]
            print("Import blocked: " + (reason if re.fullmatch(r"[A-Z][A-Z0-9_]{1,60}", reason)
                                        else "INVALID_OR_UNREADABLE_INPUT"), file=sys.stderr)
            sys.exit(1)
        finally:
            trace.export()
            if trace.failed:
                print("Diagnostic export unavailable.", file=sys.stderr)
    if not args.input or args.field_receipts or args.json or args.diagnostic or args.diagnostic_run_id:
        parser.error("provide an input document or use --import-cases")
    try:
        if bool(args.self_grant) != bool(args.self_job):
            parser.error("--self-grant and --self-job are required together")
        doc = load_json(args.input)
        if args.supervised_marker:
            from supervised_pilot import prepare
            result = prepare(doc, args.self_grant, args.self_job, args.supervised_marker)
        else:
            result = paired_preview(doc, args.self_grant, args.self_job) if args.self_grant else preview(doc)
        print(json.dumps(result,ensure_ascii=True))
    except (ValueError, TypeError, KeyError) as error:
        sys.exit("Batch preview blocked: " + str(error))
