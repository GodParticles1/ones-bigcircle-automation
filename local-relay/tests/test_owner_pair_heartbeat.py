"""Start separate disposable Relay processes and check the signed heartbeat over HTTP."""

from contextlib import closing, contextmanager
from copy import deepcopy
import hashlib
from http.client import HTTPConnection
import json
import logging
from pathlib import Path
from queue import Empty, Queue
import secrets
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent / "fixtures")]
import owner_pair_review as review
import relay
from paired_heartbeat_relay import (
    DOMAIN, FIXTURE_ORIGIN, HEARTBEAT_PATH, PAIR_HEADER, PairedHeartbeat, PairedHeartbeatHandler,
    canonical, confirmed_grant,
)


def serve_fixture(root, audience):
    trust = Ed25519PublicKey.from_public_bytes((root / "fixture-public-key").read_bytes())
    data = root / "relay"
    app = relay.RelayApp(data, 0, logging.getLogger("paired-heartbeat-fixture"), data / "errors.log")
    try:
        app.paired_heartbeat = PairedHeartbeat(root / review.DATABASE, app.db_path, trust, audience)
        with relay.RelayHTTPServer(("127.0.0.1", 0), PairedHeartbeatHandler, app) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            print(server.server_port, flush=True)
            try:
                sys.stdin.read()
            finally:
                server.shutdown()
                thread.join()
    finally:
        app.cleanup()


class SignedHeartbeatTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.review_db = self.root / review.DATABASE
        self.audience = secrets.token_hex(16)
        self.proof = secrets.token_hex(32)
        self.signer = Ed25519PrivateKey.generate()
        self.now = int(time.time())
        (self.root / "fixture-public-key").write_bytes(
            self.signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
        pair_path, scope_path = self.root / "pair.json", self.root / "scope.json"
        pair_path.write_bytes(canonical({
            "buildId": "b" * 64, "executorId": "fixture-executor",
            "instanceSha256": hashlib.sha256(self.proof.encode("ascii")).hexdigest(),
        }))
        scope_path.write_bytes(canonical({
            "onesOrigin": FIXTURE_ORIGIN, "accountUuid": "self", "assigneeUuid": "self",
            "displayId": "SYN-1", "taskUuid": "one-task", "fieldId": "root-cause",
            "teamUuid": "test-team", "projectUuid": "test-project", "issueTypeUuid": "test-bug",
            "assigneeDepartmentUuid": "test-department",
        }))
        self.scope = review.scope_from(pair_path, scope_path, 300)

    def draft(self, *, at=None):
        return review.preview(self.review_db, self.scope, self.now if at is None else at)

    def sign(self, claims, *, signer=None):
        return {"claims": claims, "signature": (signer or self.signer).sign(DOMAIN + canonical(claims)).hex()}

    def body(self, *, at=None):
        now = self.now if at is None else at
        draft = self.draft(at=now)
        approved = review.confirm(self.review_db, draft["requestId"], self.scope, now)
        grant = confirmed_grant(approved, now)
        return {
            "binding": deepcopy(grant["payload"]),
            "envelope": self.sign({"audience": self.audience, "requestId": draft["requestId"], "grant": grant}),
        }

    @contextmanager
    def running(self, *, audience=None):
        with subprocess.Popen(
            [sys.executable, "-B", str(HERE), "--fixture", str(self.root), audience or self.audience],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            ready = Queue()
            waiter = Thread(target=lambda: ready.put(proc.stdout.readline()), daemon=True)
            waiter.start()
            try:
                try:
                    ready_line = ready.get(timeout=8)
                except Empty as exc:
                    raise AssertionError("Fixture Relay did not announce a listener") from exc
                self.assertTrue(ready_line.strip().isdigit(), f"Fixture startup failed: {proc.poll()}")
                port = int(ready_line)
                token = (self.root / "relay" / "relay-token.txt").read_text(encoding="utf-8").strip()

                def request(body, *, path=HEARTBEAT_PATH, proof=self.proof, shared_token=token):
                    headers = {
                        relay.TOKEN_HEADER: shared_token, PAIR_HEADER: proof, "Content-Type": "application/json",
                    }
                    with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as client:
                        client.request("POST", path, canonical(body), headers)
                        response = client.getresponse()
                        return response.status, json.loads(response.read())

                yield request, proc.pid
            finally:
                proc.stdin.close()
                try:
                    self.assertEqual(proc.wait(timeout=5), 0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    self.fail("Fixture Relay did not shut down")
                waiter.join(timeout=1)

    def assert_refused(self, http, body, reason, *, status=403, **kwargs):
        self.assertEqual(http(body, **kwargs), (status, {"ok": False, "error": reason}))

    def counts(self):
        with closing(sqlite3.connect(self.root / "relay" / "relay.db")) as conn:
            return tuple(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                         for table in ("paired_heartbeat_receipts", "jobs"))

    def test_same_receipt_and_zero_jobs_across_duplicate_and_process_restart(self):
        body = self.body()
        with self.running() as (http, first_pid):
            code, receipt = http(body)
            self.assertEqual(code, 200)
            self.assertEqual(receipt["status"], "PAIRED_HEARTBEAT_VERIFIED")
            self.assertEqual(receipt["scopeSha256"], review.digest(body["binding"]))
            self.assertEqual(receipt["requestId"], body["envelope"]["claims"]["requestId"])
            self.assertEqual(receipt["expiresAt"], self.now + 300)
            self.assertEqual(receipt["allowedJobTypes"], [])
            self.assertEqual(http(self.body()), (200, receipt))
            for path in ("/v1/jobs", "/v1/extension/claim", "/v1/extension/result"):
                self.assert_refused(http, body, "NOT_FOUND", path=path, status=404)
        # Cross a clock tick so regenerating acceptedAt on replay would fail.
        time.sleep(max(0, receipt["acceptedAt"] + 1 - time.time()) + 0.01)
        with self.running() as (http, second_pid):
            self.assertNotEqual(first_pid, second_pid)
            self.assertEqual(http(body), (200, receipt))
        self.assertEqual(self.counts(), (1, 0))

    def test_binds_browser_instance_executor_and_relay(self):
        body = self.body()
        with self.running() as (http, _):
            self.assert_refused(http, body, "UNAUTHORIZED", status=401, shared_token="")
            self.assert_refused(http, body, "PAIR_INSTANCE_MISMATCH", proof=secrets.token_hex(32))
            for name in ("executorId", "buildId"):
                wrong = dict(body, binding=dict(body["binding"], **{name: "other"}))
                self.assert_refused(http, wrong, "PAIR_SCOPE_MISMATCH")
            self.assertEqual(http(body)[0], 200)
        with self.running(audience=secrets.token_hex(16)) as (http, _):
            self.assert_refused(http, body, "PAIR_AUDIENCE_MISMATCH")
        self.assertEqual(self.counts(), (1, 0))

    def test_refuses_unsigned_wrong_signer_and_ticket_or_field_change(self):
        body = self.body()
        with self.running() as (http, _):
            self.assert_refused(http, {"binding": body["binding"]}, "PAIR_INVALID_REQUEST")
            wrong = dict(body, envelope=self.sign(body["envelope"]["claims"], signer=Ed25519PrivateKey.generate()))
            self.assert_refused(http, wrong, "PAIR_SIGNATURE_INVALID")
            for name in ("taskUuid", "fieldId"):
                tampered = deepcopy(body)
                tampered["envelope"]["claims"]["grant"]["payload"][name] = "other"
                self.assert_refused(http, tampered, "PAIR_SIGNATURE_INVALID")
                tampered["envelope"] = self.sign(tampered["envelope"]["claims"])
                self.assert_refused(http, tampered, "PAIR_SCOPE_MISMATCH")
        self.assertEqual(self.counts(), (0, 0))

    def test_refuses_unconfirmed_and_expired_grants(self):
        expired = self.body(at=self.now - 301)
        draft = self.draft()
        reused = deepcopy(expired["envelope"]["claims"])
        reused["requestId"] = draft["requestId"]
        pending = {"binding": expired["binding"], "envelope": self.sign(reused)}
        with self.running() as (http, _):
            self.assert_refused(http, pending, "PAIR_REVIEW_REQUIRED")
            self.assert_refused(http, expired, "PAIR_EXPIRED")
        self.assertEqual(self.counts(), (0, 0))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--fixture":
        serve_fixture(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main(verbosity=2)
