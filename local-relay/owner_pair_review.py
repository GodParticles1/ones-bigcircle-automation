"""Local review of an exact paired-read request while issuer integration is unavailable."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid


PAIR_KEYS = {"buildId", "executorId", "instanceSha256"}
ACCOUNT_SCOPE_KEYS = {
    "accountUuid", "assigneeUuid", "displayId", "taskUuid", "fieldId", "teamUuid",
    "projectUuid", "issueTypeUuid", "assigneeDepartmentUuid",
}
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
DIGEST = re.compile(r"[0-9a-f]{64}")
TICKET = re.compile(r"[A-Za-z][A-Za-z0-9_-]*-[0-9]+")
ORIGIN = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?")
SCHEMA = "ONES_LOCAL_PAIRED_READ_REVIEW_V1"
DATABASE = "owner-pair-review.sqlite3"


def record(path):
    with path.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("Review input exceeds 8192 bytes.")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Review input must be a JSON object.")
    return data


def scope_from(pair_path, binding_path, seconds):
    return checked_scope(record(pair_path), record(binding_path), seconds)


def checked_scope(pair, binding, seconds):
    if not isinstance(pair, dict) or not isinstance(binding, dict):
        raise ValueError("Expected JSON objects for pair and binding.")
    if set(pair) != PAIR_KEYS or not all(isinstance(value, str) for value in pair.values()):
        raise ValueError("Expected the three-field public pairing receipt.")
    if not (DIGEST.fullmatch(pair["buildId"]) and DIGEST.fullmatch(pair["instanceSha256"])
            and ID.fullmatch(pair["executorId"])):
        raise ValueError("Invalid pairing identity.")
    if set(binding) != ACCOUNT_SCOPE_KEYS | {"onesOrigin"} or not all(
        isinstance(value, str) for value in binding.values()
    ):
        raise ValueError("Expected exactly one account, ticket, field and project scope.")
    if not (all(ID.fullmatch(binding[key]) for key in ACCOUNT_SCOPE_KEYS)
            and TICKET.fullmatch(binding["displayId"])
            and ORIGIN.fullmatch(binding["onesOrigin"])
            and binding["accountUuid"] == binding["assigneeUuid"]):
        raise ValueError("Expected a stable ticket and field and equal account and assignee IDs.")
    if not 60 <= seconds <= 1800:
        raise ValueError("Review lifetime must be between 60 and 1800 seconds.")
    return {"pair": pair, "binding": binding, "lifetimeSeconds": seconds}


def digest(data):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def receipt(row, now):
    reviewed, created, expires, confirmed, request_id = row
    if now >= expires:
        status = "EXPIRED"
    elif confirmed is None:
        status = "PENDING_LOCAL_CONFIRMATION"
    else:
        status = "BLOCKED_NO_TRUSTED_ISSUER"
    return {
        "schema": SCHEMA,
        "requestId": request_id,
        "scope": json.loads(reviewed),
        "createdAt": created,
        "expiresAt": expires,
        "localConfirmedAt": confirmed,
        "status": status,
        "ownerAuthorityVerified": False,
        "grantIssued": False,
    }


def preview(database, scope, now):
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                scope_json TEXT NOT NULL, scope_sha TEXT NOT NULL, created INTEGER NOT NULL,
                expires INTEGER NOT NULL, confirmed INTEGER, request_id TEXT PRIMARY KEY
            )
        """)
        connection.execute("BEGIN IMMEDIATE")
        fingerprint = digest(scope)
        row = connection.execute(
            """SELECT scope_json, created, expires, confirmed, request_id FROM reviews
               WHERE scope_sha = ? AND created <= ? AND expires > ? ORDER BY created DESC LIMIT 1""",
            (fingerprint, now, now),
        ).fetchone()
        if row is None:
            expires = now + scope["lifetimeSeconds"]
            request_id = digest({"scope": scope, "expiresAt": expires, "nonce": uuid.uuid4().hex})
            row = (json.dumps(scope), now, expires, None, request_id)
            connection.execute(
                "INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?)",
                (row[0], fingerprint, *row[1:]),
            )
        return receipt(row, now)


def known_review(connection, request_id):
    if not DIGEST.fullmatch(request_id):
        raise ValueError("Use an exact request ID from preview.")
    row = connection.execute(
        "SELECT scope_json, created, expires, confirmed, request_id FROM reviews WHERE request_id = ?",
        (request_id,),
    ).fetchone()
    if row is None:
        raise ValueError("Review request does not exist.")
    return row


def confirm(database, request_id, current_scope, now):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=rw", uri=True)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = known_review(connection, request_id)
        prior = receipt(row, now)
        if prior["scope"] != current_scope:
            raise ValueError("Scope changed. Start a new preview and confirm its request ID.")
        if prior["status"] == "PENDING_LOCAL_CONFIRMATION":
            connection.execute(
                "UPDATE reviews SET confirmed = ? WHERE request_id = ? AND confirmed IS NULL",
                (now, request_id),
            )
        return receipt(known_review(connection, request_id), now)


def status(database, request_id, now):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        return receipt(known_review(connection, request_id), now)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preview", "confirm"):
        command = commands.add_parser(name)
        command.add_argument("--pair-receipt", type=Path, required=True)
        command.add_argument("--binding", type=Path, required=True)
        command.add_argument("--seconds", type=int, default=900)
        if name == "confirm":
            command.add_argument("--confirm-request", required=True)
    commands.add_parser("status").add_argument("--request-id", required=True)
    args = parser.parse_args()
    database, now = args.state_dir / DATABASE, int(time.time())
    try:
        if args.command == "status":
            result = status(database, args.request_id, now)
        else:
            scope = scope_from(args.pair_receipt, args.binding, args.seconds)
            result = (preview(database, scope, now) if args.command == "preview"
                      else confirm(database, args.confirm_request, scope, now))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if args.command == "confirm" else 0


if __name__ == "__main__":
    raise SystemExit(main())
