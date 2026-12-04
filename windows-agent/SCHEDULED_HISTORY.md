# Scheduled raw capture -> local archive -> isolated per-table review

This is a local candidate, not a deployed timer or native producer. Do not change
the existing duty-log task, schedule, authorized root/table range, or formal
single-table CASE_FEED intake. The independent export job must use only the
existing authorized native read and file capability, not rescan chats or execute
another duty-log run.

## Native task body (replacement, not a second timer)

Keep the explicitly approved workday cadence after the original duty-log run.
Changing the native schedule is outside this importer. Before reading, verify the
**original duty-log** task's successful SCAN_COMPLETE receipt for the same
Beijing day, with exact root, target person, actual authorized table IDs and
window/watermark. If absent, stale, still running, incomplete, or inconsistent,
return WAIT_SCAN; do not reuse yesterday's output or broaden the window.

Read the original authorized rows in the scoped table(s), without filtering by
external ticket number, whether the root cause is structured, or whether ONES
can match. Preserve native page/row IDs, row counts, date values and display
values, original structured fields and full remarks. Include valid zero-row
and missing/unverified tables separately. Do not infer IDs/dates, rewrite
remarks, generate code/scripts, run shell commands, or modify any source/ONES
record. Save the raw returned data/proof as data files only, using an exclusive
new private batch directory **outside the formal inbox**. Do not move or rewrite
previous batches. If the supported native reader cannot produce an independently
checkable original response or cannot write the private directory, record
BLOCKED/WAIT_LOCAL_RECEIPT; do not represent generated prose, a chat attachment,
or a manually downloaded file as automatic delivery.

Native source evidence and an independently reviewed plan must be retained
locally. The two declarations below are adapters for that independently
verified evidence, not a substitute for it. Do not create a declaration from
the same generated output to certify itself.

## Local command

The plan and raw snapshot formats are in [HISTORY_ARCHIVE.md](HISTORY_ARCHIVE.md).
The following **synthetic** examples illustrate the additional evidence fields.

```json
{"schema":"ones.native-scan-evidence/v1","stage":"SCAN_COMPLETE",
 "scanId":"synthetic-scan","nativeReceiptId":"synthetic-original-scan-receipt",
 "rootId":"synthetic-root","person":"Test Owner",
 "window":{"from":"2026-06-15","to":"2026-06-15"},
 "weekTables":[{"weekStart":"2026-06-15","tableId":"synthetic-table"}],
 "completedAt":"2026-06-15T19:35:00+08:00",
 "readThrough":"2026-06-15T19:33:00+08:00"}
```

```json
{"schema":"ones.native-raw-capture-evidence/v1",
 "scanId":"synthetic-scan","nativeReceiptId":"synthetic-independent-capture-receipt",
 "scanSha256":"<exact scan declaration bytes>",
 "planSha256":"<exact plan bytes>","rawSnapshotSha256":"<exact snapshot bytes>",
 "readThrough":"2026-06-15T19:33:00+08:00",
 "startedAt":"2026-06-15T19:36:00+08:00",
 "completedAt":"2026-06-15T19:39:00+08:00"}
```

```powershell
python -B windows-agent/stage_scheduled_history.py --scan scan.json --proof capture-proof.json --plan plan.json --snapshot raw-pages.json --output new-private-archive
python -B -m unittest discover -s windows-agent/tests -p test_scheduled_history.py -v
```

The default date is today's Beijing calendar date. `--run-date` is only for
isolated replay. No new watcher or schedule is installed. This entry compares
the original scan boundary with the declared plan, exact capture bytes and
capture timeline (the capture-proof `readThrough` field must be the exact same
timestamp string as `scan.readThrough`, never a `sameReadThrough` boolean), then
delegates to the lossless archive. It preserves all
records in the archive plus separate read-only table review files. A unique
source row awaiting source and ONES identity verification is a review candidate,
not a match or accepted write; only the existing selected-record and batch-preview
gates can proceed on genuine scoped proof.

| Exit | Meaning |
| --- | --- |
| 0 | Structural archive complete; final local receipt written, no write jobs |
| 3 | Partial archive preserved, no review candidates |
| 4 | WAIT_SCAN; no new archive |
| 2 | Invalid scope/evidence/hash/timeline or existing output; no new accepted receipt |

The archive receipt is not the raw capture's provenance, transport ACK, or ONES
write acceptance. Source authority stays DECLARED_NOT_INDEPENDENTLY_VERIFIED.
The first live verification must independently check the native read proof,
automatic physical appearance on QT, and that the original scheduled task did
not run twice. The live timer and formal intake remain unchanged by this code.

## Bound local capture receive (candidate, not installed)

An ordinary user-authorized desktop session may have a supported private-folder
file capability. That does not show that a scheduled native identity can use the
same Windows folder. Never infer a device binding from the ordinary session or
call a manually retrieved chat attachment an automatic file delivery.

Once an authorized producer actually places all four canonical files in one
explicitly configured private batch directory on Windows, the same history
ledger has a bounded local receive entry (no recursive scan, transport or jobs):

```powershell
python -B windows-agent/receive_history_capture.py --batch-dir <one-exact-batch-directory> --state-dir <separate-private-history-ledger> --person "Test Owner" --root-id synthetic-root --table synthetic-table
python -B -m unittest discover -s windows-agent/tests -p test_receive_history_capture.py -v
```

The exact root, person and all expected table IDs are explicit local operator
configuration. Missing files return WAIT_FILES; validated local receive returns
LOCAL_RECEIVED with durable ledger digest; same input returns DUPLICATE; wrong
scope/day/proof or differing same-scan bytes block without changing the ledger.
This is a local structural receipt, not a transport ACK or independent proof of
native origin. No scheduler, credentials, or producer execution is installed.
The remaining upstream acceptance requires the platform's authorized scheduled
identity to support the configured desktop folder (or a separately approved,
documented shared-file delivery interface), and one scheduled run with a fresh
synthetic batch, no download click, actual bytes in Windows and matching receipt.
