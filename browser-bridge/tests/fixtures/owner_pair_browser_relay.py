"""Isolated preview and signer for the browser pairing acceptance test."""

from contextlib import closing
import hashlib
import hmac
import json
import logging
from pathlib import Path
import secrets
import sqlite3
import sys
from threading import Thread
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "local-relay"), str(ROOT / "local-relay/tests/fixtures")]
import owner_pair_review as review
import relay
from paired_heartbeat_relay import (
    DOMAIN, FIXTURE_ORIGIN, PAIR_HEADER, PairedHeartbeat, PairedHeartbeatHandler, canonical, confirmed_grant,
)

BINDING = {
    "onesOrigin": FIXTURE_ORIGIN, "accountUuid": "self", "assigneeUuid": "self",
    "displayId": "SYN-1", "taskUuid": "one-task", "fieldId": "root-cause",
    "teamUuid": "test-team", "projectUuid": "test-project", "issueTypeUuid": "test-bug",
    "assigneeDepartmentUuid": "test-department",
}
PREVIEW = "/fixture/owner-pair/preview"
CONFIRM = "/fixture/owner-pair/confirm"


class BrowserFixtureHandler(PairedHeartbeatHandler):
    def do_POST(self):
        if self.path not in (PREVIEW, CONFIRM):
            return super().do_POST()
        if not self._authorized():
            return
        try:
            if int(self.headers.get("Content-Length", "0")) > 8192:
                raise ValueError("request too large")
            body = self._body_json()
            if set(body) != ({"pair"} if self.path == PREVIEW else {"pair", "requestId"}):
                raise ValueError("unexpected inputs")
            scope = review.checked_scope(body["pair"], BINDING, 60)
            pair = scope["pair"]
            proof = self.headers.get(PAIR_HEADER, "")
            if (not review.DIGEST.fullmatch(proof) or pair["buildId"] != self.app.fixture_build
                    or not hmac.compare_digest(hashlib.sha256(proof.encode("ascii")).hexdigest(),
                                               pair["instanceSha256"])):
                raise ValueError("fixture identity mismatch")
            now = int(time.time())
            db = self.app.paired_heartbeat.review_db
            if self.path == PREVIEW:
                draft = review.preview(db, scope, now)
                self._json(200, {"ok": True, "requestId": draft["requestId"],
                                 "scope": BINDING, "expiresAt": draft["expiresAt"]})
                return
            if not isinstance(body["requestId"], str):
                raise ValueError("invalid request ID")
            approved = review.confirm(db, body["requestId"], scope, now)
            claims = {"audience": self.app.paired_heartbeat.audience, "requestId": body["requestId"],
                      "grant": confirmed_grant(approved, now)}
            envelope = {"claims": claims, "signature": self.app.fixture_key.sign(DOMAIN + canonical(claims)).hex()}
        except (ValueError, RecursionError):
            self._json(400, {"ok": False, "error": "FIXTURE_PAIR_REQUEST_REJECTED"})
            return
        except sqlite3.Error:
            self._json(503, {"ok": False, "error": "FIXTURE_PAIR_STATE_UNAVAILABLE"})
            return
        self._json(200, {"ok": True, "envelope": envelope})


def run(temp, build):
    app = relay.RelayApp(temp / "relay", 0, logging.getLogger("owner-pair-browser"), temp / "errors.log")
    app.fixture_build = build
    app.fixture_key = Ed25519PrivateKey.generate()
    db = temp / review.DATABASE
    app.paired_heartbeat = PairedHeartbeat(db, app.db_path, app.fixture_key.public_key(), secrets.token_hex(16))
    try:
        with relay.RelayHTTPServer(("127.0.0.1", 0), BrowserFixtureHandler, app) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            print(json.dumps({"port": server.server_port, "token": app.token}), flush=True)
            try:
                sys.stdin.read()
            finally:
                server.shutdown()
                thread.join()
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as reviews:
            confirmations = reviews.execute("SELECT COUNT(*) FROM reviews WHERE confirmed IS NOT NULL").fetchone()[0]
            with closing(sqlite3.connect(app.db_path)) as receipts:
                count, = receipts.execute("SELECT COUNT(*) FROM paired_heartbeat_receipts").fetchone()
                jobs, = receipts.execute("SELECT COUNT(*) FROM jobs").fetchone()
        print(json.dumps({"confirmations": confirmations, "receipts": count, "jobs": jobs}), flush=True)
    finally:
        app.cleanup()


if __name__ == "__main__":
    path, build = sys.argv[1:]
    run(Path(path), build)
