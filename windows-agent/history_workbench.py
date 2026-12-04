"""Local-only shared reconciliation ledger; no inventory, jobs or ONES writes."""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
import os
import re
import tempfile

from openpyxl import load_workbook

import import_xlsx_history as xlsx
import build_history_archive as history
import stage_scheduled_history as scheduled

SCHEMA = "ones.local-history-workbench/v1"
MAX_LEDGER = 128 * 1024 * 1024


def workbook_snapshot(path, person, cutoff, from_date=None):
    """Read actual weekly sheets, not an inferred native identity or revision."""
    history.require(history.identifier(person), "PERSON_REQUIRED")
    cutoff = scheduled.instant(cutoff).astimezone(xlsx.BEIJING)
    with Path(path).open("rb") as stream:
        raw = stream.read(xlsx.MAX_XLSX + 1)
    digest = history.sha(raw)
    history.require(0 < len(raw) <= xlsx.MAX_XLSX, "XLSX_SIZE_INVALID")
    # Validate ZIP first, before even opening workbook metadata. Same constraints
    # as the established read-only loader; no macros, links or evaluation.
    import zipfile
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        parts = archive.infolist()
        history.require(len(parts) <= 10000 and sum(p.file_size for p in parts) <= 1024*1024*1024
                        and not any("externallinks/" in p.filename.lower() or "vbaproject" in p.filename.lower()
                                    for p in parts), "XLSX_UNSUPPORTED_CONTENT")
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        names = [n for n in book.sheetnames if n.startswith("ZXD")]
    finally:
        book.close()
    history.require(bool(names), "NO_WEEKLY_SHEETS")
    # Scope the export before opening any row. The workbook may contain older
    # legacy partial-week and other-person sheets; never treat them as this
    # user's selected baseline or inspect them merely to find a match.
    dated = []
    for name in names:
        match = re.fullmatch(r"ZXD([0-9]{6})-([0-9]{6})", name)
        history.require(match is not None, "WEEK_NAME_INVALID")
        bounds = tuple(datetime.strptime("20"+v, "%Y%m%d").date() for v in match.groups())
        dated.append((bounds, name))
    lower = xlsx.parse_day(from_date) if from_date else min(bounds[0] for bounds, _ in dated)
    history.require(lower is not None and lower <= cutoff.date(), "SCOPE_DATE_INVALID")
    names = [name for (left, right), name in dated if left <= cutoff.date() and right >= lower]
    history.require(bool(names), "NO_WEEKLY_SHEETS_IN_SCOPE")
    names.sort(key=lambda n: xlsx.week_bounds(n)[0])
    weeks = [xlsx.week_bounds(n) for n in names]
    history.require(all(b[0] == a[1]+timedelta(days=1) for a, b in zip(weeks, weeks[1:])),
                    "MISSING_OR_DUPLICATE_WEEK")
    history.require(weeks[0][0] <= lower <= weeks[0][1] and weeks[-1][0] <= cutoff.date() <= weeks[-1][1], "CUTOFF_OUTSIDE_WORKBOOK")
    source_rows = xlsx.load_selected(raw, names, allow_legacy=True, with_headers=True)
    records, summaries = xlsx.classify(source_rows, digest, person, lower, cutoff)
    observations = []
    for r in records:
        # Physical coordinates and digest are *only* source evidence. In this
        # real export format neither native ID nor record revision is supplied.
        observations.append({"sourceRef": r["rowRef"], "localId": r["localRecordId"],
            "nativeIdentity": None, "observedAt": None, "category": r["category"],
            "externalKey": r.get("sourceTicketKey"), "externalClaims": r.get("possibleExternalClaims", []),
            "date": r["dateOriginal"], "body": r.get("rawCells"), "detail": r})
    return {"kind": "XLSX_BASELINE", "key": ["XLSX", digest, person, lower.isoformat(), cutoff.isoformat()],
            "sourceSha256": digest, "scopePerson": person, "sourceBytes": len(raw),
            "authority": "USER_EXPORTED_XLSX_NATIVE_IDS_UNAVAILABLE", "sheets": summaries,
            "observations": observations}


