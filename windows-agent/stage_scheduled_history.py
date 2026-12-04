"""Isolated offline stage, after same-day native SCAN_COMPLETE and raw capture."""
import argparse
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path

import build_history_archive as history

SCAN = "ones.native-scan-evidence/v1"
CAPTURE = "ones.native-raw-capture-evidence/v1"
BEIJING = timezone(timedelta(hours=8))


class WaitScan(ValueError):
    pass


def instant(value):
    if not isinstance(value, str):
        raise ValueError("TIMESTAMP_INVALID")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    history.require(dt.utcoffset() is not None, "TIMESTAMP_TIMEZONE_REQUIRED")
    return dt


def day(dt):
    return dt.astimezone(BEIJING).date()


def validate_scan(scan, plan, run_date, as_of):
    """Evidence metadata gate only; does not authenticate a native service."""
    if not isinstance(scan, dict) or scan.get("schema") != SCAN or scan.get("stage") != "SCAN_COMPLETE":
        raise WaitScan()
    if not history.identifier(scan.get("scanId")) or not history.identifier(scan.get("nativeReceiptId")):
        raise WaitScan()
    completed, through = instant(scan.get("completedAt")), instant(scan.get("readThrough"))
    if day(completed) != run_date or day(through) != run_date or through > completed or completed > as_of:
        raise WaitScan()
    history.require(isinstance(plan, dict) and plan.get("schema") == history.PLAN, "PLAN_INVALID")
    history.require(run_date.weekday() < 5, "NOT_WORKDAY")
    history.require(scan.get("rootId") == plan.get("rootId") and scan.get("person") == plan.get("person")
                    and scan.get("window") == {"from": plan.get("from"), "to": plan.get("to")}
                    and scan.get("weekTables") == plan.get("weeks")
                    and day(through).isoformat() == plan.get("to"), "SCAN_SCOPE_MISMATCH")
    return completed, through


def validate_capture(proof, scan, completed, through, scan_bytes, plan_bytes, source_bytes, run_date, as_of):
    history.require(isinstance(proof, dict) and proof.get("schema") == CAPTURE
                    and proof.get("scanId") == scan["scanId"]
                    and history.identifier(proof.get("nativeReceiptId"))
                    and proof["nativeReceiptId"] != scan["nativeReceiptId"]
                    and proof.get("scanSha256") == history.sha(scan_bytes)
                    and proof.get("planSha256") == history.sha(plan_bytes)
                    and proof.get("rawSnapshotSha256") == history.sha(source_bytes),
                    "CAPTURE_BINDING_INVALID")
    started = instant(proof.get("startedAt"))
    finished = instant(proof.get("completedAt"))
    history.require(proof.get("readThrough") == scan.get("readThrough")
                    and instant(proof.get("readThrough")) == through and completed <= started <= finished <= as_of
                    and day(started) == day(finished) == run_date, "CAPTURE_TIMELINE_INVALID")
    # This does not claim that the proof IDs or timestamps were emitted by a real
    # service. The operator must independently establish their native origin.


def table_views(archive):
    """One read-only review view per plan table, no CASE_FEED or write job."""
    by_ref = {(r["tableIndex"], r["pageIndex"], r["rowIndex"]): r for r in archive["rows"]}
    ready = {}
    for review in archive["review"]:
        if review["status"] == "WAIT_SOURCE_AND_ONES_VERIFICATION":
            key = tuple(review["rowRef"])
            ready[key] = review
    views = []
    for covered in archive["coverage"]:
        table_id = covered["tableId"]
        if table_id is None:
            continue
        candidates = []
        for ref, review in ready.items():
            row = by_ref[ref]
            if row["tableId"] == table_id:
                candidates.append({"rowRef": review["rowRef"], "recordId": row["raw"]["recordId"],
                                   "sourceTicketKey": row["sourceTicketKey"], "status": review["status"]})
        views.append({"schema": "ones.history-table-review/v1", "tableId": table_id,
                      "weekStart": covered["weekStart"], "sourceCoverage": covered["status"],
                      "observedRows": covered["observedRows"], "archiveFidelityComplete": archive["fidelityComplete"],
                      "sourceAuthority": archive["sourceAuthority"], "candidates": candidates,
                      "verifiedPreview": [], "writeJobs": 0})
    return views


def stage(scan_path, proof_path, plan_path, snapshot_path, output, run_date, as_of):
    if not Path(scan_path).is_file():
        raise WaitScan()
    scan_bytes, scan = history.read(scan_path)
    plan_bytes, plan = history.read(plan_path)
    completed, through = validate_scan(scan, plan, run_date, as_of)
    proof_bytes, proof = history.read(proof_path)
    source_bytes, snapshot = history.read(snapshot_path)
    validate_capture(proof, scan, completed, through, scan_bytes, plan_bytes, source_bytes, run_date, as_of)
    archive = history.build(plan, snapshot)
    views = table_views(archive)
    extras = [("scan.original.json", scan_bytes), ("capture-proof.original.json", proof_bytes)]
    hashes = []
    for index, view in enumerate(views, 1):
        payload = json.dumps(view, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        filename = f"table-review-{index:04}.json"
        extras.append((filename, payload))
        hashes.append({"name": filename, "sha256": history.sha(payload)})
    return history.persist(Path(output), plan_bytes, source_bytes, archive, extras=extras, extra_summary={
        "scanSha256": history.sha(scan_bytes), "captureProofSha256": history.sha(proof_bytes),
        "scheduleEvidence": "METADATA_BOUND_NATIVE_ORIGIN_NOT_VERIFIED",
        "tableViews": hashes, "tableReviewCandidateCount": sum(len(v["candidates"]) for v in views),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scan", "proof", "plan", "snapshot", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--run-date", help="Beijing calendar date; explicit only for isolated replay")
    args = parser.parse_args(argv)
    try:
        now = datetime.now(BEIJING)
        run_date = history.day(args.run_date) if args.run_date else now.date()
        history.require(run_date is not None, "RUN_DATE_INVALID")
        # Only an explicitly selected offline replay can use end-of-day rather
        # than the current clock. Never accept a future scan in an ordinary run.
        as_of = datetime.combine(run_date, time.max, BEIJING) if args.run_date else now
        receipt = stage(args.scan, args.proof, args.plan, args.snapshot, args.output, run_date, as_of)
        print(json.dumps(receipt, sort_keys=True))
        return 0 if receipt["fidelityComplete"] else 3
    except WaitScan:
        print("WAIT_SCAN")
        return 4
    except (ValueError, OSError, TypeError, KeyError, OverflowError):
        print("SCHEDULED_ARCHIVE_BLOCKED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
