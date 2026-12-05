"""Tests of the isolated owner pairing review entry point."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import owner_pair_review as review


CHECK_STOCK_RELAY = """
import json
from pathlib import Path
import sys
from relay import RelayStore

store = RelayStore(Path(sys.argv[1]))
receipt = json.loads(sys.argv[2])
try:
    store.enqueue(receipt["schema"], receipt["requestId"], receipt)
except ValueError as error:
    assert str(error) == "unsupported jobType"
else:
    raise AssertionError("The original Relay accepted a local confirmation as a job.")
assert store.stats()["jobsByState"] == {}
"""


class OwnerPairReview(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.state = self.root / "review"
        self.pair_path = self.root / "pair.json"
        self.binding_path = self.root / "scope.json"
        self.pair = {"buildId": "a" * 64, "executorId": "fixture", "instanceSha256": "b" * 64}
        self.binding = {
            "onesOrigin": "https://fixture.invalid",
            "accountUuid": "self", "assigneeUuid": "self", "displayId": "SYN-1",
            "taskUuid": "task-one", "fieldId": "root-cause", "teamUuid": "team",
            "projectUuid": "project", "issueTypeUuid": "bug", "assigneeDepartmentUuid": "dept",
        }
        self.pair_path.write_text(json.dumps(self.pair), encoding="utf-8")
        self.binding_path.write_text(json.dumps(self.binding), encoding="utf-8")

    def command(self, command, *extra):
        args = [sys.executable, "-B", review.__file__, "--state-dir", str(self.state), command]
        if command != "status":
            args.extend(["--pair-receipt", str(self.pair_path), "--binding", str(self.binding_path)])
        return subprocess.run(args + list(extra), capture_output=True, text=True, check=False)

    def test_cli_preview_confirmation_reopen_and_duplicate(self):
        pending = self.command("preview")
        self.assertEqual(pending.returncode, 0, pending.stderr)
        original = json.loads(pending.stdout)
        request_id = original["requestId"]
        self.assertEqual(original["status"], "PENDING_LOCAL_CONFIRMATION")
        self.assertIsNone(original["localConfirmedAt"])
        self.assertEqual(
            json.loads(self.command("status", "--request-id", request_id).stdout),
            original,
        )
        confirmed = self.command("confirm", "--confirm-request", request_id)
        self.assertEqual(confirmed.returncode, 2, confirmed.stderr)
        blocked = json.loads(confirmed.stdout)
        self.assertEqual(blocked["status"], "BLOCKED_NO_TRUSTED_ISSUER")
        self.assertFalse(blocked["grantIssued"])
        self.assertFalse(blocked["ownerAuthorityVerified"])
        self.assertIsInstance(blocked["localConfirmedAt"], int)
        self.assertEqual(json.loads(self.command("confirm", "--confirm-request", request_id).stdout), blocked)
        self.assertEqual(json.loads(self.command("preview").stdout), blocked)
        self.assertEqual(json.loads(self.command("status", "--request-id", request_id).stdout), blocked)
        with closing(sqlite3.connect(self.state / review.DATABASE)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM reviews").fetchone(), (1,))
        stock = subprocess.run(
            [sys.executable, "-B", "-c", CHECK_STOCK_RELAY,
             str(self.root / "stock-relay.db"), confirmed.stdout],
            cwd=Path(review.__file__).resolve().parent, capture_output=True, text=True, check=False,
        )
        self.assertEqual(stock.returncode, 0, stock.stderr)

    def test_cli_confirmation_rejects_changed_instance_account_ticket_and_field(self):
        original = json.loads(self.command("preview").stdout)
        request_id = original["requestId"]
        changes = [
            ("instance", {"instanceSha256": "c" * 64}, {}),
            ("account", {}, {"accountUuid": "other", "assigneeUuid": "other"}),
            ("ticket", {}, {"displayId": "SYN-2", "taskUuid": "task-two"}),
            ("field", {}, {"fieldId": "other-field"}),
        ]
        for label, pair_delta, scope_delta in changes:
            with self.subTest(label=label):
                self.pair_path.write_text(json.dumps(self.pair | pair_delta), encoding="utf-8")
                self.binding_path.write_text(json.dumps(self.binding | scope_delta), encoding="utf-8")
                result = self.command("confirm", "--confirm-request", request_id)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Scope changed", result.stderr)
        self.assertEqual(json.loads(self.command("status", "--request-id", request_id).stdout), original)

    def test_account_mismatch_and_excessive_duration_do_not_stage(self):
        self.binding_path.write_text(json.dumps(self.binding | {"assigneeUuid": "other"}), encoding="utf-8")
        self.assertEqual(self.command("preview").returncode, 1)
        self.binding_path.write_text(json.dumps(self.binding), encoding="utf-8")
        self.assertEqual(self.command("preview", "--seconds", "1801").returncode, 1)
        self.assertFalse(self.state.exists())

    def test_exact_expiry_requires_a_new_preview(self):
        database = self.state / review.DATABASE
        scope = review.scope_from(self.pair_path, self.binding_path, 60)
        draft = review.preview(database, scope, 100)
        expired = review.confirm(database, draft["requestId"], scope, 160)
        self.assertEqual(expired["status"], "EXPIRED")
        self.assertIsNone(expired["localConfirmedAt"])
        renewed = review.preview(database, scope, 160)
        self.assertNotEqual(renewed["requestId"], draft["requestId"])
        self.assertIsNone(renewed["localConfirmedAt"])

    def test_concurrent_confirmation_reuses_first_receipt(self):
        database = self.state / review.DATABASE
        scope = review.scope_from(self.pair_path, self.binding_path, 60)
        draft = review.preview(database, scope, 100)
        with ThreadPoolExecutor(2) as workers:
            calls = [workers.submit(review.confirm, database, draft["requestId"], scope, when)
                     for when in (102, 103)]
        first, second = (call.result() for call in calls)
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "BLOCKED_NO_TRUSTED_ISSUER")


if __name__ == "__main__":
    unittest.main(verbosity=2)
