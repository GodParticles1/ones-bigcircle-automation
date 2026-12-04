# Offline history archive (isolated QA candidate)

The raw read, history archive and ONES preview are three distinct stages.
Do not reconstruct missing raw records from an earlier CASE_FEED, generated
script, summary, or matching inventory. Keep all source material on the
authorized local machine, outside the formal drop directory.

## 1. Native source capture

Prepare a separate reviewed read plan using the actual root and stable subtable
IDs from the authorized source, not table names inferred by a generator.
Use inclusive calendar-local ISO dates (Monday starts the standard week).
If a cutoff has an intraday watermark, the native source must separately prove
the cutoff; the date-only archive cannot prove an intraday read. Include each
week, including missing and legitimately empty weeks. An unknown table ID is
null, never a guessed identifier.

Source plan file (`ones.history-read-plan/v1`):

```json
{"schema":"ones.history-read-plan/v1","rootId":"synthetic-root",
 "person":"Test Owner","from":"2026-06-01","to":"2026-06-07",
 "weeks":[{"weekStart":"2026-06-01","tableId":"synthetic-week"}]}
```

Source snapshot file (`ones.history-raw-pages/v1`):

```json
{"schema":"ones.history-raw-pages/v1","tables":[
 {"rootId":"synthetic-root","tableId":"synthetic-week",
  "weekStart":"2026-06-01","queryFrom":"2026-06-01","queryTo":"2026-06-07",
  "queryPerson":"Test Owner","readStatus":"READ_COMPLETE",
  "readProofId":"native-proof-id","totalRows":0,"pageCount":1,
  "pages":[{"index":1,"readId":"native-page-id","hasMore":false,"rows":[]}]}
]}
```

Use the actual native returned page/row evidence; keep the native proof files
and their independent origin verification alongside the snapshot. The declaration
above is a format example, **not** proof of native access. Preserve original
columns and raw date values, display dates, handler/contact arrays, names and
remarks. The normalized row view may carry `recordId`, `sourceTable`,
`date` (only an independently established ISO calendar date), `dateDisplay`
(if independently established as ISO), `handlerPersons`, `dutyPersons`,
`contactPersons`, `groupChatName`, `sourceTicketKey`, `remarks`, and
`caseStatus`. Keep non-ISO or conflicting values in the raw record; do not
guess a date unit, owner, confirmed status or external key. Unknown fields
remain in the original record. Partial pages/missing tables are not empty.

## 2. Deterministic archive

```powershell
python -B windows-agent/build_history_archive.py --plan plan.json --snapshot raw-pages.json --output new-private-archive
python -B -m unittest discover -s windows-agent/tests -p test_history_archive.py -v
```

Output uses a fresh directory and keeps exact original plan/snapshot bytes,
the complete row classification (including source position and raw value), and
a final archival receipt with digests. Status `VERIFIED_ZERO` means the
submitted metadata and zero-row page agree, not independent authentication.
Missing, partial, invalid and unexpected tables cannot establish full coverage.
Dates outside a week or the requested date window, ambiguous ownership and
conflicting dates prevent the fidelity gate. All captured rows remain; category
counts must sum to the original count. Control, incomplete and unconfirmed
rows remain in this archive and are never promoted into a confirmed-case feed.
No external key, only ONES display ID, ambiguous title, and duplicate external
key are separate review cases; no row is dropped merely because it cannot
be matched or its remarks lack normalized sections. Title key derivation is
inventory-independent, including digit-leading ASCII prefixes with a letter.
Duplicate or ambiguous claims must not produce a supposedly unique target.

Exit 0 means the submitted archive passed the structural and fidelity checks;
exit 3 preserves a partial archive and its receipt; exit 2 rejects bad inputs
or an existing output directory. A receipt is an archive completion marker,
never a Spool ACK or source-authority attestation. The module has no network,
Relay, formal intake, schedule or Writer entry point.

## 3. Separate preview

The archive only identifies rows for further verification, and always emits
zero verified previews and zero write jobs. A validated source identity and
fresh exact ONES read are separate prerequisites. Use the existing
`root-cause-sync/selected_record.py` and `batch_preview.py` gates with
the chosen source row and genuine scoped read evidence. Do not use a display
ID as an external key, downgrade a failed receipt, or put this multi-table
archive in the formal single-table receiver. An isolated single-table
CASE_FEED may be separately materialized only after its own contract and source
checks; this command does not do that.
