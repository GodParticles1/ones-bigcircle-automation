# ONES runtime source and recovery inventory

Build the published desktop Workbench and Windows runtime from a clean review
checkout with `scripts/build-ones-review-source.ps1 -OutputDir <new-directory>`.
The command assembles the existing first-party packages and records the source
revision. It does not install or start the runtime. The package retains the
`HOLD_WRITER_FIX` release gate.

| Runtime entry or source group | Online source status |
| --- | --- |
| Public Windows installer and read-only preflight | This directory contains Install.ps1, Preflight.ps1, Start.ps1, Stop.ps1, Verify-ReadOnly.ps1, and their source builder. |
| Public Browser Bridge and loopback Relay | browser-bridge/service-worker.js, browser-bridge/root-cause-writer.js, and local-relay/relay.py are present. These are the public 0.5.17 and 0.3.8 baseline sources. |
| Desktop Workbench and planner | The History Workbench launcher, workbook import, reconciliation, manual queue, and planner source are present. |
| rc9.3 installed Workbench launcher | The historical attended_launcher.py, attended_relay_start.py, stage_attended_submit.py, and attended_pair_dialog.py were in the private source worktree or sealed attended slot. The online tree has the public installer, but no recovered rc9.3 installed launcher. |
| rc9.3 Relay HTTP integration | The private attended-pair listener used attended_pair.py and an installed registration path. The online tree has the read-intent state machine. Mounting it requires independent Workbench authentication and a trusted registered Bridge instance. |
| rc9.3 live browser wiring | The private installed worker used the original trial-seat configuration. The public final-read receiver requires an authenticated account, current exact document binding, and a supported revocation signal. The authorized records identify the current account, but supply no reliable non-secret signal for logout and re-login to that same account. |
| Real desktop batch save | The historical foreground entry points included attended_ticket.cjs, foreground_execute.cjs, installed_attended_seat.cjs, and installed_attended_browser.cjs. The exact normal production integration has not been recovered. It requires authorized operator confirmation, a live ownership and field guard, one native save, and an independent post-refresh receipt. |

The synthetic regression remains under root-cause-sync/synthetic. It exercises
fixture saves only. Source packaging is separate from actual Windows install,
browser session acceptance, and real ONES permissions.
