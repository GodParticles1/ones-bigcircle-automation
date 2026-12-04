"""One bounded receive pass for an explicitly bound LOCAL raw-history batch.

No task creation, attachment downloads, CASE_FEED, Spool/Relay jobs or ONES IO.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path

import history_workbench as ledger
import history_private_path as private_path

NAMES = ("scan.json", "plan.json", "raw-pages.json", "capture-proof.json")
_UNSET = object()


def checked_directories(batch, state):
    need = ledger.history.require
    batch, state = private_path.local_root(batch), private_path.local_root(state)
    need(batch != state and batch not in state.parents and state not in batch.parents,
         "DISTINCT_PRIVATE_DIRECTORIES_REQUIRED")
    need(batch.is_dir() and (not state.exists() or state.is_dir()), "PRIVATE_DIRECTORY_MISSING")
    return batch, state


def inspect_batch(batch, state, *, person, root_id, table_ids, run_date):
    """Read-only scoped preview, shared by the local receiver and desktop."""
    need = ledger.history.require
    batch, state = checked_directories(batch, state)
    # Explicit deployment scope; producer declarations alone do not authorize it.
    need(ledger.history.identifier(person) and ledger.history.identifier(root_id)
         and 0 < len(table_ids) == len(set(table_ids))
         and all(ledger.history.identifier(t) for t in table_ids), "SCOPE_REQUIRED")
    missing = sum(not (batch / name).is_file() for name in NAMES)
    if missing:
        return {"status": "WAIT_FILES", "missingFiles": missing, "writeJobs": 0}
    before = [ledger.history.sha(private_path.read_leaf(batch, name, ledger.history.MAX_INPUT)) for name in NAMES]
    incoming = ledger.native_snapshot(batch / "scan.json", person)
    need(before == incoming["inputHashes"], "SOURCE_BYTES_CHANGED")
    need(incoming["key"][1] == root_id, "SCAN_ROOT_SCOPE_MISMATCH")
    need(incoming["key"][3] == run_date.isoformat(), "SCAN_DAY_MISMATCH")
    need({entry["tableId"] for entry in incoming["coverage"]} == set(table_ids), "TABLE_SCOPE_MISMATCH")
    need(before == [ledger.history.sha(private_path.read_leaf(batch, name, ledger.history.MAX_INPUT)) for name in NAMES],
         "SOURCE_BYTES_CHANGED")
    return {"status": "READY", "incoming": incoming}


def receive(batch, state, *, person, root_id, table_ids, run_date,
            expected_snapshot=None, expected_ledger=_UNSET):
    """One local receive pass; optional exact desktop-preview compare-and-set."""
    need = ledger.history.require
    batch, state = checked_directories(batch, state)
    need(state.is_dir(), "PRIVATE_DIRECTORY_MISSING")
    inspected = inspect_batch(batch, state, person=person, root_id=root_id,
                              table_ids=table_ids, run_date=run_date)
    if inspected["status"] == "WAIT_FILES":
        return inspected
    incoming = inspected["incoming"]
    if expected_snapshot is not None:
        need(incoming == expected_snapshot, "SOURCE_CHANGED_REPREVIEW")
    path = state / "history-reconciliation.json"
    expected = private_path.read_leaf(state, path.name, ledger.MAX_LEDGER) if path.exists() else None
    if expected_ledger is not _UNSET:
        need(expected == expected_ledger, "LEDGER_CHANGED_REPREVIEW")
    old = ledger.load_ledger(path)
    pending, status = ledger.append_snapshot(old, incoming)
    # No write/ACK if the selected producer changed any original since validation.
    after = [ledger.history.sha(private_path.read_leaf(batch, name, ledger.history.MAX_INPUT)) for name in NAMES]
    need(incoming["inputHashes"] == after, "SOURCE_BYTES_CHANGED")
    outcome, digest = ledger.save_ledger(path, pending, expected)
    need(outcome == ("DUPLICATE" if status == "DUPLICATE" else "SAVED"), "UNEXPECTED_SETTLEMENT")
    # Receipt follows independent readback, never the producer's hash alone.
    need(ledger.history.sha(private_path.read_leaf(state, path.name, ledger.MAX_LEDGER)) == digest
         and ledger.load_ledger(path) == pending, "LEDGER_READBACK_UNVERIFIED")
    return {"status": "DUPLICATE" if status == "DUPLICATE" else "LOCAL_RECEIVED",
            "sourceSnapshotSha256": incoming["sourceSha256"], "ledgerSha256": digest,
            "sourceRows": len(incoming["observations"]), "ledgerSnapshots": len(pending["snapshots"]),
            "authority": incoming["authority"], "writeJobs": 0}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch-dir", type=Path, required=True)
    p.add_argument("--state-dir", type=Path, required=True, help="Existing distinct isolated local history state")
    p.add_argument("--person", required=True)
    p.add_argument("--root-id", required=True)
    p.add_argument("--table", action="append", required=True)
    p.add_argument("--run-date", help="Explicit Beijing date only for isolated synthetic replay")
    args = p.parse_args(argv)
    try:
        run_date = ledger.xlsx.parse_day(args.run_date) if args.run_date else datetime.now(ledger.xlsx.BEIJING).date()
        ledger.history.require(run_date is not None, "INVALID_RUN_DATE")
        receipt = receive(args.batch_dir, args.state_dir, person=args.person, root_id=args.root_id,
                          table_ids=args.table, run_date=run_date)
        print(json.dumps(receipt, sort_keys=True))
        return 4 if receipt["status"] == "WAIT_FILES" else 0
    except ledger.scheduled.WaitScan:
        print('{"status":"WAIT_SCAN","writeJobs":0}')
        return 4
    except (ValueError, KeyError, OSError, TypeError, OverflowError):
        # Never print producer text, personal identifiers or paths.
        print('{"status":"BLOCKED","writeJobs":0}')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
