"""Synthetic classification boundaries, no workbook writes."""
import sys
from datetime import date, datetime
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from import_xlsx_history import classify, HEADERS


def row(group, handler="Test Owner", d="2026-11-23", remarks="original notes"):
    return [d, "Test Owner", handler, "Contact", group, remarks]


class XlsxHistoryTests(unittest.TestCase):
    def test_counts_nonmatch_and_controls_are_preserved(self):
        data = [("ZXD261123-261129", [
            (2, row("QA-12")), (3, row("nothing")), (4, row("YF-99")),
            (5, row("QA-13")), (6, row("QA-13")),
            (7, ["2026-11-23","Test Owner","","","","CHECKPOINT_MARKER"]),
            (8, ["","","","","",""]),
            (9, row("QA-15", handler="Other")),
        ]), ("ZXD261130-261206", [(2, row("QA-16", d="2026-12-02"))])]
        rows, sums = classify(data, "a"*64, "Test Owner", date(2026,11,23),
                              datetime.fromisoformat("2026-12-02T19:33:34+08:00"))
        self.assertEqual(sum(s["sourceRows"] for s in sums), len(rows))
        self.assertEqual(sums[0]["uniqueExternalKeyCandidates"], 1)
        self.assertEqual(sums[0]["targetMissingKeyRows"], 1)
        self.assertEqual(sums[0]["targetYfOnlyRows"], 1)
        self.assertEqual(sums[0]["targetDuplicateOrConflictRows"], 2)
        self.assertEqual(sums[0]["checkpointRows"], 1)
        self.assertEqual(sums[0]["emptyRows"], 1)
        self.assertNotIn("rawCells", rows[7])
        self.assertEqual(rows[0]["rawCells"], dict(zip(HEADERS, data[0][1][0][1])))
        self.assertTrue(all(r["nativeRecordId"] is None for r in rows))
        self.assertEqual(sums[1]["targetIntradayUnverifiedRows"], 1)

    def test_cross_handler_duplicate_does_not_appear_unique(self):
        data = [("ZXD261123-261129", [(2, row("9QA-42")), (3, row("9QA-42", handler="Other"))])]
        rows, sums = classify(data, "b"*64, "Test Owner", date(2026,11,23),
                              datetime.fromisoformat("2026-12-02T19:33:34+08:00"))
        self.assertEqual(rows[0]["category"], "DUPLICATE_OR_CONFLICTING_KEY")
        self.assertEqual(sums[0]["uniqueExternalKeyCandidates"], 0)
        self.assertNotIn("rawCells", rows[1])

    def test_outside_date_preserved_and_no_candidate(self):
        data = [("ZXD261123-261129", [(2, row("QA-12", d="2026-10-23"))])]
        rows, sums = classify(data, "c"*64, "Test Owner", date(2026,11,23),
                              datetime.fromisoformat("2026-12-02T19:33:34+08:00"))
        self.assertEqual(rows[0]["rawCells"]["日期"], "2026-10-23")
        self.assertEqual(sums[0]["outsideOrUnknownDateRows"], 1)
        self.assertEqual(sums[0]["uniqueExternalKeyCandidates"], 0)


if __name__ == "__main__":
    unittest.main()
