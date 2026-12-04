# History workbench candidate (local review only)

The original XLSX baseline and declared native incremental capture now flow into
one local review ledger. This does **not** produce CASE_FEED or dispatch an ONES
inventory or write job. Keep the current formal Relay unchanged.

```powershell
python -B windows-agent/history_workbench_panel.py --state-dir <new-private-history-state>
python -B scripts/build-history-workbench-desktop.py --output <new-candidate-folder>
```

The standalone package opens directly via `Open-ONES-History.cmd` and uses
verified, candidate-specific history state beside the package. It does not
include or modify the former RC5 desktop, formal inbox, Relay queue, or installed
extension. No network listener is started. The original RC5 derivative is
not part of this source migration. The launcher expects the existing local
Codex Python runtime with Tk and openpyxl; the direct Python entry works with
an equivalent installed runtime.

## Operator path (manual-assisted, not native scheduled delivery)

1. In the history panel enter the approved handler and XLSX date scope/cutoff.
   Choose the original XLSX, click **Preview** and then **Generate local JSON**.
2. In ordinary Big-circle `在电脑工作` use `指定文件夹` to choose a fresh
   private local folder. Use only the already approved source and exact native
   same-day successful scan watermark. Require all four canonical originals
   described below. Wait for completion; never copy a partially produced file.
3. In the **same** history panel enter the independently authorized root and
   comma-separated subtable IDs (not inferred from the incoming files). Choose
   that one local folder, click Preview, inspect pending/conflicts, then click
   Generate local JSON once. The shared local receiver rechecks all originals,
   compares the exact prior ledger, and performs durable readback. `LOCAL_RECEIVED`
   is a local structural receipt, not proof of native source authority or ONES
   matching. The panel does not accept a chat attachment as automatic delivery.

The selected workbook and producer folder are never changed. `WAIT_FILES`
means an original is missing; `WAIT_SCAN` means valid same-day scan evidence is
absent. Incorrect table scope, proof, watermark, or same-scan conflicting bytes
are BLOCKED and leave the existing ledger unchanged. No preview writes to disk.
An increment previewed just before Beijing midnight is not eligible for
confirmation on the following day: revalidation returns `EXPIRED_BATCH`,
restores the durable ledger view and clears the outdated preview. Re-selecting
the same stale folder is BLOCKED. A newer workbook observation is never
silently overwritten by an older increment or an overlapping external key.

### Ordinary desktop capture contract (do not put this in the live schedule)

Use the approved handler/root/subtable IDs and planned date range; replace
only the placeholders below with independently checked scope before asking the
ordinary desktop assistant to run. Do not use an old watermark, guessed IDs,
business records outside that scope, a generated script, or a robot.

> Read-only ordinary `在电脑工作` capture, in the selected fresh `指定文件夹`.
> Use only `[approved scope]` and the original same-Beijing-day successful
> `SCAN_COMPLETE` from `每日值班记录录入`. If that native receipt, exact
> `scanId`, `scan_window_end` or actual page/record evidence is missing, report
> WAIT_SCAN/BLOCKED, do not fabricate output. Preserve all scoped original rows,
> including no external ID, ambiguity, other platform, incomplete/control and
> zero tables; no field rewrite or source/ONES modification. Produce four data
> files, UTF-8 no BOM or final newline; SHA-256 on actual closed file bytes:
> `scan.json` (`ones.native-scan-evidence/v1`): stage SCAN_COMPLETE, scanId,
> nativeReceiptId, rootId, person, window `{from,to}`, weekTables
> `[{weekStart,tableId}]`, completedAt, readThrough (exact source watermark,
> timezone-bearing ISO timestamp string). `plan.json`
> (`ones.history-read-plan/v1`): same rootId/person/from/to/weeks.
> `raw-pages.json` (`ones.history-raw-pages/v1`): tables with rootId, tableId,
> weekStart, queryFrom, queryTo, queryPerson, readStatus, readProofId, totalRows,
> pageCount, pages `[{index,readId,hasMore,rows}]`, all native row IDs and raw
> fields. Never invent page identities, counts, an empty table or a date.
> `capture-proof.json` (`ones.native-raw-capture-evidence/v1`): same scanId,
> independent nativeReceiptId, scanSha256, planSha256, rawSnapshotSha256,
> readThrough timestamp STRING exactly equal to scan.readThrough (not Boolean),
> startedAt, completedAt. Publish complete originals only into the selected
> folder. No Windows ACK check, dedup, scripts or commands; QT owns receipt
> and exact dedup. Return status, counts and hashes only.

Original bytes, identities, capture proof, original notes, attribution and
row-count evidence remain local. The source workbook is identified by SHA-256;
workbook sheet, row and row digest are locators only. Native records have a
root/table/record tuple, not a page position; capture times are observations,
not independently proven record revision numbers. Same-ID differing observations
wait for version evidence; the latest observed item is not an approved value.
Overlapping external-key claims at different identities remain conflicts.
XLSX exports lacking native IDs cannot silently align to the native source.
Do not invent a mapping or use a YF hint to equate an external identifier.
The history view accepts only the two observed exact six-column header variants,
and compares an exact year/month/day legacy display as a date while retaining
its original string and header. Earlier/out-of-scope sheets are not opened.

The local `history-reconciliation.json` preserves every accepted snapshot and
observation. Reopen/readback does not reexecute. Duplicate byte-identical input
does not produce another observation; same scan key with different evidence or
scope changes are blocked. Preview produces no file. Confirm rereads the exact
source and checks the ledger's prior bytes under an exclusive local lock;
publish is atomic. An interrupted lock is a review stop, not an automatic retry.
No result claims a real ONES match or writer authorization; all rows have
`writeEligible=false` and aggregate `writeJobs=0`.

For isolated operator-entry verification, run `Open-ONES-History.cmd --test`.
This uses hidden actual Tk controls, a synthetic workbook and exact named
native fixture files, and the real local receiver. No browser foreground,
Relay port or production job is used.
For only the new cross-midnight acceptance, run
`Open-ONES-History.cmd --test-expiry`.
For the independent process restart acceptance, run
`Open-ONES-History.cmd --test-restart`. Two hidden Tk processes share one
isolated synthetic state; the first confirms XLSX then native capture, the
second reads the durable ledger and replays both input selections. The test
retains the synthetic originals and two QA receipt files under a fresh temp
directory. The product's receive receipt is a returned result; ledger and
source hashes are durable. The QA receipt does not add a production ACK file.
No additional ACK file is required for this local-history contract. The
formal CASE_FEED watcher and its Spool `TRANSPORT_ACK`/paired reconciliation
receipts are separate interfaces; do not relabel a history ledger as either.
For the bad-selection recovery check, use `Open-ONES-History.cmd --test-reselect`:
select a different malformed capture while a valid preview is pending, then
reselect the correct folder and confirm once. The prior ledger and all source
bytes must remain intact, and only the correctly selected snapshot may enter.
