# ONES source checkpoint

This review branch contains the public desktop Workbench, Excel and JSON history import, loopback Relay, Browser Bridge, and planner. It adds the local batch preview, manual queue, and owner-receipt validator from the Workbench source checkpoint. The rc9.3 read-intent source is included as [three inspectable modules](root-cause-sync/attended-read-review/).

## Start from this checkout

Use Git and Python 3.12 or later with Tk. Install openpyxl for XLSX import. PowerShell 7 is required for Windows packaging and Windows Relay connection diagnostics.

| Component | Build or entry point |
| --- | --- |
| Desktop Workbench | Run `python scripts/build-history-connection-review.py --output history-connection-review`. Launch the result with `python history-connection-review/run_history.py` or the included Windows shortcut. |
| Public Bridge and Relay | Read [Browser Bridge](browser-bridge/README.md) and [Local Relay](local-relay/README.md). The read-side builder is [build-field-read-runtime-packages.ps1](scripts/build-field-read-runtime-packages.ps1). |
| Planner | Use [build-root-cause-planner-runtime-v020.ps1](scripts/build-root-cause-planner-runtime-v020.ps1) and [the v0.2.0 packaged entry](release/root-cause-planner-runtime-v0.2.0/README.md). |
| Batch preview and manual queue | Follow [the queue instructions](root-cause-sync/MANUAL_QUEUE.zh-CN.md). The entry is [manual_queue.py](root-cause-sync/manual_queue.py). Supply a local Excel reconciliation preview, an owner grant, the independently read owner-job receipt, and separately verified field receipts. |
| Case-feed import | [case_import.py](root-cause-sync/case_import.py) supplies the offline import API. It takes a canonical CASE_FEED JSON file or envelope, with the same local receipt interfaces for a verified preview. |

Use synthetic values from the repository examples. A placeholder issue route is `https://ones.example.invalid/project/#/team/TEAM/project/PROJECT/issue/{ticket}`. Local receipt inputs belong outside the checkout. The validator rejects missing or mismatched owner and field evidence.

## rc9.3 scope and missing integration

The included modules are the Relay read-intent state machine, the extension's final-read receiver, and the Workbench client. They expose the integration contracts for review. The installed HTTP adapter, launcher, and live browser worker depend on the installed extension, local host configuration, registration, or unpublished host interfaces. Those components are outside this projection. Operational selections, live configuration, receipts, browser state, credentials, and dependency binaries stay with the local installation.

For a live attended preview, the Relay installer needs to mount the read-intent HTTP actions under the trusted extension registration and independently authenticate the Workbench. The extension needs a supported live session binding and revocation adapter for the approved account and the exact two documents. The Workbench client requires readiness and write-disabled signals from that Relay. A live rc9.3 preview requires these installed adapters.

The public base is a7966af65a7e780398d530d12a45ed78b3a4cd2e. The review commit uses that public base as its sole parent.
