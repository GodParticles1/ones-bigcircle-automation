"""Synthetic records only, including source facts that must never be truncated."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "build_history_archive.py"
sys.path.insert(0, str(SCRIPT.parent))
import build_history_archive as history


def row(n, key=None, **changes):
    value = {
        "recordId": f"record-{n}", "date": "2026-06-02", "handlerPersons": ["Test Owner"],
        "dutyPersons": ["Other"], "contactPersons": [], "groupChatName": "",
        "sourceTicketKey": key, "remarks": "根因：合成原因\r\n解决办法：合成措施",
        "caseStatus": "CONFIRMED_REAL_CASE", "extraOriginalField": {"preserve": ["原样", n]},
    }
    value.update(changes)
    return value


def table(week, end, key, rows, *, pages=None):
    chunks = [rows] if pages is None else pages
    return {"rootId": "synthetic-root", "tableId": key, "weekStart": week,
            "queryFrom": week, "queryTo": end, "queryPerson": "Test Owner",
            "readProofId": f"proof-{key}", "readStatus": "READ_COMPLETE",
            "totalRows": len(rows), "pageCount": len(chunks),
            "pages": [{"index": i, "readId": f"{key}-page-{i}", "hasMore": i < len(chunks), "rows": part}
                      for i, part in enumerate(chunks, 1)]}


def fixture(*, missing=False, date_conflict=False):
    rows = [row(1, groupChatName="巡检 9QA-42复查"), row(2, remarks="未经结构化的原备注\n仍须保留"),
            row(3, groupChatName="YF-123"), row(4, "QA-2"), row(5, "QA-2"),
            row(6, caseStatus="CHECKPOINT_MARKER"), row(7, caseStatus="INCOMPLETE_CASE")]
    if date_conflict:
        rows += [row(8, "QA-8", date="3168-03-26"), row(9, "QA-9", dateDisplay="2026-06-03"),
                 row(10, "QA-10", date=46200)]
    plan = {"schema": history.PLAN, "rootId": "synthetic-root", "person": "Test Owner",
            "from": "2026-06-01", "to": "2026-06-21",
            "weeks": [{"weekStart": f"2026-06-{d:02}", "tableId": f"test-{d}"} for d in (1, 8, 15)]}
    data = {"schema": history.SNAPSHOT, "tables": [
        table("2026-06-01", "2026-06-07", "test-1", rows, pages=[rows[:3], rows[3:]]),
        table("2026-06-08", "2026-06-14", "test-8", []),
    ]}
    if not missing:
        data["tables"].append(table("2026-06-15", "2026-06-21", "test-15", []))
    return plan, data, rows


class HistoryArchiveTests(unittest.TestCase):
    def test_all_rows_and_raw_types_preserved_negative_keys_not_eligible(self):
        plan, data, raw = fixture()
        result = history.build(plan, data)
        self.assertTrue(result["fidelityComplete"])
        self.assertEqual(result["rawRowCount"], 7)
        self.assertEqual(result["declaredConfirmedRowCount"], 5)
        self.assertEqual(result["categories"], {"UNIQUE_KEY": 1, "MISSING_KEY": 1, "YF_ONLY": 1,
                         "DUPLICATE_KEY": 2, "CONTROL": 1, "INCOMPLETE": 1})
        self.assertEqual([r["raw"] for r in result["rows"]], raw)
        self.assertEqual(result["rows"][0]["sourceTicketKey"], "9QA-42")
        self.assertIsNone(result["rows"][1]["sourceTicketKey"])
        self.assertIsNone(result["rows"][2]["sourceTicketKey"])
        self.assertEqual(result["rows"][2]["manualOnesHints"], ["YF-123"])
        self.assertEqual(result["duplicateKeyCount"], 1)
        self.assertEqual(result["review"], [{"rowRef": [0, 0, 0], "status": "WAIT_SOURCE_AND_ONES_VERIFICATION"}])
        self.assertEqual(result["verifiedPreview"], [])
        self.assertEqual(result["writeJobs"], 0)

    def test_partial_coverage_zero_distinct_from_missing_and_dates_retained(self):
        plan, data, raw = fixture(missing=True, date_conflict=True)
        result = history.build(plan, data)
        self.assertEqual([r["status"] for r in result["coverage"]],
                         ["CAPTURE_COMPLETE", "VERIFIED_ZERO", "MISSING_WEEK"])
        self.assertFalse(result["coverageComplete"])
        self.assertFalse(result["fidelityComplete"])
        self.assertEqual(result["categories"]["OUTSIDE_WINDOW"], 1)
        self.assertEqual(result["categories"]["DATE_CONFLICT"], 2)
        self.assertEqual(sum(result["categories"].values()), len(raw))
        self.assertEqual([r["raw"] for r in result["rows"]], raw)
        self.assertEqual(result["review"][0]["status"], "WAIT_COMPLETE_FIDELITY")

    def test_duplicate_or_invalid_page_cannot_disappear(self):
        plan, data, raw = fixture()
        data["tables"][0]["pages"].append(copy.deepcopy(data["tables"][0]["pages"][0]))
        result = history.build(plan, data)
        self.assertFalse(result["fidelityComplete"])
        self.assertEqual(result["coverage"][0]["status"], "UNVERIFIED")
        self.assertEqual(result["rawRowCount"], len(raw) + 3)
        self.assertEqual(result["categories"]["UNVERIFIED_SOURCE"], len(raw) + 3)
        self.assertEqual(len({(r["tableIndex"], r["pageIndex"], r["rowIndex"]) for r in result["rows"]}),
                         len(raw) + 3)
        self.assertEqual(result["review"], [])

    def test_ambiguous_claim_blocks_matching_singleton_and_other_handler(self):
        plan, data, raw = fixture()
        extra = [row(8, groupChatName="9QA-42 与 QB-22"), row(9, "QA-55",
                      handlerPersons=["Another"], dutyPersons=["Test Owner"])]
        data["tables"][0] = table("2026-06-01", "2026-06-07", "test-1", raw + extra)
        result = history.build(plan, data)
        self.assertEqual(result["rows"][0]["category"], "DUPLICATE_KEY")
        self.assertEqual(result["rows"][-2]["category"], "AMBIGUOUS_KEY")
        self.assertTrue(result["rows"][-2]["externalKeyConflict"])
        self.assertEqual(result["rows"][-1]["category"], "OTHER_OR_AMBIGUOUS_OWNER")
        self.assertEqual(result["review"], [])

    def test_plan_requires_each_calendar_week_and_exact_table_identity(self):
        plan, data, _ = fixture()
        plan["weeks"].pop(1)
        with self.assertRaisesRegex(ValueError, "PLAN_WEEK_COVERAGE_INVALID"):
            history.build(plan, data)
        plan, data, _ = fixture()
        data["tables"][0]["tableId"] = "not-approved-table"
        result = history.build(plan, data)
        self.assertFalse(result["fidelityComplete"])
        self.assertEqual(result["coverage"][0]["status"], "UNVERIFIED")
        self.assertEqual(result["categories"], {"UNVERIFIED_SOURCE": 7})

    def test_complete_capture_with_out_of_range_date_is_still_partial(self):
        plan, data, _ = fixture(date_conflict=True)
        result = history.build(plan, data)
        self.assertTrue(result["coverageComplete"])
        self.assertFalse(result["fidelityComplete"])
        self.assertEqual(result["review"][0]["status"], "WAIT_COMPLETE_FIDELITY")

    def test_cli_keeps_exact_bytes_and_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            plan, data, _ = fixture(missing=True, date_conflict=True)
            plan_raw = json.dumps(plan, ensure_ascii=False, indent=2).encode()
            source_raw = b"\xef\xbb\xbf" + json.dumps(data, ensure_ascii=False, indent=2).encode()
            (base / "plan.json").write_bytes(plan_raw)
            (base / "raw.json").write_bytes(source_raw)
            command = [sys.executable, "-B", str(SCRIPT), "--plan", str(base / "plan.json"),
                       "--snapshot", str(base / "raw.json"), "--output", str(base / "output")]
            proc = subprocess.run(command, capture_output=True, check=False)
            self.assertEqual(proc.returncode, 3, proc.stdout)
            receipt = json.loads(proc.stdout)
            self.assertEqual(json.loads((base / "output" / "archive.receipt.json").read_bytes()), receipt)
            archive_bytes = (base / "output" / "history.archive.json").read_bytes()
            self.assertEqual(receipt["archiveSha256"], history.sha(archive_bytes))
            self.assertEqual((base / "output" / "snapshot.original.json").read_bytes(), source_raw)
            self.assertEqual((base / "output" / "plan.original.json").read_bytes(), plan_raw)
            self.assertEqual(receipt["rawSnapshotSha256"], history.sha(source_raw))
            self.assertEqual(receipt["rawRowCount"], 10)
            self.assertEqual(receipt["writeJobs"], 0)
            self.assertEqual(subprocess.run(command, capture_output=True, check=False).returncode, 2)
            self.assertEqual((base / "output" / "history.archive.json").read_bytes(), archive_bytes)


if __name__ == "__main__":
    unittest.main()
