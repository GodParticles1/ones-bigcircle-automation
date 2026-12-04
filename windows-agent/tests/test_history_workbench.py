"""Offline history panel acceptance through real Tk buttons and local source files."""
import hashlib
import json
import shutil
import tempfile
import tkinter as tk
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from test_history_archive import history, row, table
import history_workbench_panel as panel
import stage_scheduled_history as scheduled


PERSON = "Test Owner"
CUTOFF = "2026-06-17T19:33:00+08:00"
HEADERS = ("日期", "值班人", "处理人", "对接人", "群聊(方便跟踪)", "备注")
FIRST_SHEET = "ZXD260608-260614"
SECOND_SHEET = "ZXD260615-260621"
REMARKS = "原因：合成行\n处理办法：合成措施"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def make_workbook(path, *, headers=HEADERS, when="2026-06-10", remarks=REMARKS,
                  competing=False):
    book = Workbook()
    try:
        first = book.active
        first.title = FIRST_SHEET
        first.append(headers)
        first.append((when, None, PERSON, "Synthetic contact", "QA-101", remarks))
        if competing:
            first.append(("2026-06-11", None, PERSON, None, "QA-101", None))
        second = book.create_sheet(SECOND_SHEET)
        second.append(headers)
        second.append(("2026-06-15", PERSON, PERSON, None, "QA-202", "second week"))
        book.save(path)
    finally:
        book.close()
    return path


def make_capture(directory, scan_id, hour, *, text="original", external_key="QA-700"):
    """Create a complete one-table scan, with independent digests of the exact files."""
    directory.mkdir(exist_ok=True)
    day = "2026-06-15"
    week = {"weekStart": day, "tableId": "table-synthetic"}
    plan = {"schema": history.PLAN, "rootId": "synthetic-root", "person": PERSON,
            "from": day, "to": day, "weeks": [week]}
    record = row(1, external_key, date=day, remarks=text)
    snapshot = {"schema": history.SNAPSHOT, "tables": [table(day, day, week["tableId"], [record])]}
    def stamp(minute):
        return f"{day}T{hour:02d}:{minute:02d}:00+08:00"
    scan = {"schema": scheduled.SCAN, "stage": "SCAN_COMPLETE", "scanId": scan_id,
            "nativeReceiptId": f"scan-proof-{scan_id}", "rootId": plan["rootId"], "person": PERSON,
            "window": {"from": day, "to": day}, "weekTables": [week],
            "readThrough": stamp(0), "completedAt": stamp(1)}
    def save(name, data):
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        (directory / name).write_bytes(raw)
        return digest(raw)
    proof = {"schema": scheduled.CAPTURE, "scanId": scan_id,
             "nativeReceiptId": f"capture-proof-{scan_id}", "scanSha256": save("scan.json", scan),
             "planSha256": save("plan.json", plan), "rawSnapshotSha256": save("raw-pages.json", snapshot),
             "readThrough": stamp(0), "startedAt": stamp(2), "completedAt": stamp(3)}
    save("capture-proof.json", proof)
    return directory / "scan.json"


class HistoryWorkbenchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.window = tk.Tk()
        self.window.withdraw()
        self.addCleanup(self.window.destroy)
        self.view = panel.HistoryPanel(self.window, self.base / "ledger", person=PERSON, cutoff=CUTOFF,
                                      root_id="synthetic-root", table_ids=("table-synthetic",),
                                      native_run_date=date(2026, 6, 15))
        self.output = self.view.output

    def preview(self, path):
        is_xlsx = path.suffix == ".xlsx"
        button = self.view.choose_xlsx if is_xlsx else self.view.choose_json
        selection = path if is_xlsx or path.is_dir() else path.parent
        with patch.object(panel.filedialog, "askopenfilename" if is_xlsx else "askdirectory",
                          return_value=str(selection)) as chooser:
            button.invoke()
        chooser.assert_called_once()
        self.assertTrue(self.view.preview_button.instate(["!disabled"]))
        self.view.preview_button.invoke()

    def commit(self):
        self.assertTrue(self.view.confirm_button.instate(["!disabled"]), self.view.status.get())
        self.view.confirm_button.invoke()
        self.assertTrue(self.view.confirm_button.instate(["disabled"]))
        model = json.loads(self.output.read_bytes())
        self.assertEqual((model["verifiedOnesMatches"], model["writeJobs"]), (0, 0))
        self.assertTrue(all(not item["writeEligible"] for item in model["rows"]))
        self.assertEqual(len(self.view.rows.get_children()), len(model["rows"]))
        return model

    def assert_rejected(self, before):
        self.assertTrue(self.view.confirm_button.instate(["disabled"]))
        self.view.confirm_button.invoke()
        self.assertEqual(self.output.read_bytes(), before)

    def test_original_workbook_preview_confirm_and_idempotent_replay(self):
        source = make_workbook(self.base / "original.xlsx")
        self.preview(source)
        self.assertFalse(self.output.exists())
        result = self.commit()
        self.assertEqual(result["sourceObservations"], 2)
        self.assertEqual([s["sheet"] for s in result["snapshots"][0]["sheets"]], [FIRST_SHEET, SECOND_SHEET])
        first = next(r["observations"][0] for r in result["rows"] if r["observations"][0]["externalKey"] == "QA-101")
        self.assertIsNone(first["nativeIdentity"])
        self.assertEqual(first["body"], dict(zip(HEADERS, ["2026-06-10", None, PERSON, "Synthetic contact", "QA-101", REMARKS])))
        self.assertEqual(first["sourceRef"]["workbookSha256"], digest(source.read_bytes()))
        before = self.output.read_bytes()
        self.preview(source)
        self.assertIn("同源同快照", self.view.status.get())
        self.assert_rejected(before)

    def test_changed_scope_cannot_reuse_baseline_but_new_workbook_keeps_both_sources(self):
        source = make_workbook(self.base / "baseline.xlsx")
        self.preview(source)
        self.commit()
        before = self.output.read_bytes()
        self.view.person.set("Other owner")
        self.preview(source)
        self.assert_rejected(before)
        self.view.person.set(PERSON)
        self.view.cutoff.set("2026-06-18T19:33:00+08:00")
        self.preview(source)
        self.assert_rejected(before)
        self.view.cutoff.set(CUTOFF)
        revised = make_workbook(self.base / "revised.xlsx", remarks="new workbook observation")
        self.preview(revised)
        result = self.commit()
        self.assertEqual({s["sourceSha256"] for s in result["snapshots"]},
                         {digest(source.read_bytes()), digest(revised.read_bytes())})
        self.assertEqual(result["sourceObservations"], 4)
        overlap = [r for r in result["rows"] if r["observations"][0]["externalKey"] == "QA-101"]
        self.assertEqual(len(overlap), 2)
        self.assertTrue(all(r["status"] == "DUPLICATE_KEY_IDENTITY_CONFLICT" and r["current"] is None
                            for r in overlap))

    def test_invalid_workbooks_retain_existing_ledger(self):
        self.preview(make_workbook(self.base / "valid.xlsx"))
        self.commit()
        before = self.output.read_bytes()
        invalid = (("wrong-headers", {"headers": (*HEADERS[:-1], "Wrong header")}),
                   ("typed-date", {"when": date(2026, 6, 10)}), ("formula", {"remarks": "=1+1"}))
        for name, options in invalid:
            with self.subTest(name=name):
                self.preview(make_workbook(self.base / f"{name}.xlsx", **options))
                self.assert_rejected(before)

    def test_native_observations_require_record_version_and_keep_latest_observed(self):
        for scan, hour, content in (("first", 9, "first observation"), ("newest", 17, "latest observation"),
                                    ("late-arriving", 12, "older observation")):
            self.preview(make_capture(self.base / scan, scan, hour, text=content))
            result = self.commit()
        self.assertEqual(len(result["rows"]), 1)
        record = result["rows"][0]
        self.assertEqual(record["identity"], ["NATIVE_ID", "synthetic-root", "table-synthetic", "record-1"])
        self.assertEqual(record["status"], "OBSERVED_CHANGE_WAIT_VERSION")
        self.assertIsNone(record["current"])
        self.assertEqual(record["latestObservation"]["body"]["remarks"], "latest observation")
        self.assertEqual({r["body"]["remarks"] for r in record["observations"]},
                         {"first observation", "latest observation", "older observation"})
        for snap in result["snapshots"]:
            folder = self.base / snap["key"][2]
            names = ("scan.json", "plan.json", "raw-pages.json", "capture-proof.json")
            self.assertEqual(snap["inputHashes"], [digest((folder / n).read_bytes()) for n in names])

    def test_cross_source_key_overlap_retains_both_identities(self):
        self.preview(make_workbook(self.base / "initial.xlsx"))
        self.commit()
        self.preview(make_capture(self.base / "overlap", "overlap", 10, external_key="QA-101"))
        result = self.commit()
        overlap = [item for item in result["rows"] if item["observations"][0]["externalKey"] == "QA-101"]
        self.assertEqual(len(overlap), 2)
        self.assertEqual({r["identity"][0] for r in overlap}, {"SOURCE_ONLY", "NATIVE_ID"})
        self.assertTrue(all(r["current"] is None and r["status"] == "CROSS_SOURCE_IDENTITY_CONFLICT"
                            for r in overlap))

    def test_same_scan_with_new_valid_hashes_is_rejected(self):
        self.preview(make_capture(self.base / "one", "same-scan", 11))
        self.commit()
        before = self.output.read_bytes()
        self.preview(make_capture(self.base / "two", "same-scan", 11, text="different observation"))
        self.assert_rejected(before)

    def test_valid_source_replaced_after_preview_cannot_publish(self):
        self.preview(make_workbook(self.base / "baseline.xlsx"))
        self.commit()
        before = self.output.read_bytes()
        directory = self.base / "mutable-source"
        self.preview(make_capture(directory, "mutable", 12))
        self.assertTrue(self.view.confirm_button.instate(["!disabled"]))
        make_capture(directory, "mutable", 12, text="updated after preview")
        self.view.confirm_button.invoke()
        self.assert_rejected(before)

    def test_competing_incomplete_workbook_claim_blocks_unique_key(self):
        self.preview(make_workbook(self.base / "competing.xlsx", competing=True))
        result = self.commit()
        self.assertEqual(result["sourceObservations"], 3)
        first = next(r for r in result["rows"] if r["observations"][0]["externalKey"] == "QA-101")
        self.assertIn(first["status"], {"DUPLICATE_OR_CONFLICTING_KEY", "CROSS_SOURCE_IDENTITY_CONFLICT"})

    def test_legacy_headers_and_date_display_retained(self):
        legacy_headers = (*HEADERS[:4], "群聊名称", HEADERS[-1])
        source = make_workbook(self.base / "legacy.xlsx", headers=legacy_headers, when="2026年6月10日")
        self.preview(source)
        result = self.commit()
        first = next(r["observations"][0] for r in result["rows"] if r["observations"][0]["externalKey"] == "QA-101")
        self.assertEqual(first["category"], "UNIQUE_EXTERNAL_KEY_WAIT_ONES")
        self.assertEqual(first["date"], "2026年6月10日")
        self.assertEqual(first["body"], dict(zip(legacy_headers, ["2026年6月10日", None, PERSON, "Synthetic contact", "QA-101", REMARKS])))

    def test_capture_proof_boolean_cannot_replace_exact_timestamp(self):
        self.preview(make_workbook(self.base / "baseline.xlsx"))
        self.commit()
        before = self.output.read_bytes()
        source = make_capture(self.base / "wrong-proof", "wrong-proof", 11)
        proof_path = source.parent / "capture-proof.json"
        proof = json.loads(proof_path.read_bytes())
        del proof["readThrough"]
        proof["sameReadThrough"] = True
        proof_path.write_bytes(json.dumps(proof).encode("utf-8"))
        self.preview(source)
        self.assert_rejected(before)

    def test_bound_folder_receiver_shares_xlsx_ledger_and_explains_wait_or_conflict(self):
        workbook = make_workbook(self.base / "baseline.xlsx")
        self.preview(workbook)
        self.assertFalse(self.output.exists())
        self.commit()
        baseline = self.output.read_bytes()
        producer = make_capture(self.base / "producer", "scoped-scan", 14, external_key="QA-101")
        folder = self.base / "bound-folder"; folder.mkdir()
        for name in panel.receiver.NAMES[:-1]:
            shutil.copyfile(producer.parent / name, folder / name)
        self.preview(folder)
        self.assertIn("WAIT_FILES", self.view.status.get())
        self.assert_rejected(baseline)
        shutil.copyfile(producer.parent / "capture-proof.json", folder / "capture-proof.json")
        originals = {name: digest((folder / name).read_bytes()) for name in panel.receiver.NAMES}
        self.view.native_tables.set("wrong-table")
        self.preview(folder)
        self.assertIn("BLOCKED", self.view.status.get())
        self.assert_rejected(baseline)
        self.view.native_tables.set("table-synthetic")
        self.view.native_root.set("wrong-root")
        self.preview(folder)
        self.assert_rejected(baseline)
        self.view.native_root.set("synthetic-root")
        self.preview(folder)
        self.assertEqual(self.output.read_bytes(), baseline)
        result = self.commit()
        self.assertIn("LOCAL_RECEIVED", self.view.status.get())
        self.assertEqual((len(result["snapshots"]), result["sourceObservations"]), (2, 3))
        overlap = [r for r in result["rows"] if r["observations"][0]["externalKey"] == "QA-101"]
        self.assertEqual(len(overlap), 2)
        self.assertTrue(all(r["status"] == "CROSS_SOURCE_IDENTITY_CONFLICT" for r in overlap))
        self.assertEqual(originals, {name: digest((folder/name).read_bytes()) for name in panel.receiver.NAMES})
        accepted = self.output.read_bytes()
        self.preview(folder)
        self.assert_rejected(accepted)
        wrong = make_capture(self.base / "other", "scoped-scan", 15, text="different watermark")
        self.preview(wrong)
        self.assert_rejected(accepted)
        proof = folder / "capture-proof.json"
        damaged = json.loads(proof.read_bytes()); del damaged["readThrough"]
        damaged["sameReadThrough"] = True
        proof.write_bytes(json.dumps(damaged).encode("utf-8"))
        self.preview(folder)
        self.assertIn("BLOCKED", self.view.status.get())
        self.assert_rejected(accepted)

    def test_bound_folder_expired_after_preview_preserves_xlsx_baseline(self):
        self.view.cutoff.set("2026-06-15T19:33:00+08:00")
        workbook = make_workbook(self.base / "baseline-expiry.xlsx")
        original_xlsx = digest(workbook.read_bytes())
        self.preview(workbook)
        baseline = self.commit()
        before = self.output.read_bytes()
        baseline_rows = len(self.view.rows.get_children())
        state_files = {p.name: digest(p.read_bytes()) for p in self.output.parent.iterdir() if p.is_file()}
        source = make_capture(self.base / "expiry-folder", "expiry-scan", 14, external_key="QA-101")
        originals = {name: digest((source.parent / name).read_bytes()) for name in panel.receiver.NAMES}
        # Exercise production's dynamic Beijing day, not the fixture date override.
        self.view.native_run_date = None
        with patch.object(panel, "datetime") as clock:
            clock.now.return_value = datetime.fromisoformat("2026-06-15T23:59:00+08:00")
            self.preview(source)
            self.assertTrue(self.view.confirm_button.instate(["!disabled"]))
            self.assertEqual(self.output.read_bytes(), before)
            conflicts = [r for r in self.view.pending["rows"] if r["observations"][0]["externalKey"] == "QA-101"]
            self.assertEqual(len(conflicts), 2)
            self.assertTrue(all(r["status"] == "CROSS_SOURCE_IDENTITY_CONFLICT" and r["current"] is None for r in conflicts))
            self.assertGreater(len(self.view.rows.get_children()), baseline_rows)
            clock.now.return_value = datetime.fromisoformat("2026-06-16T00:01:00+08:00")
            with patch.object(panel.receiver, "receive", wraps=panel.receiver.receive) as receive:
                self.view.confirm_button.invoke()
                receive.assert_not_called()
            self.assertIn("EXPIRED_BATCH", self.view.status.get())
            self.assert_rejected(before)
            self.assertIsNone(self.view.pending)
            self.assertIsNone(self.view.incoming)
            self.assertIsNone(self.view.expected)
            self.assertEqual(len(self.view.rows.get_children()), baseline_rows)
            self.assertEqual(self.view.committed, baseline)
            self.preview(source)
            self.assertIn("BLOCKED", self.view.status.get())
            self.assertIn("过期", self.view.status.get())
            self.assert_rejected(before)
            self.assertEqual(len(self.view.rows.get_children()), baseline_rows)
        self.assertEqual(digest(workbook.read_bytes()), original_xlsx)
        self.assertEqual(originals, {name: digest((source.parent / name).read_bytes()) for name in panel.receiver.NAMES})
        self.assertEqual(state_files, {p.name: digest(p.read_bytes()) for p in self.output.parent.iterdir() if p.is_file()})
        self.assertEqual((baseline["verifiedOnesMatches"], baseline["writeJobs"]), (0, 0))

    def test_bad_native_selection_recover_correct_folder_preserves_batch(self):
        workbook = make_workbook(self.base / "baseline-reselect.xlsx")
        self.preview(workbook)
        baseline = self.commit()
        original = self.output.read_bytes()
        base_rows = len(self.view.rows.get_children())
        good = make_capture(self.base / "good", "good-reselect-scan", 14, external_key="QA-700").parent
        bad = make_capture(self.base / "bad", "bad-reselect-scan", 15, external_key="QA-701").parent
        # A distinct selected directory containing a truncated proof, not an
        # incomplete folder or a changed configuration of the correct folder.
        (bad / "capture-proof.json").write_bytes(b'{"schema":')
        before = {str(p.relative_to(self.base)): digest(p.read_bytes()) for p in
                  (workbook, *(good / n for n in panel.receiver.NAMES), *(bad / n for n in panel.receiver.NAMES))}
        receive_real = panel.receiver.receive
        receipts = []
        def record(*args, **kwargs):
            receipt = receive_real(*args, **kwargs)
            receipts.append(receipt)
            return receipt
        with patch.object(panel.receiver, "receive", side_effect=record) as receive:
            self.preview(good)
            self.assertTrue(self.view.confirm_button.instate(["!disabled"]))
            self.assertEqual(self.output.read_bytes(), original)
            # Selecting another source must invalidate even the pending *good*
            # preview before the bad source's preview is attempted.
            with patch.object(panel.filedialog, "askdirectory", return_value=str(bad)) as picker:
                self.view.choose_json.invoke()
            picker.assert_called_once()
            self.assertTrue(self.view.confirm_button.instate(["disabled"]))
            self.assertIsNone(self.view.pending)
            self.view.confirm_button.invoke()
            receive.assert_not_called()
            self.view.preview_button.invoke()
            self.assertIn("BLOCKED", self.view.status.get())
            self.assert_rejected(original)
            self.assertEqual(self.view.committed, baseline)
            self.assertEqual(len(self.view.rows.get_children()), base_rows)
            self.assertIsNone(self.view.incoming)
            self.assertIsNone(self.view.expected)
            receive.assert_not_called()
            self.preview(good)
            self.assertTrue(self.view.confirm_button.instate(["!disabled"]))
            self.assertEqual(self.output.read_bytes(), original)
            candidate = self.view.incoming
            result = self.commit()
            receive.assert_called_once()
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["status"], "LOCAL_RECEIVED")
        self.assertEqual(receipts[0]["sourceSnapshotSha256"], candidate["sourceSha256"])
        self.assertEqual(receipts[0]["ledgerSha256"], digest(self.output.read_bytes()))
        self.assertEqual((len(result["snapshots"]), result["sourceObservations"]), (2, 3))
        self.assertEqual([s["key"][2] for s in result["snapshots"] if s["kind"] == "NATIVE_INCREMENT"], ["good-reselect-scan"])
        self.assertEqual(result["snapshots"][0], baseline["snapshots"][0])
        self.assertEqual(before, {str(p.relative_to(self.base)): digest(p.read_bytes()) for p in
                                  (workbook, *(good / n for n in panel.receiver.NAMES), *(bad / n for n in panel.receiver.NAMES))})
        self.assertEqual([p.name for p in self.output.parent.iterdir()], ["history-reconciliation.json"])
        print(json.dumps({"status":"PASS", "badSelectionReceiveCalls":0, "correctSelectionReceipts":1,
                          "correctReceipt":receipts[0], "baselinePreserved":True,
                          "allProducerHashesPreserved":True, "snapshots":2, "observations":3, "writeJobs":0}, sort_keys=True))

    def test_shared_stable_identity_groups_only_when_supplied_by_adapter(self):
        """Synthetic normalized records: real XLSX adapter never invents this ID."""
        path = make_capture(self.base / "native", "native", 15)
        inc = panel.ledger.native_snapshot(path, PERSON)
        base = panel.ledger.workbook_snapshot(make_workbook(self.base / "xlsx.xlsx"), PERSON, CUTOFF)
        import copy
        # Explicitly synthetic independent binding at the normalization boundary.
        # Do not use this as a real workbook identity-mapping mechanism.
        observed = copy.deepcopy(inc["observations"][0])
        observed["localId"] = "verified-synthetic-baseline-ref"
        observed["observedAt"] = "2026-06-15T08:00:00+08:00"
        base["observations"] = [observed]
        result = panel.ledger.model([base, inc])
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(len(result["rows"][0]["observations"]), 2)
        self.assertEqual(result["rows"][0]["status"], "WAIT_ONES_VERIFICATION")
        self.assertFalse(result["rows"][0]["writeEligible"])


if __name__ == "__main__":
    unittest.main()
