"""Bind completed, trusted Relay reads to an offline Workbench review. No service or writer."""
from datetime import datetime, timezone
from hashlib import sha256
import json

from pipeline import canonical_json_bytes as encode, make_run_key
from receipt_preview import checked, require, review, unique
from observe_inventory import observe, SCOPE_FIELDS


def digest(data):
    return sha256(data).hexdigest()


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def valid_window(expected):
    start, end = (datetime.fromisoformat(expected[k]) for k in ("issuedAt", "expiresAt"))
    require(start <= datetime.now(timezone.utc) < end)
    return start, end


def prepare(get_job, expected, feed, index, preview):
    """Pins come from the trusted caller, never from the received file."""
    start, end = valid_window(expected)
    require(expected["indexSha256"] == digest(index) and expected["previewSha256"] == digest(preview))
    names = ("before", "inventory", "fields")
    ids = [expected[k]["jobId"] for k in names]
    require(len(set(ids)) == len({expected[k]["idempotencyKey"] for k in names}) == 3)
    jobs = {uid: get_job(uid) for uid in ids}
    require(all(isinstance(j, dict) for j in jobs.values()))
    before, after, fields = jobs.values()
    owner = expected["assigneeUuid"]
    scans = []
    times = []
    for name, job in zip(names, (before, after)):
        inv, clock = checked(job, expected[name], "ONES_INVENTORY_READ",
                             "INVENTORY_VERIFIED", expected["executorId"])
        require({k: inv["scope"][k] for k in SCOPE_FIELDS} == expected["scope"])
        scans.append(observe(inv, owner))
        times.append(clock)
        require(all(isinstance(t.get("onesDisplayId"), str) and t["onesDisplayId"].strip()
                    and t["project"]["uuid"] == expected["scope"]["projectUuid"] for t in inv["tickets"]))
    require(start <= times[0][0] and times[0][-1] <= times[1][0] and times[0][2] < times[1][2])
    require(scans[0] == scans[1])
    require(datetime.fromisoformat(fields["updatedAt"]) <= min(end, datetime.now(timezone.utc)))
    planner = review(jobs.get, expected, feed)
    # Match the exact serialization used by receipt_preview to stage the inventory and job pair.
    raw = json.dumps(after["result"], allow_nan=False).encode()
    pair = json.dumps([after, fields], sort_keys=True, allow_nan=False).encode()
    require(planner["runKey"] == make_run_key(digest(feed), digest(raw), None))
    require(planner["receiptSha256"] == digest(pair))
    require(planner["observed"] == len(scans[0]["seenTaskUuids"]))
    require(planner["cases"] == sum(planner["totals"].values()) == len(decode(feed)["cases"]))
    # A Relay field read is not a desktop bound field image. Never synthesize one.
    bridge = dict(ownerUuid=owner, feed=decode(feed),
                  scopes=[dict(expected["scope"], rootCauseFieldId=expected["fieldId"])],
                  before=dict(jobs=[before], proofs=[]), after=dict(jobs=[after], proofs=[]))
    planner_raw = encode(planner)
    link = dict(schema="offline-relay-link/1", runKey=planner["runKey"],
                expectedSha256=digest(encode(expected)), jobsSha256=digest(encode(list(jobs.values()))),
                pairSha256=digest(pair), inventorySha256=digest(raw), plannerSha256=digest(planner_raw),
                feedSha256=digest(feed), indexSha256=digest(index), previewSha256=digest(preview))
    bridge["receiptLink"] = link
    return encode(bridge), planner_raw


def verify(expected, original, saved, desktop):
    """Check saved bytes against independent originals, not against self-declared hashes."""
    valid_window(expected)
    require(saved == original)
    bridge, planner = map(decode, saved)
    link = bridge["receiptLink"]
    require(link["expectedSha256"] == digest(encode(expected)))
    require(link["plannerSha256"] == digest(saved[1]) and link["runKey"] == planner["runKey"])
    require(desktop["inputs"] == dict(index=expected["indexSha256"], preview=expected["previewSha256"],
                                      bridge=digest(saved[0])))
    require(desktop["status"] == "PREVIEW_ONLY" and desktop["source"]["status"] == "MATCHED_GIVEN_SOURCE")
    require(desktop["source_authority_verified"] is False and desktop["cross_source_identity_verified"] is False)
    inv = desktop["inventory"]
    require(inv["scopeCount"] == 1 and inv["matchedOwner"] == planner["observed"])
    require(inv["uniqueObserved"] == bridge["before"]["jobs"][0]["result"]["ticketCount"])
    require(sum(inv["reasons"].values()) == inv["matchedOwner"])
    require(all(r["write"] is False and r["writeJobs"] == r["eligible"] == 0 for r in (planner, desktop)))
    return dict(link=link, desktopSha256=digest(encode(desktop)), bridgeSha256=digest(saved[0]),
                status="PREVIEW_ONLY", authorization=False, write=False, eligible=0)
