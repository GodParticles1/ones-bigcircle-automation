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
from receipt_preview import review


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

    call("stats", code=401, auth=False)
    executor = "anonymous-agent"
    targets = ["task-A"]
    feed = json.dumps(dict(schema="bigcircle.confirmed-case-export/v1alpha1", complete=True,
                           exportedCaseCount=1, cases=[dict(localCaseId="C1", caseDate="2026-06-01", handlerPersons=["QA"],
                           sourceTicketKey="ABC-1", remarks="根因：测试端口配置错误",
                           caseStatus="CONFIRMED_REAL_CASE")])).encode()
    expected = dict(scope=dict(teamUuid="team", projectUuid="project", issueTypeUuid="type",
                              assigneeDepartmentUuid="dept"), executorId=executor,
                    assigneeUuid="user-a", fieldId="field123", onesTaskUuids=targets,
                    feedSha256=hashlib.sha256(feed).hexdigest())
    for name, kind, payload in [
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
        assert call("extension/result", dict(message, executorId="other"), 409)["error"] == "EXECUTOR_MISMATCH"
        saved = call("extension/result", message)["job"]
        assert call("extension/result", message, 409)["error"] == "NOT_CLAIMED"
        assert call("jobs", request)["job"] == saved
        assert call("jobs/" + job["jobId"])["job"] == saved
    result = review(lambda uid: call("jobs/" + uid)["job"], expected, feed)
    assert result["observed"] == result["pages"] == 2 and result["cases"] == 1
    assert result["totals"]["CONFLICT_REVIEW"] == 1, result
    assert not result["write"] and not result["eligible"] and not result["writeJobs"]
    db = RelayStore(app.db_path)
    assert review(db.get_job, expected, feed) == result
    for change in ("owner", "scope", "page", "job", "feed", "field", "project", "time"):
        pins = deepcopy(expected)
        data = feed
        if change == "owner":
            pins["assigneeUuid"] = "other"
        if change == "scope":
            pins["scope"]["projectUuid"] = "other"
        if change == "job":
            pins["inventory"]["idempotencyKey"] = "other"
        if change == "feed":
            data += b" "

        def readback(uid):
            job = db.get_job(uid)
            if change == "page" and job["jobType"] == "ONES_INVENTORY_READ":
                job["result"]["pages"][1]["cursorIn"] = "other"
            if change == "field" and job["jobType"] == "ONES_FIELD_READ":
                job["result"]["reads"][0]["onesTaskUuid"] = "other"
            if change == "project" and job["jobType"] == "ONES_INVENTORY_READ":
                job["result"]["tickets"][0].pop("project")
            if change == "time" and job["jobType"] == "ONES_FIELD_READ":
                job["result"]["relayExecutedAt"] = "2000-01-01T00:00:00Z"
            return job
        try:
            review(readback, pins, data)
        except ValueError:
            continue
        raise AssertionError(change)
    counts = call("stats")["jobsByState"]
    assert counts == {"INVENTORY_VERIFIED": 1, "FIELD_READ_VERIFIED": 1}, counts
    print(json.dumps(dict(result=result, jobs=counts, rejected=8, duplicateEnqueue="same",
                          replay="NOT_CLAIMED", wrongExecutor="EXECUTOR_MISMATCH",
                          missingToken=401, independentStore=True), sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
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
