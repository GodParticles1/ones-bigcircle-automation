"""Isolated attended workflow. Registration and grant issuance are separate."""
from copy import deepcopy
import hmac
import re
import secrets
from threading import Lock
from time import monotonic
from uuid import uuid4

PROTOCOL = "ones.attended-read-intent/v1"
ACTION = "ONES_READ_ROOT_CAUSE"
DIGEST = re.compile(r"[a-f0-9]{64}")
LOCAL_ACTIONS = {"prepare-intent", "intent-progress", "cancel-intent"}
BRIDGE_ACTIONS = {
    "register-intent", "get-intent", "start-final", "confirm-final", "consume-read",
    "complete-read", "revoke-final",
}


def fail(code="ATTENDED_BINDING_CHANGED"):
    raise ValueError(code)


def is_digest(value):
    return isinstance(value, str) and bool(DIGEST.fullmatch(value))


def same_secret(expected, received):
    return is_digest(expected) and is_digest(received) and hmac.compare_digest(expected, received)


def minimal_rows(binding):
    return [{"id": d["id"], "documentId": d["documentId"], "rawState": "DISPLAYED_BLANK"}
            for d in binding["documents"]]


class AttendedReadIntent:
    def __init__(self, origin, targets, *, expected_account_sha256, clock=monotonic):
        if len(targets) != 2 or len({row["id"] for row in targets}) != 2:
            fail("ATTENDED_INTENT_SCOPE_CHANGED")
        if not is_digest(expected_account_sha256):
            fail("ATTENDED_APPROVED_ACCOUNT_REQUIRED")
        self.expected_account_sha256 = expected_account_sha256
        self.scope = dict(origin=origin, targets=deepcopy(targets), action=ACTION,
                          expectedAccountSha256=expected_account_sha256)
        self.clock, self.lock, self.job = clock, Lock(), None

    def validate_binding(self, view):
        if (not isinstance(view, dict) or set(view) != {"account", "session", "origin", "windowId", "documents"}
                or view["origin"] != self.scope["origin"] or not is_digest(view["account"])
                or not is_digest(view["session"]) or type(view["windowId"]) is not int or view["windowId"] < 0
                or not isinstance(view["documents"], list) or len(view["documents"]) != 2):
            fail("ATTENDED_TRUSTED_SESSION_REQUIRED")
        if not same_secret(self.expected_account_sha256, view["account"]):
            fail("ATTENDED_CURRENT_ACCOUNT_UNVERIFIED")
        for expected, actual in zip(self.scope["targets"], view["documents"]):
            if (not isinstance(actual, dict)
                    or set(actual) != (set(expected) | {"assignee", "tabId", "documentId", "windowId", "frameId"})
                    or any(actual[key] != value for key, value in expected.items())
                    or actual["assignee"] != view["account"] or actual["windowId"] != view["windowId"]
                    or actual["frameId"] != 0 or type(actual["tabId"]) is not int or actual["tabId"] < 0
                    or not isinstance(actual["documentId"], str) or not 1 <= len(actual["documentId"]) <= 128):
                fail()
        if any(len({d[field] for d in view["documents"]}) != 2 for field in ("tabId", "documentId")):
            fail()

    def exchange(self, action, body, *, workbench=False, identity=None):
        # The HTTP adapter must authenticate Workbench and the pinned Bridge
        # independently. Neither identity nor access is obtained from the JSON.
        with self.lock:
            if action in LOCAL_ACTIONS and not workbench:
                fail("ATTENDED_LOCAL_APPROVAL_REQUIRED")
            if action in BRIDGE_ACTIONS and not is_digest(identity):
                fail("ATTENDED_TRUSTED_BRIDGE_REQUIRED")
            if action == "prepare-intent":
                if body != self.scope:
                    fail()
                if self.job and self.job["status"] not in ("COMPLETE", "REVOKED"):
                    fail("ATTENDED_INTENT_IN_USE")
                self.job = {"intentId": str(uuid4()), "status": "WAITING_FOR_BROWSER"}
                return dict(self.job)
            job = self.job
            if not job or body.get("intentId") != job["intentId"]:
                fail("ATTENDED_INTENT_NOT_READY")
            if job.get("deadline") is not None and self.clock() >= job["deadline"]:
                job.update(status="REVOKED", challenge=None, grant=None, deadline=None)
            if action == "intent-progress":
                documents = []
                if job["status"] == "COMPLETE":
                    documents = [
                        {"id": doc["id"], "externalKey": doc["externalKey"],
                         "rowSha256": doc["rowSha256"], "documentId": doc["documentId"],
                         "rawState": "DISPLAYED_BLANK"} for doc in job["binding"]["documents"]
                    ]
                result = {"intentId": job["intentId"], "status": job["status"],
                          "reviewedDocuments": documents,
                          "rows": [{"id": doc["id"], "rawState": doc["rawState"]} for doc in documents]}
                if job["status"] == "COMPLETE":
                    result["accountSha256"] = job["binding"]["account"]
                return result
            if action == "cancel-intent":
                job.update(status="REVOKED", challenge=None, grant=None, deadline=None)
                return {"status": "REVOKED"}
            if action == "register-intent" and job["status"] == "WAITING_FOR_BROWSER":
                if set(body) != {"intentId", "binding"}:
                    fail()
                self.validate_binding(body["binding"])
                job.update(binding=deepcopy(body["binding"]), identity=identity, status="WAITING_FOR_CONFIRMATION")
                return {"status": job["status"]}
            if not same_secret(job.get("identity"), identity):
                fail("ATTENDED_TRUSTED_BRIDGE_REQUIRED")
            status = job["status"]
            if action == "get-intent" and status == "WAITING_FOR_CONFIRMATION":
                return {"protocol": PROTOCOL, "status": status, "intentId": job["intentId"],
                        "scope": self.scope, "binding": job["binding"]}
            if action == "start-final" and status == "WAITING_FOR_CONFIRMATION":
                if set(body) != {"intentId"}:
                    fail()
                job.update(status="VERIFYING", challenge=secrets.token_hex(32), deadline=self.clock()+15)
                return {"challenge": job["challenge"]}
            if action == "revoke-final" and status in ("VERIFYING", "ISSUED", "READING"):
                if not same_secret(job.get("challenge"), body.get("challenge")):
                    fail()
                job.update(status="REVOKED", challenge=None, grant=None, deadline=None)
                return {"status": "REVOKED"}
            if action not in ("confirm-final", "consume-read", "complete-read"):
                fail("ATTENDED_INTENT_EXPIRED_OR_USED")
            if body.get("binding") != job["binding"]:
                job.update(status="REVOKED", challenge=None, grant=None, deadline=None)
                fail()
            if action == "confirm-final" and status == "VERIFYING":
                if set(body) != {"intentId", "binding", "challenge"} or not same_secret(
                        job["challenge"], body.get("challenge")):
                    fail()
                job.update(status="ISSUED", grant=secrets.token_hex(32), deadline=self.clock()+30)
                return {"action": ACTION, "grant": job["grant"]}
            if action == "consume-read" and status == "ISSUED":
                if set(body) != {"intentId", "binding", "grant"} or not same_secret(job["grant"], body.get("grant")):
                    fail()
                job.update(status="READING", grant=None)
                return {"status": "READING"}
            if action == "complete-read" and status == "READING":
                if set(body) != {"intentId", "binding", "rows"} or body["rows"] != minimal_rows(job["binding"]):
                    fail()
                job.update(status="COMPLETE", challenge=None, deadline=None)
                return {"status": "COMPLETE"}
            fail("ATTENDED_INTENT_EXPIRED_OR_USED")
