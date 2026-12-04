# Offline two-week worksheet reconciliation

Only a user-exported, explicitly selected local XLSX and two exact consecutive
week names are accepted. This does not authenticate the original Smartsheet,
schedule, native record ID, or ONES inventory. Hash the workbook first; keep
it unchanged. The source identity is file SHA + sheet + physical row number +
canonical six-cell digest, never a native record identifier.

```powershell
python -B windows-agent/import_xlsx_history.py --xlsx source.xlsx --sheet ZXD260601-260607 --sheet ZXD260608-260614 --person "Test Owner" --from-date 2026-06-01 --cutoff "2026-06-11T19:33:34+08:00" --expected-sha <actual-workbook-sha256> --output new-private-dir
python -B -m unittest discover -s windows-agent/tests -p test_xlsx_history.py -v
```

The typed read-only loader resets incorrect sheet dimensions and reads only
selected sheets with the six known headers. It rejects external-link and VBA
parts and formula/error cells instead of executing them. Every selected source
row has a locator/digest. Complete target-handler records and applicable
checkpoint rows have exact original cells; other-handler bodies are not copied.
Missing or ambiguous external keys, YF-only references and duplicate claims are
retained. Intraday cutoff cannot be proven by a date-only case row; rows on the
cutoff day cannot automatically become reconciliation candidates. A checkpoint
timestamp in its remarks does not independently establish a newer SCAN_COMPLETE.

`two-week-reconciliation.json` and `receipt.json` are local isolated data files
in a fresh output directory, never a formal CASE_FEED or Spool ref. A unique
external key is only a candidate for an exact ONES lookup. No ONES read or
write is dispatched, and long unstructured remarks remain unaltered rather
than being converted into fabricated root causes. Verify row counts and
locators against the unchanged original before any authorized read-only
preview using the existing verification gates.
