# Reconciliation pipeline

Read-only exact-key matcher and checkpointed pipeline.

Run tests:

```powershell
python .\tests\test_reconciliation.py
python .\tests\test_pipeline.py
```

Run stage:

```powershell
.\run-stage.ps1 -Inventory .\inventory.json -Cases .\cases.json
```

Optional people filter uses configuration values such as:

```powershell
-People "Engineer-A,Engineer-B"
```

No production names or case exports belong in this repository.

## Scoped read-only observations

From the reconciliation directory, run the following against a saved Browser Bridge inventory with its native query mode, complete page receipts and successful HTTP evidence. The command filters by exact assignee UUID and prints JSON locally.

```powershell
python observe_inventory.py --inventory first.json --assignee user-a
python observe_inventory.py --inventory next.json --assignee user-a --previous first-observation.json
```

Save a successful observation to its own file to use as the next `--previous` input. Keep one chronological history per ONES installation. The first observation establishes a baseline. A change of team, project, issue type, department or assignee establishes another baseline with zero new items. Within the same scope each task UUID appears in `newTaskUuids` once. Failed reads emit no observation. The output contains local UUID history and is ineligible for full reconciliation.

For full reconciliation, older verified snapshots without pagination metadata retain the count-based contract. A snapshot declaring pagination must provide contiguous page receipts and unique task UUIDs. A native cursor capture also needs successful HTTP evidence for each page. Periodic runner and write-resume changes are outside this candidate.

## Read-only Relay receipt projection (local review candidate)

Run `python -I -S -B reconciliation/tests/receipt_flow.py` from the repository root
with Node available. This creates a temporary loopback Relay on a dynamic port.
Only the synthetic Chrome and ONES interfaces are supplied by the test. The worker
uses the repository inventory and field readers. No write capability is advertised.
The synthetic server state and intermediate reports are discarded at exit.

The in-process `receipt_preview.review(get_job, expected, feed_bytes)` accepts a
trusted local Relay readback and independent pins for the executor, job IDs,
idempotency keys, scope, assignee, ordered task list, field and feed SHA-256.
Do not populate expectations from untrusted inputs. Use only private local scratch
space for the temporary pipeline files. The inventory must have native cursor
receipts. Observation history is never passed to reconciliation. The second job
must be created after the inventory finishes. Invalid input raises and yields
no usable report. The output contains aggregate decisions and digests only.

This does not authenticate a live account or prove the identity of a browser
session. It neither enrolls identities nor produces a write plan for execution.
The projection does not start a desktop process, a periodic runner or a native editor.

## Anonymous desktop receipt integration

This optional test requires Node, Python 3.14 and a separately authorized desktop
source checkout. From the automation repository root, pass the absolute path to
its pinned `offline-review/review.py` and a new private output directory.

    python -I -S -B reconciliation/tests/desktop_link.py DESKTOP_SOURCE_REVIEW_PY NEW_PRIVATE_OUTPUT

The test checks the script digest before starting the local Relay. Use synthetic
data only. Keep the generated JSON outside both repositories for independent
readback. No desktop installation or live ONES session is required.

`desktop_handoff.prepare` uses trusted local job lookup and independent caller pins for
two completed inventory scans followed by one field read. It produces a Workbench
input and the Planner summary. Only hand off while the caller's window is current.
Retain originals independently for `desktop_handoff.verify`. The adapter verifies
expiry, job binding, planner evidence and input hashes. The desktop core checks
source pages, inventory pairs and prior report equality. It does not enforce
adapter expiry or authenticate supplied metadata on its own. A field read cannot
supply a missing desktop image proof. No ticket or source authority is granted.
