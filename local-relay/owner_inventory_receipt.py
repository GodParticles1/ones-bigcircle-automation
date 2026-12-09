"""Read-only validation of existing Relay owner-inventory receipts."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import time

PAIRED_READ = "ONES_PAIRED_FIELD_READ"


OWNER_INVENTORY = "ONES_OWNER_ID_INVENTORY"


def valid_owner_result(result):
    ids = result.get("taskUuids") if isinstance(result, dict) else None
    return (isinstance(result, dict) and set(result) == {"taskUuids", "pages"}
            and type(result["pages"]) is int and 1 <= result["pages"] <= 20
            and isinstance(ids, list) and len(ids) <= 50 * result["pages"]
            and all(isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", k) for k in ids)
            and len(set(ids)) == len(ids))


def valid_self_preview(result):
    counters = {"otherOwner", "unknownOwner", "changedOrMissing", "duplicateRows"}
    if not isinstance(result, dict) or set(result) != counters | {"pages", "recheckPages", "taskUuids"}:
        return False
    return (valid_owner_result({k: result[k] for k in ("pages", "taskUuids")})
            and type(result["recheckPages"]) is int and 1 <= result["recheckPages"] <= 20
            and all(type(result[k]) is int and result[k] >= 0 for k in counters)
            and len(result["taskUuids"]) + sum(result[k] for k in counters) <= 50 * result["pages"])


class ReadGrant:
    """An operator-owned file authorizes one exact job. The network cannot issue it."""

    def __init__(self, path, action=PAIRED_READ):
        if action not in (PAIRED_READ, OWNER_INVENTORY):
            raise ValueError("unknown grant action")
        self.action = action
        self.path = Path(path)

    signed_seat = False

    def read_file(self):
        with self.path.open("rb") as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            raise ValueError("PAIRED_GRANT_TOO_LARGE")
        return json.loads(raw)

    def current(self):
        try:
            grant = self.read_file()
            if not isinstance(grant, dict):
                return None
            if set(grant) != {"action", "instanceSha256", "nonce", "expiresAt", "payload"}:
                return None
            payload = grant["payload"]
            if not isinstance(payload, dict):
                return None
            ids = {"executorId", "taskUuid", "displayId", "accountUuid", "assigneeUuid",
                   "fieldId", "teamUuid", "projectUuid", "issueTypeUuid", "assigneeDepartmentUuid"}
            if self.action == OWNER_INVENTORY:
                ids = {"executorId", "ownerUuid", "teamUuid", "projectUuid", "issueTypeUuid", "assigneeDepartmentUuid"}
                if payload.get("ownerMode") == "SIGNED_IN_SELF":
                    ids.add("ownerMode")
            if (grant["action"] != self.action or type(grant["expiresAt"]) is not int
                    or not 0 < grant["expiresAt"] - time.time() <= 1800
                    or not re.fullmatch(r"[0-9a-f]{32}", grant["nonce"])
                    or not re.fullmatch(r"[0-9a-f]{64}", grant["instanceSha256"])
                    or set(payload) != ids | {"onesOrigin", "buildId"}
                    or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", payload[k]) for k in ids)
                    or (self.action == PAIRED_READ and (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*-[0-9]+", payload["displayId"])
                        or payload["accountUuid"] != payload["assigneeUuid"]))
                    or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?", payload["onesOrigin"])
                    or not re.fullmatch(r"[0-9a-f]{64}", payload["buildId"])):
                return None
            canonical = json.dumps(grant, sort_keys=True, separators=(",", ":")).encode()
            return hashlib.sha256(canonical).hexdigest(), grant
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, RecursionError):
            return None

    def permits(self, job_id, payload, executor_id=None, proof=None):
        return self.permits_entry(self.current(), job_id, payload, executor_id, proof)

    @staticmethod
    def permits_entry(entry, job_id, payload, executor_id=None, proof=None):
        if not entry or entry[0] != job_id or entry[1]["payload"] != payload:
            return False
        if executor_id is None:
            return proof is None
        if executor_id != payload["executorId"] or not isinstance(proof, str) or not re.fullmatch(r"[0-9a-f]{64}", proof):
            return False
        return hmac.compare_digest(hashlib.sha256(proof.encode("ascii")).hexdigest(), entry[1]["instanceSha256"])
