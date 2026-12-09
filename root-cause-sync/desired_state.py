"""Versioned review of trusted owner-scoped snapshots. This module never sends a job."""
from contextlib import closing
import hashlib
import json
import sqlite3
from uuid import UUID

from batch_preview import required

API_VERSION = "ones.local/v1alpha1"
KIND = "RootCauseBatch"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def review(header, ledger, feed_sha, snapshots, preview, requested):
    required(isinstance(header, dict) and set(header) == {"apiVersion", "kind", "generation", "feedSha256"}
             and header["apiVersion"] == API_VERSION and header["kind"] == KIND
             and header["feedSha256"] == feed_sha, "DESIRED_FORMAT_OR_FEED_INVALID")
    gen = header["generation"]
    required(type(gen) is int and 0 < gen < 2**53, "DESIRED_GENERATION_INVALID")
    required(len(requested) == len(set(requested)) == 2, "TWO_DISTINCT_TICKETS_REQUIRED")
    items = {r["displayId"]: r for r in preview["items"]}
    scope, = snapshots["scopes"]
    result = []
    with closing(connect(ledger)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS desired (
            target TEXT PRIMARY KEY, generation INTEGER NOT NULL, wanted TEXT NOT NULL,
            observed TEXT NOT NULL, operation TEXT NOT NULL UNIQUE, job TEXT, verified INTEGER NOT NULL DEFAULT 0,
            task TEXT NOT NULL, field TEXT NOT NULL, executor TEXT NOT NULL, eligible INTEGER NOT NULL)""")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS batch_generation (
            batch TEXT PRIMARY KEY, generation INTEGER NOT NULL, feed TEXT NOT NULL)""")
        batch = digest([snapshots["sourceOrigin"], snapshots["ownerUuid"], scope, sorted(requested)])
        prior = db.execute("SELECT * FROM batch_generation WHERE batch=?", (batch,)).fetchone()
        required(not prior or gen > prior["generation"] or
                 (gen == prior["generation"] and feed_sha == prior["feed"]), "STALE_OR_REDEFINED_BATCH")
        targets = {display: digest([snapshots["sourceOrigin"], snapshots["ownerUuid"], scope, display])
                   for display in requested}
        previous = {display: db.execute("SELECT * FROM desired WHERE target=?", (target,)).fetchone()
                    for display, target in targets.items()}
        pending_previous = {display for display, row in previous.items()
                            if row and row["generation"] < gen and row["job"] and not row["verified"]}
        if not pending_previous:
            db.execute("INSERT OR REPLACE INTO batch_generation VALUES(?,?,?)", (batch, gen, feed_sha))
        for display, target in targets.items():
            item = items.get(display, {})
            reason = item.get("reason", "OUTSIDE_OWNER_SCOPE")
            outcome = {"displayId": display, "reason": reason, "status": "CONFLICT"}
            result.append(outcome)
            row = previous[display]
            if pending_previous:
                if display in pending_previous:
                    outcome.update(status="MANUAL_REVIEW", reason="PREVIOUS_SAVE_UNRESOLVED",
                                   reconcileJobId=row["job"])
                else:
                    outcome["reason"] = "BATCH_PREVIOUS_SAVE_UNRESOLVED"
                continue
            # These two states are emitted only after paired_preview verifies both field images and sections.
            if reason not in ("UNCHANGED", "PREVIEW_ONLY"):
                db.execute("UPDATE desired SET eligible=0 WHERE target=?", (target,))
                if row and row["job"] and not row["verified"]:
                    outcome.update(status="MANUAL_REVIEW", reason="SAVE_RECEIPT_REQUIRED",
                                   reconcileJobId=row["job"])
                continue
            target_meta = item["desiredReview"]
            wanted = target_meta["desiredSha256"]
            observed = target_meta["observedFingerprint"]
            task = target_meta["taskUuid"]
            operation = digest([KIND, target, task, gen, wanted])
            if row and (row["task"] != task or row["executor"] != target_meta["executorId"]):
                db.execute("UPDATE desired SET eligible=0 WHERE target=?", (target,))
                outcome["reason"] = "TARGET_BINDING_CHANGED"
                continue
            if row and (row["generation"] > gen or (row["generation"] == gen and row["wanted"] != wanted)):
                outcome["reason"] = "STALE_OR_REDEFINED_GENERATION"
                continue
            if not row or row["generation"] < gen:
                db.execute("INSERT OR REPLACE INTO desired VALUES(?,?,?,?,?,NULL,0,?,?,?,0)",
                           (target, gen, wanted, observed, operation, task, scope["rootCauseFieldId"], target_meta["executorId"]))
                row = db.execute("SELECT * FROM desired WHERE target=?", (target,)).fetchone()
            outcome.update(operationKey=operation, observedFingerprint=observed, sections=item["sections"])
            if row["job"] and not row["verified"]:
                outcome.update(status="MANUAL_REVIEW", reason="SAVE_RECEIPT_REQUIRED",
                               reconcileJobId=row["job"])
            elif row["verified"]:
                outcome.update(status="VERIFIED" if reason == "UNCHANGED" else "CONFLICT",
                               reason="SAVE_AND_READBACK_VERIFIED" if reason == "UNCHANGED" else "CHANGED_AFTER_SAVE")
            elif reason == "UNCHANGED":
                outcome["status"] = "SKIP"
            elif observed != row["observed"]:
                outcome["reason"] = "OBSERVATION_CHANGED"
            elif target_meta["rawState"] != "NULL" or target_meta["representation"] != "SCALAR":
                outcome["reason"] = "FILL_EMPTY_SCOPE_ONLY"
            else:
                outcome["status"] = "PLAN"
            db.execute("UPDATE desired SET eligible=? WHERE target=?", (outcome["status"] == "PLAN", target))
    return dict(apiVersion=API_VERSION, kind=KIND, generation=gen, items=result, writeJobs=0)


def reserve(ledger, operation, observed, job_id):
    """A local reservation only. A caller must separately authorize the save and re-read the field."""
    required(str(UUID(job_id)) == job_id, "INVALID_JOB_ID")
    with closing(connect(ledger)) as db, db:
        changed = db.execute("UPDATE desired SET job=? WHERE operation=? AND observed=? AND job IS NULL AND eligible=1",
                             (job_id, operation, observed)).rowcount
        return changed == 1


def record_verified(ledger, operation, job, native_readback):
    """Caller supplies the trusted Relay readback and independent native read of this operation."""
    payload = job.get("payload") or {}
    result = job.get("result") or {}
    if not isinstance(native_readback, dict) or not (
            native_readback.get("jobId") == job.get("jobId") and native_readback.get("taskUuid") == payload.get("taskUuid")
            and native_readback.get("fieldId") == payload.get("fieldId")
            and native_readback.get("sha256") == payload.get("desiredSha256")):
        return False
    if not (job.get("jobType") == "ONES_ROOT_CAUSE_WRITE"
            and job.get("state") == "WRITE_VERIFIED" and job.get("idempotencyKey") == operation
            and result.get("saveDispatched") is True
            and (result.get("readback") or {}).get("valueReadVerified") is True):
        return False
    with closing(connect(ledger)) as db, db:
        return db.execute("UPDATE desired SET verified=1 WHERE operation=? AND job=? AND wanted=? AND task=? AND field=? AND executor=?",
                          (operation, job.get("jobId"), payload.get("desiredSha256"), payload.get("taskUuid"), payload.get("fieldId"), job.get("executorId"))).rowcount == 1
