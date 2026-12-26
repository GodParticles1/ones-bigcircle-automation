"""Anonymous only. Real ephemeral loopback Relay and Bridge worker, no browser or ONES transport."""
from contextlib import closing
from copy import deepcopy
import gc
import hashlib
from http.client import HTTPConnection
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "local-relay"), str(ROOT / "reconciliation")]
from relay import RelayApp, RelayHandler, RelayHTTPServer, RelayStore
from datetime import datetime, timezone, timedelta
from desktop_handoff import decode, digest, encode, prepare, verify


def exercise(folder, app, port):
    def call(path, body=None, code=200, auth=True):
        with closing(HTTPConnection("127.0.0.1", port, timeout=4)) as conn:
            headers = {"Content-Type": "application/json"}
            if auth:
                headers["X-Relay-Token"] = app.token
            conn.request("GET" if body is None else "POST", "/v1/" + path,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            data = json.loads(response.read())
            assert response.status == code, (path, response.status, data.get("error"))
            return data

    issued = datetime.now(timezone.utc)
    executor = "anonymous-agent"
    targets = ["task-A"]
    feed = json.dumps(dict(schema="bigcircle.confirmed-case-export/v1alpha1", complete=True,
                           exportedCaseCount=1, cases=[dict(localCaseId="C1", caseDate="2026-06-01", handlerPersons=["QA"],
                           sourceTicketKey="ABC-1", remarks="根因：测试端口配置错误\n解决办法：修正测试配置",
                           caseStatus="CONFIRMED_REAL_CASE")])).encode()
    expected = dict(scope=dict(teamUuid="team", projectUuid="project", issueTypeUuid="type",
                              assigneeDepartmentUuid="dept"), executorId=executor,
                    assigneeUuid="user-a", fieldId="field123", onesTaskUuids=targets,
                    feedSha256=hashlib.sha256(feed).hexdigest())
    sheet = dict(sheet="ZXD260601-260607", sheetId="S1")
    index = encode(dict(start="2026-06-01", end="2026-06-07", snapshot="qa",
                       weeks=[dict(sheet, total=1, pages=[dict(offset=0, last=True, snapshot="qa",
                              records=[dict(recordId="R1", candidates=["QA-1"])])])]))
    meta = dict(complete=True, issues=[], rowCount=1)
    preview = encode(dict(meta, schema="ONES_FULL_PREVIEW_V2", start="2026-06-01",
                          cutoff="2026-06-07T09:00:00+08:00", sheetCount=1,
                          sheets=[dict(sheet, **meta, rows=[dict(recordId="R1")])]))
    expected.update(indexSha256=digest(index), previewSha256=digest(preview),
                    issuedAt=issued.isoformat(), expiresAt=(issued + timedelta(minutes=5)).isoformat())
    for name, kind, payload in [
        ("before", "ONES_INVENTORY_READ", {}),
        ("inventory", "ONES_INVENTORY_READ", {}),
        ("fields", "ONES_FIELD_READ", dict(fieldId="field123", onesTaskUuids=targets)),
    ]:
        key = "anonymous-" + name
        request = dict(jobType=kind, idempotencyKey=key, payload=payload)
        created = call("jobs", request, 201)["job"]
        expected[name] = dict(jobId=created["jobId"], idempotencyKey=key)
        job = call("extension/claim", dict(executorId=executor, capabilities=[kind]))["job"]
        assert job["jobId"] == created["jobId"] and job["jobType"] == kind
        path = folder / "scenario.json"
        path.write_text(json.dumps(dict(scenario=dict(job=job, ids=["task-A", "task-B"]))), encoding="utf8")
        reply = json.loads(subprocess.check_output(
            ["node", ROOT / "periodic-alignment/tests/synthetic_pages.js", path], timeout=8))
        assert reply["result"].get("ok") is True, reply
        message = dict(reply, jobId=job["jobId"], executorId=executor)
        assert call("extension/result", message)["job"]["state"] == reply["status"]
    lookup = lambda uid: call("jobs/" + uid)["job"]
    original = prepare(lookup, expected, feed, index, preview)
    jobs = [lookup(expected[k]["jobId"]) for k in ("before", "inventory", "fields")]
    out.mkdir()
    for name, raw in (("index", index), ("preview", preview), ("bridge", original[0]),
                      ("planner", original[1]), ("expected", encode(expected)), ("feed", feed),
                      ("jobs", encode(jobs)), ("inventory-raw", json.dumps(jobs[1]["result"], allow_nan=False).encode())):
        with (out / (name + ".json")).open("xb") as f:
            f.write(raw)
    saved = tuple((out / p).read_bytes() for p in ("bridge.json", "planner.json"))
    db = RelayStore(app.db_path)
    assert original == saved == prepare(db.get_job, expected, feed, index, preview)
    args = [sys.executable, "-I", "-S", "-B", cli, out / "index.json", out / "preview.json", out / "bridge.json"]

    def desktop(argv, rc):
        p = subprocess.run(argv, capture_output=True, timeout=10)
        assert p.returncode == rc and not p.stderr, (p.returncode, p.stderr, p.stdout)
        return p.stdout

    first = desktop(args, 0)
    with (out / "desktop.json").open("xb") as f:
        f.write(first)
    repeated = desktop(args + ["--compare", out / "desktop.json"], 0)
    assert repeated == (out / "desktop.json").read_bytes() == first
    r = decode(repeated)
    combined = verify(expected, original, saved, r)
    assert r["inventory"]["reasons"] == {"FIELD_UNVERIFIED": 1, "NO_UNIQUE_CONFIRMED_SOURCE": 1}, r
    assert decode(saved[1])["totals"]["CONFLICT_REVIEW"] == 1
    failures = []
    for case in ("wrongScope", "otherExecutor", "otherOwner", "expired", "duplicateJob", "missingFieldJob",
                 "changedFeed", "changedPlanner", "changedRun", "wrongSheet", "missingReceipt"):
        pins, result = deepcopy(expected), deepcopy(r)
        load = db.get_job
        body, v, pair = feed, preview, saved
        if case == "wrongScope":
            pins["scope"]["teamUuid"] = "other"
        elif case == "otherExecutor":
            pins["executorId"] = "other"
        elif case == "otherOwner":
            pins["assigneeUuid"] = "other"
        elif case == "expired":
            pins["expiresAt"] = issued.isoformat()
        elif case == "duplicateJob":
            pins["inventory"] = pins["before"]
        elif case == "missingFieldJob":
            load = lambda uid: None if uid == pins["fields"]["jobId"] else db.get_job(uid)
        elif case == "changedFeed":
            body += b" "
        elif case == "changedPlanner":
            pair = (saved[0], saved[1] + b" ")
        elif case == "changedRun":
            altered = decode(saved[0])
            altered["receiptLink"]["runKey"] = "0" * 64
            pair = (encode(altered), saved[1])
        elif case == "wrongSheet":
            v = preview.replace(b'"S1"', b'"S2"')
            bad = folder / "wrong.json"
            bad.write_bytes(v)
            assert decode(desktop(args[:-2] + [bad, args[-1]], 2))["stage"] == "SOURCE"
        elif case == "missingReceipt":
            result["inputs"].pop("bridge")
        try:
            if case in ("changedPlanner", "changedRun", "missingReceipt"):
                verify(pins, original, pair, result)
            else:
                prepare(load, pins, body, index, v)
        except ValueError:
            failures.append(case)
            continue
        raise AssertionError(case)
    counts = call("stats")["jobsByState"]
    assert counts == {"INVENTORY_VERIFIED": 2, "FIELD_READ_VERIFIED": 1}
    assert (out / "desktop.json").read_bytes() == first
    combined.update(negative=failures, counts=counts, duplicate="same readback, no new job", synthetic=True)
    (out / "combined.json").write_bytes(encode(combined))
    print(combined["status"], len(failures), counts)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    cli, out = [Path(p).resolve() for p in sys.argv[1:]]
    assert not out.exists() and digest(cli.read_bytes()) == "b37ce158ee4d84f662334c82e013a9de5b849b75425a71e5880d25b0b47568ab"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        app = RelayApp(folder, 0, logging.getLogger("qa"), folder / "error.log")
        try:
            with RelayHTTPServer(("127.0.0.1", 0), RelayHandler, app) as server:
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    exercise(folder, app, server.server_port)
                finally:
                    server.shutdown()
                    worker.join(5)
                    assert not worker.is_alive()
        finally:
            app.cleanup()
            # Release unreachable SQLite handles before Windows removes the temporary directory.
            gc.collect()
