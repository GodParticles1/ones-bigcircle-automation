"""Opt-in loopback handler for the isolated signed pairing review."""

from contextlib import closing
import hashlib
import hmac
import json
import re
import sqlite3
import time

from cryptography.exceptions import InvalidSignature

import owner_pair_review as review
from relay import RelayHandler


ACTION = "ONES_PAIRED_FIELD_READ"
DOMAIN = b"ONES paired field read / isolated Ed25519 v1\0"
FIXTURE_ORIGIN = "https://fixture.invalid"
PAIR_HEADER = "X-Bridge-Instance"
HEARTBEAT_PATH = "/v1/extension/heartbeat"


class Refused(ValueError):
    """A safe, public error code for a rejected pairing request."""


def canonical(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def confirmed_grant(approved, now):
    if not 0 < approved["expiresAt"] - now <= 1800:
        raise Refused("PAIR_EXPIRED")
    confirmed_at = approved["localConfirmedAt"]
    if approved["status"] != "BLOCKED_NO_TRUSTED_ISSUER" or confirmed_at is None or confirmed_at > now:
        raise Refused("PAIR_REVIEW_REQUIRED")
    scope = approved["scope"]
    pair, binding = scope["pair"], scope["binding"]
    if binding["onesOrigin"] != FIXTURE_ORIGIN:
        raise Refused("PAIR_SCOPE_MISMATCH")
    return {
        "action": ACTION,
        "instanceSha256": pair["instanceSha256"],
        "nonce": approved["requestId"][:32],
        "expiresAt": approved["expiresAt"],
        "payload": dict(binding, executorId=pair["executorId"], buildId=pair["buildId"]),
    }


class PairedHeartbeat:
    def __init__(self, review_db, relay_db, trust_root, audience):
        self.review_db = review_db
        self.relay_db = relay_db
        self.trust_root = trust_root
        self.audience = audience
        with closing(sqlite3.connect(relay_db)) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS paired_heartbeat_receipts (
                    request_id TEXT PRIMARY KEY, claims_sha TEXT NOT NULL, accepted_at INTEGER NOT NULL
                )
            """)

    def accept(self, body, proof):
        envelope = body.get("envelope")
        if (set(body) != {"envelope", "binding"} or not isinstance(envelope, dict)
                or set(envelope) != {"claims", "signature"}):
            raise Refused("PAIR_INVALID_REQUEST")
        claims, signature = envelope["claims"], envelope["signature"]
        if (not isinstance(claims, dict) or set(claims) != {"audience", "requestId", "grant"}
                or not isinstance(claims["requestId"], str) or not review.DIGEST.fullmatch(claims["requestId"])
                or not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{128}", signature)):
            raise Refused("PAIR_INVALID_REQUEST")
        message = canonical(claims)
        try:
            self.trust_root.verify(bytes.fromhex(signature), DOMAIN + message)
        except InvalidSignature as exc:
            raise Refused("PAIR_SIGNATURE_INVALID") from exc
        if claims["audience"] != self.audience:
            raise Refused("PAIR_AUDIENCE_MISMATCH")
        request_id = claims["requestId"]
        with closing(sqlite3.connect(self.relay_db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            try:
                approved = review.status(self.review_db, request_id, now)
            except ValueError as exc:
                raise Refused("PAIR_REVIEW_REQUIRED") from exc
            grant = confirmed_grant(approved, now)
            if canonical(claims["grant"]) != canonical(grant) or body["binding"] != grant["payload"]:
                raise Refused("PAIR_SCOPE_MISMATCH")
            if (not isinstance(proof, str) or not review.DIGEST.fullmatch(proof)
                    or not hmac.compare_digest(hashlib.sha256(proof.encode("ascii")).hexdigest(),
                                               grant["instanceSha256"])):
                raise Refused("PAIR_INSTANCE_MISMATCH")
            claims_sha = hashlib.sha256(message).hexdigest()
            conn.execute("INSERT INTO paired_heartbeat_receipts VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                         (request_id, claims_sha, now))
            prior_sha, accepted_at = conn.execute(
                "SELECT claims_sha, accepted_at FROM paired_heartbeat_receipts WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if prior_sha != claims_sha:
                raise Refused("PAIR_RECEIPT_CONFLICT")
        return {
            "ok": True, "status": "PAIRED_HEARTBEAT_VERIFIED", "requestId": request_id,
            "scopeSha256": review.digest(grant["payload"]), "acceptedAt": accepted_at,
            "expiresAt": grant["expiresAt"], "allowedJobTypes": [],
        }


class PairedHeartbeatHandler(RelayHandler):
    def _cors(self):
        self.send_header("Cache-Control", "no-store")

    def do_GET(self):
        self._json(404, {"ok": False, "error": "NOT_FOUND"})

    def do_POST(self):
        if self.path != HEARTBEAT_PATH:
            self._json(404, {"ok": False, "error": "NOT_FOUND"})
            return
        if not self._authorized():
            return
        try:
            if int(self.headers.get("Content-Length", "0")) > 8192:
                raise ValueError("body too long")
            body = self._body_json()
        except (ValueError, RecursionError):
            self._json(400, {"ok": False, "error": "PAIR_INVALID_REQUEST"})
            return
        try:
            receipt = self.app.paired_heartbeat.accept(body, self.headers.get(PAIR_HEADER))
        except Refused as exc:
            self._json(403, {"ok": False, "error": str(exc)})
            return
        except RecursionError:
            self._json(400, {"ok": False, "error": "PAIR_INVALID_REQUEST"})
            return
        except sqlite3.Error:
            self._json(503, {"ok": False, "error": "PAIR_STATE_UNAVAILABLE"})
            return
        self._json(200, receipt)
