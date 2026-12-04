"""Actual offline entry-point tests; all input content is synthetic."""
import json
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_history_archive import row, table, history
import stage_scheduled_history as scheduled


def fixture(base, *, missing_week=False, stale=False, pending=False, wrong_scope=False,
            wrong_hash=False, before_scan=False):
    rows = [row(1, "QA-1", date="2026-06-15"), row(2, None, date="2026-06-15"),
            row(3, None, date="2026-06-15", groupChatName="YF-1"),
            row(4, "QA-2", date="2026-06-15"), row(5, "QA-2", date="2026-06-15"),
            row(6, "QA-3", date="2026-06-15", caseStatus="INCOMPLETE_CASE")]
    plan = {"schema": history.PLAN, "rootId": "synthetic-root", "person": "Test Owner",
            "from": "2026-06-08", "to": "2026-06-15",
            "weeks": [{"weekStart": "2026-06-08", "tableId": "test-8"},
                      {"weekStart": "2026-06-15", "tableId": "test-15"}]}
    data = {"schema": history.SNAPSHOT, "tables": [table("2026-06-15", "2026-06-15",
                                                        "test-15", rows)]}
    if not missing_week:
        data["tables"].append(table("2026-06-08", "2026-06-14", "test-8", []))
    scan = {"schema": scheduled.SCAN, "stage": "WAIT_SCAN" if pending else "SCAN_COMPLETE",
            "scanId": "synthetic-scan", "nativeReceiptId": "synthetic-scan-proof",
            "rootId": plan["rootId"], "person": plan["person"],
            "window": {"from": plan["from"], "to": plan["to"]}, "weekTables": plan["weeks"],
            "completedAt": "2026-06-14T19:35:00+08:00" if stale else "2026-06-15T19:35:00+08:00",
            "readThrough": "2026-06-14T19:33:00+08:00" if stale else "2026-06-15T19:33:00+08:00"}
    if wrong_scope:
        scan["weekTables"] = [{**plan["weeks"][0], "tableId": "other"}, plan["weeks"][1]]
    def save(name, value):
        p = base / name
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        return history.sha(p.read_bytes())
    plan_sha = save("plan.json", plan)
    snapshot_sha = save("snapshot.json", data)
    scan_sha = save("scan.json", scan)
    proof = {"schema": scheduled.CAPTURE, "scanId": scan["scanId"],
             "nativeReceiptId": "synthetic-capture-proof", "scanSha256": scan_sha,
             "planSha256": plan_sha, "rawSnapshotSha256": "0"*64 if wrong_hash else snapshot_sha,
             "readThrough": scan["readThrough"], "startedAt": "2026-06-15T19:30:00+08:00"
             if before_scan else "2026-06-15T19:36:00+08:00", "completedAt": "2026-06-15T19:39:00+08:00"}
    save("proof.json", proof)
    return rows


def invoke(base, run_date="2026-06-15", output="isolated-output"):
    script = Path(scheduled.__file__)
    return subprocess.run([sys.executable, "-B", str(script), "--scan", str(base/"scan.json"),
                           "--proof", str(base/"proof.json"), "--plan", str(base/"plan.json"),
                           "--snapshot", str(base/"snapshot.json"), "--output", str(base/output),
                           "--run-date", run_date], capture_output=True, check=False)


class ScheduledHistoryTests(unittest.TestCase):
    def test_entry_complete_zero_week_single_table_view_and_original_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            prior = base/"prior-rejected.json"
            prior.write_bytes(b"unchanged prior")
            rows = fixture(base)
            result = invoke(base)
            self.assertEqual(result.returncode, 0, result.stdout)
            receipt = json.loads(result.stdout)
            out = base/"isolated-output"
            self.assertEqual(receipt["rawRowCount"], 6)
            self.assertEqual(receipt["tableReviewCandidateCount"], 1)
            self.assertEqual(receipt["verifiedPreviewCount"], 0)
            self.assertEqual(receipt["writeJobs"], 0)
            self.assertEqual(receipt["scheduleEvidence"], "METADATA_BOUND_NATIVE_ORIGIN_NOT_VERIFIED")
            self.assertEqual(receipt["duplicateKeyCount"], 1)
            self.assertEqual(json.loads((out/"archive.receipt.json").read_bytes()), receipt)
            for original, source in (("plan", "plan"), ("snapshot", "snapshot"), ("scan", "scan"),
                                     ("capture-proof", "proof")):
                self.assertEqual((out/f"{original}.original.json").read_bytes(),
                                 (base/f"{source}.json").read_bytes())
            views = [json.loads((out/v["name"]).read_bytes()) for v in receipt["tableViews"]]
            self.assertEqual([v["sourceCoverage"] for v in views], ["VERIFIED_ZERO", "CAPTURE_COMPLETE"])
            self.assertEqual(views[0]["candidates"], [])
            self.assertEqual(len(views[1]["candidates"]), 1)
            self.assertEqual(views[1]["candidates"][0]["sourceTicketKey"], "QA-1")
            archive = json.loads((out/"history.archive.json").read_bytes())
            self.assertEqual([r["raw"] for r in archive["rows"]], rows)
            self.assertEqual(prior.read_bytes(), b"unchanged prior")
            self.assertEqual(invoke(base).returncode, 2)
            self.assertEqual(json.loads((out/"archive.receipt.json").read_bytes()), receipt)

    def test_missing_stale_or_pending_scan_never_creates_archive(self):
        for opts in ({"stale": True}, {"pending": True}, {}):
            with self.subTest(opts=opts), tempfile.TemporaryDirectory() as temp:
                base = Path(temp)
                fixture(base, **opts)
                if not opts:
                    (base/"scan.json").unlink()
                r = invoke(base)
                self.assertEqual(r.returncode, 4)
                self.assertEqual(r.stdout.strip(), b"WAIT_SCAN")
                self.assertFalse((base/"isolated-output").exists())

    def test_capture_wrong_hash_or_before_scan_or_unapproved_scope_blocked(self):
        for opts in ({"wrong_hash": True}, {"before_scan": True}, {"wrong_scope": True}):
            with self.subTest(opts=opts), tempfile.TemporaryDirectory() as temp:
                base = Path(temp)
                fixture(base, **opts)
                r = invoke(base)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertFalse((base/"isolated-output").exists())

    def test_missing_week_preserved_no_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            fixture(base, missing_week=True)
            r = invoke(base)
            self.assertEqual(r.returncode, 3, r.stdout)
            receipt = json.loads(r.stdout)
            self.assertEqual(receipt["rawRowCount"], 6)
            self.assertFalse(receipt["coverageComplete"])
            self.assertEqual(receipt["tableReviewCandidateCount"], 0)
            self.assertEqual(receipt["writeJobs"], 0)

    def test_a_future_checkpoint_does_not_pass_current_clock(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            fixture(base)
            with self.assertRaises(scheduled.WaitScan):
                scheduled.stage(base/"scan.json", base/"proof.json", base/"plan.json", base/"snapshot.json",
                                base/"future", history.day("2026-06-15"),
                                datetime.fromisoformat("2026-06-15T19:30:00+08:00"))
            self.assertFalse((base/"future").exists())


if __name__ == "__main__":
    unittest.main()
