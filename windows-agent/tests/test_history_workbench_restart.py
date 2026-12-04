"""Real hidden Tk, two independent desktop processes, synthetic local input only."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch

from test_history_workbench import make_workbook, make_capture, digest, PERSON, CUTOFF
import history_workbench_panel as panel


def write_receipt(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)


def fingerprints(base):
    return {"xlsx": digest((base / "baseline.xlsx").read_bytes()),
            "native": {name: digest((base / "native" / name).read_bytes()) for name in panel.receiver.NAMES}}


def state_fingerprints(state):
    assert state.is_dir()
    entries = list(state.iterdir())
    assert all(p.is_file() for p in entries), "unexpected queue or state directory"
    return {p.name: digest(p.read_bytes()) for p in entries}


def view_for(window, state):
    return panel.HistoryPanel(window, state, person=PERSON, cutoff=CUTOFF,
                              root_id="synthetic-root", table_ids=("table-synthetic",),
                              native_run_date=date(2026, 6, 15))


def preview(view, source, native=False):
    picker = "askdirectory" if native else "askopenfilename"
    with patch.object(panel.filedialog, picker, return_value=str(source)) as choice:
        (view.choose_json if native else view.choose_xlsx).invoke()
    choice.assert_called_once()
    assert view.preview_button.instate(["!disabled"])
    view.preview_button.invoke()


def check_read_only(model):
    assert model["verifiedOnesMatches"] == model["writeJobs"] == 0
    assert all(not row["writeEligible"] for row in model["rows"])


def prepare(base):
    assert not list(base.iterdir()), "fresh isolated fixture directory required"
    workbook = make_workbook(base / "baseline.xlsx")
    folder = make_capture(base / "native", "restart-scan", 15, external_key="QA-700").parent
    originals = fingerprints(base)
    state = base / "ledger"
    window = tk.Tk(); window.withdraw()
    try:
        view = view_for(window, state)
        preview(view, workbook)
        assert not view.output.exists()
        assert view.confirm_button.instate(["!disabled"])
        view.confirm_button.invoke()
        baseline_raw = view.output.read_bytes()
        model = json.loads(baseline_raw)
        assert len(model["snapshots"]) == 1 and model["sourceObservations"] == 2
        check_read_only(model)
        preview(view, folder, native=True)
        assert view.output.read_bytes() == baseline_raw
        assert view.confirm_button.instate(["!disabled"])
        original_receive = panel.receiver.receive
        actual_receipts = []
        def record_receive(*args, **kwargs):
            receipt = original_receive(*args, **kwargs)
            actual_receipts.append(receipt)
            return receipt
        with patch.object(panel.receiver, "receive", side_effect=record_receive):
            view.confirm_button.invoke()
        assert len(actual_receipts) == 1 and actual_receipts[0]["status"] == "LOCAL_RECEIVED"
        assert "LOCAL_RECEIVED" in view.status.get()
        raw = view.output.read_bytes()
        model = json.loads(raw)
        receipt = actual_receipts[0]
        assert receipt["ledgerSha256"] == digest(raw)
        assert receipt["ledgerSnapshots"] == len(model["snapshots"]) == 2
        assert receipt["sourceRows"] == 1 and model["sourceObservations"] == 3
        native = next(item for item in model["snapshots"] if item["kind"] == "NATIVE_INCREMENT")
        assert native["sourceSha256"] == receipt["sourceSnapshotSha256"]
        assert native["inputHashes"] == [originals["native"][name] for name in panel.receiver.NAMES]
        assert len(view.rows.get_children()) == len(model["rows"])
        check_read_only(model)
        assert fingerprints(base) == originals
        saved = state_fingerprints(state)
        assert set(saved) == {"history-reconciliation.json"}
        write_receipt(base / "phase-one-receipt.json", {
            "pid": os.getpid(), "baselineSha256": digest(baseline_raw), "inputHashes": originals,
            "stateFiles": saved, "rows": len(model["rows"]), "sourceObservations": model["sourceObservations"],
            "actualReceiverReceipt": receipt, "receiptCalls": len(actual_receipts), "writeJobs": 0})
    finally:
        window.destroy()


def reopen(base):
    first = json.loads((base / "phase-one-receipt.json").read_bytes())
    assert first["pid"] != os.getpid(), "independent process required"
    state = base / "ledger"
    output = state / "history-reconciliation.json"
    original = output.read_bytes()
    assert digest(original) == first["actualReceiverReceipt"]["ledgerSha256"]
    assert state_fingerprints(state) == first["stateFiles"] and fingerprints(base) == first["inputHashes"]
    window = tk.Tk(); window.withdraw()
    try:
        with patch.object(panel.receiver, "receive", wraps=panel.receiver.receive) as receive:
            view = view_for(window, state)
            assert view.committed == json.loads(original)
            assert len(view.rows.get_children()) == first["rows"]
            assert view.source is view.pending is view.incoming is view.expected is None
            assert view.confirm_button.instate(["disabled"])
            assert "已读取" in view.status.get()
            receive.assert_not_called()
            for file, native in ((base / "native", True), (base / "baseline.xlsx", False)):
                preview(view, file, native=native)
                assert "同源同快照" in view.status.get()
                assert view.confirm_button.instate(["disabled"])
                view.confirm_button.invoke()
                receive.assert_not_called()
                assert output.read_bytes() == original
                assert view.committed["sourceObservations"] == first["sourceObservations"]
            check_read_only(view.committed)
            assert len(view.committed["snapshots"]) == 2
            assert state_fingerprints(state) == first["stateFiles"] and fingerprints(base) == first["inputHashes"]
        write_receipt(base / "phase-two-receipt.json", {
            "pid": os.getpid(), "reconstructedLedgerSha256": digest(output.read_bytes()),
            "snapshots": len(view.committed["snapshots"]), "sourceObservations": view.committed["sourceObservations"],
            "openedReadOnly": True, "nativeDuplicates": 1, "xlsxDuplicates": 1, "additionalReceipts": 0,
            "sourceAndStateBytesUnchanged": True, "writeJobs": 0})
    finally:
        window.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("prepare", "reopen"))
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    if args.phase:
        # Never accept an existing product/production state directory.
        assert args.root and args.root.name.startswith("ones-history-restart-")
        assert args.root.resolve().parent == Path(tempfile.gettempdir()).resolve()
        (prepare if args.phase == "prepare" else reopen)(args.root)
    else:
        assert args.root is None
        base = Path(tempfile.mkdtemp(prefix="ones-history-restart-"))
        # These contain synthetic originals and two receipts only; retained for
        # independent inspection, not included in the staged package.
        for phase in ("prepare", "reopen"):
            subprocess.run([sys.executable, "-B", __file__, "--phase", phase, "--root", str(base)],
                           check=True, timeout=30)
        first = json.loads((base / "phase-one-receipt.json").read_bytes())
        second = json.loads((base / "phase-two-receipt.json").read_bytes())
        assert first["pid"] != second["pid"]
        assert first["actualReceiverReceipt"]["ledgerSha256"] == second["reconstructedLedgerSha256"]
        print(json.dumps({"status": "PASS", "scope": "actual-hidden-Tk-two-process-synthetic",
                          "fixtureDir": str(base), "first": first, "second": second}, sort_keys=True))