def native_snapshot(scan_path, person):
    """Revalidate the selected four-file native declaration, never execute it."""
    path = Path(scan_path)
    history.require(path.name in {"scan.json", "scan.original.json"}, "SELECT_SCAN_JSON")
    names = ("plan.json", "raw-pages.json", "capture-proof.json") if path.name == "scan.json" else (
        "plan.original.json", "snapshot.original.json", "capture-proof.original.json")
    scan_raw, scan = history.read(path)
    plan_raw, plan = history.read(path.parent / names[0])
    raw, snapshot = history.read(path.parent / names[1])
    proof_raw, proof = history.read(path.parent / names[2])
    completed = scheduled.instant(scan.get("completedAt"))
    today = datetime.now(xlsx.BEIJING)
    history.require(scan.get("person") == person, "SOURCE_PERSON_MISMATCH")
    completed, through = scheduled.validate_scan(scan, plan, scheduled.day(completed), today)
    scheduled.validate_capture(proof, scan, completed, through, scan_raw, plan_raw, raw,
                               scheduled.day(completed), today)
    archive = history.build(plan, snapshot)
    history.require(archive["fidelityComplete"], "NATIVE_CAPTURE_INCOMPLETE")
    # A validated capture still has declared provenance, not independent proof
    # of the enterprise service. Order observations by capture time, not case date.
    observations = []
    for r in archive["rows"]:
        body = r["raw"]
        ident = [plan["rootId"], r["tableId"], body["recordId"]]
        ref = {"rawSnapshotSha256": history.sha(raw), "tableId": r["tableId"],
               "recordId": body["recordId"], "position": [r[k] for k in ("tableIndex", "pageIndex", "rowIndex")]}
        observations.append({"sourceRef": ref, "localId": history.sha(xlsx.wire(ref)),
            "nativeIdentity": ident, "observedAt": through.isoformat(), "category": r["category"],
            "externalKey": r.get("sourceTicketKey"), "externalClaims": r.get("possibleExternalClaims", []),
            "date": body.get("date"), "body": body, "detail": r})
    originals = (scan_raw, plan_raw, raw, proof_raw)
    history.require(all(not v.startswith(b"\xef\xbb\xbf") and not v.endswith((b"\r", b"\n"))
                        for v in originals), "NATIVE_SERIALIZATION_INVALID")
    hashes = [history.sha(v) for v in originals]
    # Same scan key but different exact evidence is an unresolved conflict.
    return {"kind": "NATIVE_INCREMENT", "key": ["NATIVE", plan["rootId"], scan["scanId"], scan["window"]["to"]],
            "sourceSha256": history.sha(xlsx.wire(hashes)), "scopePerson": person,
            "authority": "METADATA_BOUND_NATIVE_ORIGIN_NOT_VERIFIED", "inputHashes": hashes,
            "coverage": archive["coverage"], "observations": observations}


def model(snapshots):
    """Derive a single list. Keep all observations; never promote to write jobs.

    A verified ID may be supplied by a future independently reviewed adapter;
    neither workbook coordinates nor a ticket-key overlap supplies that ID.
    """
    groups, key_claims = defaultdict(list), defaultdict(set)
    for snap in snapshots:
        for obs in snap["observations"]:
            identity = obs.get("nativeIdentity")
            if identity is not None:
                history.require(isinstance(identity, list) and len(identity) == 3
                                and all(history.identifier(x) for x in identity), "NATIVE_ID_INVALID")
                group = ("NATIVE_ID", *identity)
            else:
                group = ("SOURCE_ONLY", snap["sourceSha256"], obs["localId"])
            groups[group].append({"sourceKind": snap["kind"], "snapshotKey": snap["key"],
                                  "sourceAuthority": snap["authority"], **deepcopy(obs)})
            for key in obs["externalClaims"]:
                key_claims[key].add(group)
    rows = []
    for group, observations in groups.items():
        latest = None
        current = None
        reason = "SOURCE_ID_PENDING" if group[0] == "SOURCE_ONLY" else "WAIT_ONES_VERIFICATION"
        if len(observations) == 1:
            latest = current = observations[0]
        elif not all(o.get("observedAt") for o in observations):
            reason = "VERSION_UNVERIFIED_CONFLICT"
        else:
            versions = [(scheduled.instant(o["observedAt"]), o) for o in observations]
            newest = max(v[0] for v in versions)
            candidates = [o for stamp, o in versions if stamp == newest]
            # Different data at a single observation watermark is not last-writer-wins.
            if len({history.sha(xlsx.wire(o["body"])) for o in candidates}) != 1:
                reason = "SAME_VERSION_CONFLICT"
            else:
                latest = candidates[0]
                # Capture order is not a source record revision. Preserve newer
                # *observed* evidence without blessing content changes as updates.
                if len({history.sha(xlsx.wire(o["body"])) for o in observations}) == 1:
                    current = latest
                else:
                    reason = "OBSERVED_CHANGE_WAIT_VERSION"
        competitors = {other for o in observations for k in o["externalClaims"] for other in key_claims[k] if other != group}
        overlap = bool(competitors)
        if overlap:
            own_kinds = {o["sourceKind"] for o in observations}
            rival_kinds = {o["sourceKind"] for other in competitors for o in groups[other]}
            reason = ("CROSS_SOURCE_IDENTITY_CONFLICT" if own_kinds != rival_kinds
                      else "DUPLICATE_KEY_IDENTITY_CONFLICT")
            current = None
        elif any(len(o["externalClaims"]) > 1 for o in observations):
            reason = "AMBIGUOUS_EXTERNAL_CLAIMS"
            current = None
        elif reason in {"SOURCE_ID_PENDING", "WAIT_ONES_VERIFICATION"} and latest is not None and latest["category"] not in {"UNIQUE_KEY", "UNIQUE_EXTERNAL_KEY_WAIT_ONES"}:
            reason = latest["category"]
        rows.append({"identity": list(group), "status": reason, "current": current,
                     "latestObservation": latest,
                     "observations": observations, "writeEligible": False})
    return {"schema": SCHEMA, "mode": "LOCAL_REVIEW_ONLY", "snapshots": snapshots,
            "counts": dict(sorted(Counter(r["status"] for r in rows).items())),
            "sourceObservations": sum(len(r["observations"]) for r in rows), "rows": rows,
            "verifiedOnesMatches": 0, "writeJobs": 0}


