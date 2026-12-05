"""Drive XLSX and the four-file JSON import with synthetic data only."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import history_completion as completion
import history_workbench as ledger
import history_workbench_panel as panel
from import_xlsx_history import HEADERS, wire

PERSON = "Fixture Owner"
DAY = "2026-06-15"


def workbook(path):
    book = Workbook()
    sheet = book.active
    sheet.title = "ZXD260615-260621"
    sheet.append(HEADERS)
    for number, remarks in (("QA-101", None), ("QA-202", "根因：合成根因"),
                            (None, "解决办法：合成处理办法"),
                            ("QA-404", "正在排查，无明确结论")):
        sheet.append((DAY, None, PERSON, None, number, remarks))
    book.save(path)
    book.close()


def capture(directory):
    directory.mkdir()
    week = {"weekStart": DAY, "tableId": "table-fixture"}
    plan = {"schema": ledger.history.PLAN, "rootId": "fixture-root", "person": PERSON,
            "from": DAY, "to": DAY, "weeks": [week]}
    rows = [{"recordId": f"fixture-{i}", "date": DAY, "handlerPersons": [PERSON], "dutyPersons": [],
             "contactPersons": [], "groupChatName": "", "sourceTicketKey": key,
             "remarks": remarks, "caseStatus": "CONFIRMED_REAL_CASE"}
            for i, (key, remarks) in enumerate((("QA-202", "解决办法：合成处理办法"), ("QA-909", None)), 1)]
    table = dict(week, rootId=plan["rootId"], queryFrom=DAY, queryTo=DAY, queryPerson=PERSON,
                 readProofId="fixture-proof", readStatus="READ_COMPLETE", totalRows=len(rows), pageCount=1,
                 pages=[dict(index=1, readId="fixture-page", hasMore=False, rows=rows)])
    snapshot = {"schema": ledger.history.SNAPSHOT, "tables": [table]}
    moment = DAY + "T16:00:00+08:00"
    scan = {"schema": ledger.scheduled.SCAN, "stage": "SCAN_COMPLETE", "scanId": "fixture-scan",
            "nativeReceiptId": "fixture-scan-proof", "rootId": plan["rootId"], "person": PERSON,
            "window": {"from": DAY, "to": DAY}, "weekTables": [week],
            "readThrough": moment, "completedAt": DAY + "T16:01:00+08:00"}

    def write(name, value):
        raw = wire(value)
        (directory / name).write_bytes(raw)
        return ledger.history.sha(raw)

    write("capture-proof.json", {"schema": ledger.scheduled.CAPTURE, "scanId": scan["scanId"],
          "nativeReceiptId": "fixture-capture-proof", "scanSha256": write("scan.json", scan),
          "planSha256": write("plan.json", plan), "rawSnapshotSha256": write("raw-pages.json", snapshot),
          "readThrough": moment, "startedAt": DAY + "T16:02:00+08:00", "completedAt": DAY + "T16:03:00+08:00"})


def reopen(state, key):
    root = tk.Tk()
    root.withdraw()
    try:
        app = panel.HistoryPanel(root, state)
        app.completion_button.invoke()
        work = app.completion_queue
        work.table.selection_set(key)
        root.update()
        assert work.inputs["treatment"].get("1.0", "end-1c") == "人工合成处置"
        assert work.original.get("1.0", "end-1c") == "根因：合成根因"
        work.preview_button.invoke()
        text = work.preview_text.get("1.0", "end-1c")
        assert "根因（来源）：合成根因" in text
        assert "处理办法（人工草稿）：人工合成处置" in text
        assert "待核准工单与现值" in text
    finally:
        root.destroy()


class CompletionAcceptance(unittest.TestCase):
    def test_xlsx_json_filter_local_draft_and_new_process(self):
        with TemporaryDirectory(prefix="ones-completion-fixture-") as temp:
            base = Path(temp)
            excel, batch, state = base / "fixture.xlsx", base / "capture", base / "state"
            workbook(excel)
            capture(batch)
            original = {p: p.read_bytes() for p in [excel, *batch.iterdir()]}
            master = tk.Tk()
            master.withdraw()
            try:
                view = panel.HistoryPanel(master, state, person=PERSON, cutoff="2026-06-20T10:00:00+08:00",
                                          root_id="fixture-root", table_ids=("table-fixture",),
                                          native_run_date=date.fromisoformat(DAY))
                def confirm(path, kind):
                    view.select(path, kind)
                    view.preview_button.invoke()
                    self.assertIsNotNone(view.pending)
                    view.confirm_button.invoke()

                def select(queue, digest):
                    queue.table.selection_set(digest)
                    master.update()

                def treatment(queue, text):
                    widget = queue.inputs["treatment"]
                    widget.delete("1.0", "end")
                    widget.insert("1.0", text)
                    queue.save_button.invoke()
                    master.update()

                confirm(excel, "XLSX")
                view.completion_button.invoke()
                work = view.completion_queue
                key, = [e["digest"] for e in work.entries.values() if e["number"] == "QA-202"]
                select(work, key)
                treatment(work, "原先的人工草稿")
                work.preview_button.invoke()
                self.assertIn("原先的人工草稿", work.preview_text.get("1.0", "end-1c"))

                confirm(batch, "NATIVE")
                before = view.output.read_bytes()
                self.assertEqual(work.preview_text.get("1.0", "end-1c"), "")
                self.assertIn("本地账本已更新", work.ack.get())
                self.assertEqual(work.inputs["treatment"].get("1.0", "end-1c"), "原先的人工草稿")
                work.reload()
                entries = list(work.entries.values())
                self.assertEqual(len(entries), 6)
                counterpart = [e for e in entries if e["number"] == "QA-202"]
                self.assertEqual(len(counterpart), 2)
                self.assertTrue(all({"SOURCE_CONFLICT", "KEY_CONFLICT"} <= set(e["reasons"]) for e in counterpart))
                self.assertTrue(any("ROOT_MISSING" in e["reasons"] and "KEY_MISSING" in e["reasons"] for e in entries))
                self.assertEqual(sum("EMPTY_REMARKS" in e["reasons"] for e in entries), 2)
                self.assertTrue(all("KEY_UNVERIFIED" in e["reasons"] for e in entries))
                other, = [e["digest"] for e in counterpart if e["digest"] != key]
                self.assertIsNone(work.entries[other]["draft"])
                select(work, other)
                treatment(work, "增量独立草稿")
                self.assertEqual(work.entries[key]["draft"]["treatment"], "原先的人工草稿")
                self.assertEqual(work.entries[other]["draft"]["treatment"], "增量独立草稿")
                work.filter.set("处理办法未明确")
                work.render()
                self.assertIn(key, work.table.get_children())

                secondary = tk.Toplevel(master)
                secondary.withdraw()
                second = panel.HistoryPanel(secondary, state)
                second.completion_button.invoke()
                stale = second.completion_queue
                select(stale, key)
                stale.preview_button.invoke()
                self.assertIn("原先的人工草稿", stale.preview_text.get("1.0", "end-1c"))
                select(work, key)
                treatment(work, "人工合成处置")
                before_rejection = (state / completion.FILE).read_bytes()
                stale.save_button.invoke()
                self.assertIn("无法保存", stale.ack.get())
                self.assertEqual(stale.preview_text.get("1.0", "end-1c"), "")
                self.assertEqual(stale.inputs["treatment"].get("1.0", "end-1c"), "原先的人工草稿")
                self.assertEqual((state / completion.FILE).read_bytes(), before_rejection)
                self.assertEqual(set(completion.read_drafts(state)), {key, other})
            finally:
                master.destroy()
            run = subprocess.run([sys.executable, "-B", __file__, "--reopen", str(state), key],
                                 capture_output=True, text=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual((state / "history-reconciliation.json").read_bytes(), before)
            self.assertEqual({p: p.read_bytes() for p in original}, original)
            committed = json.loads(before)
            self.assertEqual((committed["verifiedOnesMatches"], committed["writeJobs"]), (0, 0))
            self.assertTrue(all(not row["writeEligible"] for row in committed["rows"]))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--reopen":
        reopen(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main(verbosity=2)
