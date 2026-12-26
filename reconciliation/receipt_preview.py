"""Offline projection of two locally trusted completed Relay jobs. No queue or writer API."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "root-cause"), str(HERE.parent / "root-cause-sync")]
from observe_inventory import observe, SCOPE_FIELDS
from pipeline import run_pipeline
from extract import extract_feed
from plan import build_plan


def require(ok):
    if not ok:
        raise ValueError("receipt review blocked")


def checked(job, expected, kind, status, executor):
    require(job["jobType"] == kind and job["state"] == status and job["executorId"] == executor)
    require(job["jobId"] == expected["jobId"] and job["idempotencyKey"] == expected["idempotencyKey"])
    result = job["result"]
    require(result["ok"] is True and result["readOnly"] is True and result["status"] == status
            and result["relayJobId"] == job["jobId"])
    times = [datetime.fromisoformat(x.replace("Z", "+00:00")) for x in
             (job["createdAt"], job["claimedAt"], result["relayExecutedAt"], job["updatedAt"])]
    require(all(t.utcoffset() is not None for t in times) and times == sorted(times))
    return result, times


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def review(get_job, expected, feed_bytes):
    """get_job is the trusted local Relay readback. Supply independent pins, never job-derived scope."""
    executor, owner, field = (expected[k] for k in ("executorId", "assigneeUuid", "fieldId"))
    keys = [expected[k][f] for k in ("inventory", "fields") for f in ("jobId", "idempotencyKey")]
    require(all(isinstance(s, str) and s and s.strip() == s for s in [executor, owner, field, *keys]))
    require(keys[0] != keys[2] and keys[1] != keys[3])
    jobs = [get_job(keys[i]) for i in (0, 2)]
    require(all(isinstance(j, dict) for j in jobs))
    inv, a = checked(jobs[0], expected["inventory"], "ONES_INVENTORY_READ", "INVENTORY_VERIFIED", executor)
    reads, b = checked(jobs[1], expected["fields"], "ONES_FIELD_READ", "FIELD_READ_VERIFIED", executor)
    require(a[-1] <= b[0] and {k: inv["scope"][k] for k in SCOPE_FIELDS} == expected["scope"])
    observation = observe(inv, owner)
    # The Bridge produces a project for each ticket. An absent value cannot bind scope.
    require(all(isinstance(t.get("project"), dict)
                and t["project"].get("uuid") == expected["scope"]["projectUuid"] for t in inv["tickets"]))
    owned = set(observation["seenTaskUuids"])
    targets = expected["onesTaskUuids"]
    require(isinstance(targets, list) and targets and len(set(targets)) == len(targets)
            and set(targets) <= owned)
    require(jobs[1]["payload"] == {"fieldId": field, "onesTaskUuids": targets})
    require(type(reads["requestedTaskCount"]) is int and reads["requestedTaskCount"] == len(targets)
            and reads["fieldId"] == field and reads["complete"] is True
            and [r["onesTaskUuid"] for r in reads["reads"]] == targets
            and all(r["status"] == "READ_VERIFIED" and r["fieldId"] == field for r in reads["reads"]))
    require(hashlib.sha256(feed_bytes).hexdigest() == expected["feedSha256"])
    feed = json.loads(feed_bytes.decode("utf-8-sig"), object_pairs_hook=unique)
    require(feed.get("complete") is True and type(feed.get("exportedCaseCount")) is int)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = root / "feed.json"
        cases.write_bytes(feed_bytes)

        def stage(name, obj):
            p = root / name
            p.write_text(json.dumps(obj, allow_nan=False), encoding="utf8")
            return p

        pipeline = run_pipeline(cases, stage("inventory.json", inv), root / "state", root / "reports")
        report = json.loads(Path(pipeline["output"]).read_bytes())
        matched = {r["matchedOnesTaskUuid"] for r in report["results"] if r["matchStatus"] == "MATCHED"}
        require(matched == set(targets))
        plan = build_plan(cases, pipeline["output"], stage("extract.json", extract_feed(feed)),
                          stage("reads.json", reads), field)
        require(plan["status"] == "PLAN_READY")
        return dict(status="REVIEW_ONLY", pages=len(inv["pages"]), observed=len(owned),
                    cases=plan["caseCount"], totals=plan["totals"], runKey=report["pipeline"]["runKey"],
                    receiptSha256=hashlib.sha256(json.dumps(jobs, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                    write=False, writeJobs=0, eligible=0, authorization=False)