def append_snapshot(existing, incoming):
    """Return a new pending ledger; failure/duplicate leave prior bytes alone."""
    snaps = existing["snapshots"] if existing else []
    history.require(not snaps or all(s["scopePerson"] == incoming["scopePerson"] for s in snaps),
                    "LEDGER_PERSON_MISMATCH")
    for old in snaps:
        if old["key"] == incoming["key"]:
            history.require(old["sourceSha256"] == incoming["sourceSha256"] and old == incoming,
                            "SAME_SNAPSHOT_CONFLICT")
            return existing, "DUPLICATE"
        if old["kind"] == incoming["kind"] == "XLSX_BASELINE":
            # A new workbook is a distinct observation, never an identity
            # upgrade. The same file with a different analysis cutoff is not
            # another copy of its rows in this ledger.
            history.require(old["sourceSha256"] != incoming["sourceSha256"], "XLSX_SCOPE_CHANGED_USE_NEW_LEDGER")
        if old["kind"] == incoming["kind"] == "NATIVE_INCREMENT":
            history.require(old["key"][1] == incoming["key"][1], "NATIVE_ROOT_MISMATCH")
            history.require(old["key"][2] != incoming["key"][2], "SCAN_ID_WINDOW_CONFLICT")
    return model([*snaps, incoming]), "PREVIEW"


def load_ledger(path):
    if not path.exists():
        return None
    _, old = history.read(path)
    history.require(old.get("schema") == SCHEMA and old == model(old["snapshots"]), "LEDGER_INVALID")
    return old


def save_ledger(path, pending, expected):
    """Atomic publish; check previous bytes again and write no partial output."""
    path = Path(path)
    history.require(path.name == "history-reconciliation.json" and path.parent.is_dir(), "LOCAL_OUTPUT_INVALID")
    payload = xlsx.wire(pending)
    history.require(len(payload) <= MAX_LEDGER, "LEDGER_TOO_LARGE")
    lock = path.with_suffix(".lock")
    # Exclusive lock across desktop instances; an uncertain crash lock blocks
    # rather than allowing a second process to overwrite a newer ledger.
    with lock.open("xb"):
        pass
    try:
        actual = path.read_bytes() if path.exists() else None
        history.require(actual == expected, "LEDGER_CHANGED_REPREVIEW")
        if actual == payload:
            return "DUPLICATE", history.sha(payload)
        # Use a same-directory exclusive temp. Never publish malformed/partial data.
        fd, name = tempfile.mkstemp(prefix=".ones-history-", suffix=".part", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            history.require((path.read_bytes() if path.exists() else None) == expected, "LEDGER_CHANGED_REPREVIEW")
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
    finally:
        lock.unlink()
    return "SAVED", history.sha(payload)
