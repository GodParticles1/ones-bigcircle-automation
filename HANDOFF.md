# Handoff

## Desktop and Bridge continuation (2026-12-05)

1. Read the [current checkpoint](docs/context/CURRENT.md#development-checkpoint-desktop-and-bridge-2026-12-05). Inherit the already verified desktop candidate `a7b40e6`: the two synthetic roles retained settings after restart and did not share stale diagnostics. The desktop only guides browser steps; it does not authorize or pair extensions. Do not rerun the acceptance unless the candidate or supported environment changes. No live tickets or new Writer.
2. For the next Bridge release candidate, build both profiles from one reviewed source revision with a shared release number. Record each actual Chrome, Bridge and Relay version, source commit, artifact SHA-256, permission differences, and rollback artifact. Equal display versions do not prove identical artifacts. Preserve the regular and test browsers' profiles, pairing state and Relay endpoints independently; never copy credentials or a profile between roles. Validate the isolated test profile before proposing any move of the regular one.
3. Prefer the exact same official Chrome build for comparative tests. If the exact dedicated binary is unavailable, record each observed version, use the existing supported test browser for bounded tests, and do not count them as same-build acceptance. An optional, separately approved synthetic comparison can use the stock executable with a fresh isolated profile, without opening production data or altering regular Chrome.
4. Restore dedicated live pairing only through its trusted local issuer and current-instance grant. Check a fresh scoped read-only receipt; keep scheduled delivery and formal plugin batch writing as separate gates. Do not treat a native-page read/write, a heartbeat, or isolated fixture results as production acceptance.

### Read-only desktop completion preview

- `34e068123655d14710c539f4a4fc6ec448630184` adds the offline comparison and dry-run recheck. `2cb9522805caacbdd8a949f117bf9330de8b261f` adds the ordinary Relay field reader. These are local review source commits. The frozen 28-file desktop folder for `2cb9522` has manifest SHA-256 `086e0c27ddc36c6b5755776931ec3c03ef2328bb127277ff5efb3b350e0bfe33`.
- From that folder, `python -B run_history.py --test-completion-plan` runs the packaged synthetic check. Open the ordinary workbench with `Open-ONES-History.cmd` for local drafts. To enable a scoped read-only comparison, launch `python -B run_history.py --read-install-root <install> --cases <feed> --reconciliation <matches> --cases-sha256 <feed-sha256> --reconciliation-sha256 <matches-sha256> --field-id <field-id>` using the matching Relay role and verified inputs. In **待补齐**, save the local draft and select **重新对账预览草稿**.
- **Verified preview:** the comparison shows the verified original and candidate values. **Missing site permission:** the desktop retains a draft-only preview and reports that it has no verified original. Check the isolated extension for `CONFIG_REQUIRED` and its explicit site-permission reason. The desktop also uses its generic message for other unverified reads. **Value changed:** the dry run invalidates the old plan and clears the overwrite choice. **Save status:** the dry run reports writes off and no submission, or no pending change for an identical value.
- The sealed package passed the offline scenario. An isolated Relay verified the reader with a synthetic executor. The headed Chromium trial ended before site authorization with zero jobs, field reads, previews or saves. At the next attended trial, the only user action is **Allow** in the native prompt for the exact displayed synthetic site in the disposable profile. Start the single read-only job only after confirming the grant. Keep the formal Writer on hold.

- **Site-permission diagnosis candidate `0b54ef8c02a3186923e58720591330151108fff1`:** the ordinary Bridge reports a known missing grant through the authenticated Relay heartbeat. The field verifier requires one fresh read-only executor and emits the dedicated reason before enqueue. The desktop keeps the local draft and directs the operator to the native prompt for the configured site. Missing or older diagnostics continue to show an unverified original. The Bridge 0.5.17 / Relay 0.3.8 review builds retain the existing release hold. Desktop manifest SHA-256 `cf52d5f019710793f926aefb1f9033130353967849f401dcd2b722b05e7f181e`; isolated installer SHA-256 `899a2e839f694608764b169903cf649d8d16af08b2a48bea8d1e08978d01c520`. The packaged `run_verified_completion_read.py --site-permission-receipt` check used the known offline `CONFIG_REQUIRED` observation and a fixture executor over an actual isolated Relay. It produced one authorized comparison, zero denied plans or additional jobs, and zero writes. No permission prompt or browser was opened during this check.

**Attended QT rehearsal QA-307.** Open the locally prepared `Open-ONES-QA307.cmd`. When the separate **ONES isolated QA-307 - Google Chrome for Testing** window shows Chrome's native prompt, select **Allow** only if it lists `ones-preview-qa307.localhost` alone. If the prompt is absent or lists a different site, leave it unchanged. The launcher checks the exact grant before creating one synthetic read-only job in a new empty Relay and retains the executor, job ID and ledger. A pass requires `FIELD_READ_VERIFIED` for that job, `KEEP` in the desktop preview and zero writes. A second open points to the retained evidence. The local package and entry passed static preflight, with no browser, prompt or job launched.

### Proposed attended attachment intake

- Reuse the history workbench's existing Excel/JSON import. Add an explicit **Fetch this batch** action, not a timer. Use only the user's current, unlocked desktop session and the intended conversation. If the exact expected attachment can be uniquely identified through supported UI controls, show the filename and click its download action once. Never use fixed screen coordinates, choose the newest file by guess, or use this path to circumvent a site policy.
- If the window is locked, the target is missing or ambiguous, or the UI has no reliable target control, stop UI automation and hand off the single click to the user. The local tool waits only for the explicitly chosen file or complete known bundle. Check that writes have completed, validate the format and source metadata, and deduplicate by batch identity and content hash. For the raw JSON format, require the complete four-file bundle, not a marker or a partially downloaded file.
- Preview locally, explain missing or conflicting fields, and never queue a production write from the fetch step. A resolved duplicate is reported as already imported; an unknown click or download result is read back before any further action. Keep the known manual import available.
- Acceptance for a future implementation: use a synthetic correct card plus a similarly named distractor; require no click if the card is absent, ambiguous or the desktop is locked; verify a real local file and exact bytes after the single click; verify duplicate and interrupted downloads do not create new previews. This is a design, not scheduled delivery or runtime acceptance.


## Immediate continuation — 2026-10-25

Start from `docs/context/CURRENT.md`, the [current Leader decision](https://github.com/GodParticles1/ones-bigcircle-automation/issues/1#issuecomment-6393734524), PR #111 and dependent PR #113. PR #109 is already merged; no installer rewrite or repeated old review is needed.

Use [TEST_MATRIX.md](TEST_MATRIX.md#current-0518-test-plan--2026-10-25) for the exact package/download, Stage-0 operator checks, Stage-1 HOLD, result branches and later RC criteria. [TASKS.md](TASKS.md#near-term-sequence-and-useful-parallel-work) owns the operating windows and parallel opportunities.

1. **Candidate delivery:** use the already synchronized candidate from the existing [#112 continuation](https://github.com/GodParticles1/ones-bigcircle-automation/issues/112#issuecomment-6393740040) from reviewed #111 source `511e880e68fac1e479de1ac63bb5d23fdde627c7`. Require its exact #113 release-head CI and actual-archive acceptance receipt, inheriting still-valid proof rather than repeating synchronization or builds. Use that receipt's release SHA/artifact, not #111's legacy-labelled full-install artifact. Preserve previous candidate and accepted installation bytes.
2. **Local read-only acceptance:** the original local Pro Codex execution owner uses its supported local capability and existing task. After exact candidate approval, retain the old extension/Relay/database/token and follow the existing diagnostic runbook's new-directory/one-active-Bridge procedure. No new cloud task, guessed owner locator, permission bypass or ONES mutation is authorized here.
3. **Identity and baseline:** run the candidate's fresh read-only identity/binding action. Require canonical signed-in account = task assignee, exact task/project/type/field binding and stable configured tab. A historical LAST receipt is not a fresh binding. On HTTP/auth/schema/identity failure, report the exact supported stage/code and stop; do not probe alternate endpoints or credentials.
4. **Two independent server reads:** only a definite successful first authoritative BLANK read starts the at-least-750-ms interval before the second independent read. Preserve uncertain jobs and inspect only the original job; do not enqueue replacements. Nonempty or unknown content blocks input.
5. **Stage-1 currently HOLD:** first complete the original #110 [bounded source correction](https://github.com/GodParticles1/ones-bigcircle-automation/pull/111#issuecomment-6394226007) for execution-bound fresh identity, concrete marker/recovery confirmation and definite-BLANK timing; obtain independent review, exact CI and the next #112 candidate. This does not delay already-approved Stage-0 on the existing package. **Only then, one diagnostic after concrete per-run confirmation:** retain the chosen synthetic marker and recovery plan under the existing one-ticket/one-field experimental authority. Capture phase/focus/selection/trusted-event and length/hash transitions from the same editor build, including asynchronous mutations. At most one native insertion; Save=0. Draft input can autosync; Cancel or extension rollback cannot prove server rollback. Independent authoritative readback must close the attempt, with uncertainty stopping further input.
6. **Source correction and release:** once the trace supports a mechanism, refresh the original #103 Writer base and bounded ownership; implement faithful RED -> GREEN and preserve exact identity, one-input/one-Save and non-retry semantics. Independent review, exact-head CI, final package and separately authorized real acceptance precede 0.5.18 release. Decide #85/#86 separately before #97.

Local-runtime delivery is an assignment until a lane-attributable execution receipt is observed. The current remote Leader session does not by itself prove Windows task start, Chrome control, installation or runtime acceptance. Do not make the user relay routine GitHub state between agents.

The owner contract/ACK follow-up in #111 comment `6339801388` is already closed within its visible scope. Its platform-repair goal is still NOT_REPAIRED, but repeating those requests does not advance the current product gate.

PR #114 source is integrated at `f20320d15e4eee8797d8b7afcca234684fbb98f6`; its existing native task still needs bounded runtime evidence. P7/#115 remains queued and does not occupy the F2 critical path.

Earlier handoffs below are historical. Preserve valid accepted evidence and supersede only the facts explicitly changed above.

## Integrated bases

- Browser Bridge v0.4.1: integrated on main by merge `89c131d56e156c2977889670ee844392d7eef3f4`; Issue #12 setup-draft persistence correction is closed.
- Local Relay v0.2.1: current loopback runtime base.
- Reconciliation pipeline v0.2.1: handler-first, assignee-aware, checkpointed/idempotent reconciliation integrated at `25c8e913a658298954e2c447c84be675e4639d99`.

## CASE_FEED accepted runtime input

Contract: `docs/contracts/CASE_FEED_V1.md`.

Accepted exact artifact:

```text
SHA256=41dffdcbd731ab55307a9764f35fca6715938d1d096b21beef25156116909fb8
EXPORTED_CONFIRMED_CASE_COUNT=252
SOURCE_TABLE_COUNT=39
EXTERNAL_SOURCE_TICKET_KEY_COUNT=86
SOURCE_TICKET_KEY_NULL_COUNT=166
AMBIGUOUS_KEY_COUNT=0
PEOPLE_COMPAT=PASS
METADATA_COMPAT=PASS
CANONICAL_SEMANTIC_FIDELITY=PASS
```

The exact-artifact audit found no control/incomplete rows in `cases[]`, no YF display-ID leakage, and no deterministic extractor mismatch under the frozen ASCII-boundary rule. Case-feed schema/extractor work is closed unless contradictory exact evidence appears.

Historical ONES inventory snapshots remain regression evidence only. Missing-ticket decisions require a fresh completeness-verified inventory.

## Transport clarification

The manually exported case-feed JSON used during acceptance is not the final transport architecture.

It is retained as:
- canonical snapshot contract;
- exact input/hash boundary;
- audit/replay artifact.

The production interaction target is:
`Big-circle -> transport adapter -> Windows Agent -> Local Relay/Browser Bridge/reconciliation`

The Windows Agent receives/persists the snapshot automatically and returns bounded results/checkpoints automatically. Manual file movement is temporary test scaffolding only. Local Relay remains loopback-only, and no Remote Queue provider is selected yet.

## Scheduled-task delta

Do not change the existing workday scan cadence or stages.

Only align the post-SCAN_COMPLETE lane to the integrated state:
- accepted CASE_FEED_V1;
- fresh verified inventory gate;
- reconciliation v0.2.1;
- MATCHED / ONES_MISSING_CASE / PERSON_SCOPE_MISMATCH / AMBIGUOUS;
- exact-input idempotency;
- WAIT/BLOCK does not affect the scan checkpoint.

Until automatic transport is accepted, a scheduled run with no fresh Windows inventory must stop at RECONCILE_WAIT_LOCAL_INVENTORY. Manual file movement is acceptance scaffolding, not the production transport.

## Open work DAG — exact continuation order

Current unfinished work is intentionally split so a new Lead does not mix runtime acceptance, transport, and write enablement.

### Gate A — Windows read-only runtime acceptance

Status: `PASS`

Use:
- Browser Bridge v0.4.1
- Local Relay v0.2.1
- current logged-in Windows Chrome

Required:
- runtime config succeeds;
- loopback Relay heartbeat / `RELAY_PING` succeeds;
- fresh `ONES_INVENTORY_READ` returns `INVENTORY_VERIFIED`;
- `ticketCount == serverTotalCount == visiblePageTotal == len(tickets)`;
- no ONES mutation path executes.

Accepted evidence:
- Browser Bridge v0.4.1 + Local Relay v0.2.1;
- heartbeat / RELAY_PING PASS;
- fresh inventory `INVENTORY_VERIFIED`;
- readOnly=true, inventoryComplete=true, reconciliationAllowed=true;
- ticketCount=serverTotalCount=visiblePageTotal=len(tickets)=131 for this snapshot only;
- pageCount=3;
- capturedAt=2026-09-21T08:01:43.336Z;
- saved snapshot SHA256=`b78bfbd108c3a967d5d28b7a2850a9277c3b64581bbde6fac29d37c6cc131e30`.

131 is not a fixed expected total. Future inventory and case-feed cardinalities may increase; every run is judged by its own completeness/equality and exact input hashes.

### Gate B — person-aware reconciliation runtime acceptance

Status: `PASS`

Use the accepted case-feed exact input:

```text
SHA256=41dffdcbd731ab55307a9764f35fca6715938d1d096b21beef25156116909fb8
```

Pair it only with the fresh Gate-A inventory and run integrated reconciliation v0.2.1.

Required:
- first exact pair -> `RECONCILIATION_VERIFIED`;
- immediate exact rerun -> `RECONCILIATION_NOOP_VERIFIED`;
- inspect `MATCHED / ONES_MISSING_CASE / PERSON_SCOPE_MISMATCH / AMBIGUOUS`;
- verify handler-primary / duty-fallback / ONES-assignee behavior on real data.

Accepted Gate-B evidence:
- runKey `8e5f22b987ec9cdeaa0bd2781f7c8486d7b3a5d3b6f042a1aa72be5eeb01520b`;
- report SHA256 `79ebd440b411b6d5c0c91b22d005873f8d2ccfbae3b7318c0b9bd67a8649789a`;
- RECONCILIATION_VERIFIED then exact-input RECONCILIATION_NOOP_VERIFIED;
- input 252 / included 112 / pre-baseline-or-invalid 130 / outside-configured-people 10;
- MATCHED 43 / ONES_MISSING_CASE 28 / PERSON_SCOPE_MISMATCH 3 / AMBIGUOUS 38;
- all 3 mismatch rows had an exact key and a different ONES assignee, so they were not misclassified as missing;
- sampled matches aligned effective local handler with ONES assignee;
- all included real rows in this snapshot were HANDLER_PRIMARY. No DUTY_FALLBACK production row existed to exercise; targeted v0.2.1 CI covers that branch and runtime evidence is non-contradictory.

### Gate C — scheduled-task alignment

Status: `PASS`
Control: Issue #11

The existing workday 19:30 scan remains unchanged.

Only align the post-`SCAN_COMPLETE` lane to:
- accepted CASE_FEED_V1;
- fresh verified inventory gate;
- reconciliation v0.2.1;
- `PERSON_SCOPE_MISMATCH`;
- independent reconciliation checkpoint.

Canonical per-person template:
`docs/templates/BIGCIRCLE_PERSON_SCHEDULED_TASK_TEMPLATE_V1.md`

Issue #11 closes only after task-definition readback confirms this alignment. Do not close it merely because the template exists.

Accepted Gate-C readback:
- TASK_DEFINITION_UPDATED=true;
- EXISTING_SCAN_SEMANTICS_UNCHANGED=true;
- RECONCILIATION_STAGE_DOWNSTREAM_OF_SCAN_COMPLETE=true;
- SCAN_CHECKPOINT_INDEPENDENT=true;
- WAITING_FOR_ONES_DOES_NOT_ROLLBACK_SCAN=true;
- REMOTE_QUEUE_ENABLED=false;
- ONES_WRITE_ENABLED=false;
- existing workday 19:30 cadence and scan stages preserved.


### Gate D1 — small periodic read-only alignment

Status: `PASS`
Control: Issue #14

Keep this deliberately small.

Approximately every 2 hours:
- rebuild/read latest valid CASE_FEED_V1 from maintained weekly tables;
- obtain a fresh completeness-verified ONES inventory;
- run the existing reconciliation v0.2.1;
- rely on the existing exact hash/runKey/checkpoint idempotency;
- WAIT/BLOCK preserves prior scan and reconciliation checkpoints.

Do not add a generic dynamic-resource API, resourceVersion/generation, LIST/WATCH event protocol, controller subsystem, Remote Queue or ONES mutation.

The existing workday 19:30 Big-circle scan remains unchanged.

Integrated source: PR #15 / merge `2eb36fd44ee24971eca8f85562e7828637e45514`.

Windows run-once acceptance PASS. Windows Task Scheduler acceptance PASS: `ONES-BigCircle-Periodic-Alignment`, every 2 hours, interactive-only, manual trigger `Last Result=0`, scheduled wrapper result `RECONCILIATION_VERIFIED`. The wrapper only refreshes ONES automatically; Big-circle freshness still depends on the newest CASE_FEED already present locally until Gate D2 transport exists.

### Gate D2 — Big-circle <-> Windows Agent automatic transport

Status: `PROVIDER_CODE_PASS / LIVE_STAGING_ENVIRONMENT_BLOCKED`

Provider-neutral P4a-P4f local transport/runtime acceptance is PASS on Windows using synthetic/non-production artifacts. Accepted by Issue #34 / PR #35, exact candidate `dcc8c8ee301adf785911b8607b45a3bde224b6bb`, CI run `35696120564`, merge `bd62db2bcf6dedc58e9e0cb3f02b693238895fcf`.

The acceptance proved exact CASE_FEED byte/hash preservation, duplicate NOOP, processed/rejected lifecycle, materialization, Windows Agent run-once, VERIFIED + exact-input NOOP reconciliation, RESULT/CHECKPOINT reverse receipts, and fail-closed rejection.

User authorization for the provider/security/trust boundary has been received. The frozen provider is `CLOUDFLARE_WORKER_DO_R2_V1`. P4g signed client/contract, P4h Worker+Durable Object+R2 gateway, and P4i staging deployment bundle are integrated. This still does not prove live production cross-environment transport because no authenticated Cloudflare staging deployment/readback/synthetic HTTPS smoke has run.

Target:
`Big-circle -> transport adapter -> Windows Agent -> Local Relay/Browser Bridge/reconciliation -> result/checkpoint -> Big-circle`

Manual JSON transfer is acceptance scaffolding only.

### Gate E — root-cause evidence extraction

Status: `PASS`
Control: Issue #9

Use existing Big-circle `remarks` as the source. Derive:
- `rootCauseText`;
- `rootCauseState = CONFIRMED | PROVISIONAL | ABSENT | CONFLICT`;
- `rootCauseEvidenceSummary`.

No new manual root-cause field and no ONES mutation.

Integrated source: PR #16 / merge `ae4becddc8c11d265b331ca62db1e573dc04ee6a`.

Accepted exact-feed runtime audit: 252 rows -> CONFIRMED 70 / PROVISIONAL 17 / ABSENT 165 / CONFLICT 0; remarks preservation mismatches 0; report SHA256 `602eddfe58805d1cc524b5c973db12ec32cc8a46664b09c91c2edd833889a594`. The zero CONFLICT count is snapshot-specific; synthetic tests cover that branch.

### Gate F — bounded root-cause synchronization

Status: `PLANNER_INTEGRATED / CURRENT_FIELD_READ_CANDIDATE`
Control: Issue #6 (planner, closed) + Issue #18 (read-only current-field reader)

Execution-free planner is integrated by PR #17 / merge `baabd600ea65e3bffbb3f7b60931acf0a78e8094` after exact-head CI `35682582985` PASS.

Only exact `MATCHED` + compatible person scope + confirmed local root cause may enter the write-plan lane.

`ONES_FIELD_READ` is integrated by PR #19 / merge `c5f6c0f01336b2d9179fb34b0ef3306189fa9368`. Exact next lane is Issue #20 Windows/Chrome runtime acceptance. Before runtime acceptance, rotate the exposed Local Relay token while preserving `relay.db`, update Browser Bridge config, and re-verify `RELAY_PING`. CI/executor-state cleanup is separately queued in non-blocking Issue #21.

Still frozen:
- production ONES root-cause write;
- automatic ONES create/import;
- owner/status/project/priority/delete mutation.

### Productization tail

Queued after the control/runtime lanes above:
- Windows Agent consolidation;
- Browser UI productization using compact product-card hierarchy;
- Chrome extension remains the logged-in same-origin browser executor.

## New-conversation takeover instructions

A new conversation taking Lead / Integration responsibility must:

1. bootstrap live `GodParticles1/chat-memory` and `GodParticles1/xrocket-product-knowledge` per project rules;
2. refresh live main of this repository;
3. read:
   - `AGENTS.md`
   - `docs/context/CURRENT.md`
   - `TASKS.md`
   - `HANDOFF.md`
   - `docs/governance/LEAD_RESPONSIBILITY.md`
   - `docs/governance/MULTI_AGENT.md`
   - `docs/governance/DELIVERY_GATES.md`
   - `docs/contracts/CASE_FEED_V1.md`
   - `docs/contracts/RECONCILIATION_V1.md`
   - `docs/contracts/ROOT_CAUSE_SYNC_V1.md`
   - `docs/templates/BIGCIRCLE_PERSON_SCHEDULED_TASK_TEMPLATE_V1.md`
4. read current Issue #1, Issue #11, Issue #9 and Issue #6;
5. do not reopen retired CASE_FEED/schema work without contradictory exact evidence;
6. continue from Gate A above rather than redesigning architecture.

Frozen support boundary remains read-only until a later explicit write gate.

## Immediate continuation

Do not wait for the scheduled 19:30 Big-circle run.

1. Gates A, B and C are PASS; do not rerun frozen acceptance evidence without decision-changing evidence.
2. Gate D1 periodic alignment is PASS and retired; do not reopen without contradictory runtime evidence.
3. Gate E root-cause extraction is PASS and retired.
4. Gate D2 local runtime plus P4g-P4i provider source/client/deployment bundle are PASS. Exact next transport action is live Cloudflare staging only: private staging R2 + Worker/DO deploy + two role secrets + deployment identity readback + synthetic smoke from `cloudflare-remote-gateway/deploy/RUNBOOK.md`. Current Lead environment has no authenticated Cloudflare execution channel, so this is `ENVIRONMENT_BLOCKED`, not runtime PASS.
5. Production CASE_FEED remote enablement remains closed until staging runtime PASS. Issue #20 remains an independent lane and must rotate the Relay token first while preserving `relay.db`. Production ONES mutation stays closed.

## Product outcome model

`confirmed local cases -> exact shared inventory reconciliation`

Branches:

- exact key absent from complete inventory -> `ONES_MISSING_CASE` -> human supplementation;
- exact key exists + ONES assignee matches effective local person (handler primary; duty fallback only if needed) -> `MATCHED` -> candidate for confirmed-field synchronization;
- exact key exists under a different person scope -> `PERSON_SCOPE_MISMATCH` -> review/block;
- ambiguous/non-unique identity or person evidence -> review/block.

Root cause is the primary future synchronization field. No blind overwrite: blank may be filled from confirmed local evidence; equal is NOOP; differing non-empty content is CONFLICT_REVIEW.

## Dynamic-data boundary

Historical counts are regression references only. ONES tickets and Big-circle cases are expected to grow/change, and their populations may differ. Reconciliation binds to exact input snapshots and hashes, never to a fixed expected total.

## Frozen boundaries

- no Remote Queue implementation yet;
- no automatic ONES create/import;
- no production root-cause write until the separate bounded contract/runtime gate is accepted;
- no owner/status/project/priority/delete automation;
- no browser credential export;
- no fuzzy title matching.


## 2026-09-22 Gate D2 P4a-P4f integration handoff

Current main:
`d1b07b12bfdaf0fd2a684774afc96b09bf6d7c9a`

Integrated:
- P4a transport-envelope v1;
- P4b durable transport spool v1;
- P4c Windows CASE_FEED materializer v1;
- P4d Windows Agent run-once pipeline v1;
- P4e Big-circle RESULT/CHECKPOINT consumer v1;
- P4f provider-neutral filesystem exchange v1.

Open PRs at handoff: none.

Exact next bounded lane:
1. runtime-accept the local provider-neutral loop on Windows using synthetic/non-production artifacts;
2. prove exact bytes/hash, duplicate NOOP, claim/processed/rejected lifecycle, RESULT/CHECKPOINT return path;
3. separately decide/freeze the real cross-environment provider boundary only after local runtime proof;
4. do not reopen Remote Queue/provider or production ONES mutation implicitly;
5. keep Issue #20 runtime field-read acceptance separate and keep production ONES write disabled.

Lead execution rule:
do not stop at dispatch/status narration. Same-turn behavior is verify live state -> review -> merge when gates pass -> post-merge fan-out -> continue next bounded slice. Routine exact-head PASS + semantic ACCEPT merges are standing-authorized; fresh human confirmation is reserved for production-write, provider/security/trust-boundary expansion, destructive mutation, repository-admin or roadmap changes.


## 2026-09-22 Gate D2 Windows local runtime acceptance closure

Accepted:
- Issue #34 closed by PR #35;
- exact candidate: `dcc8c8ee301adf785911b8607b45a3bde224b6bb`;
- CI run: `35696120564` PASS on Linux + Windows;
- merge: `bd62db2bcf6dedc58e9e0cb3f02b693238895fcf`;
- runtime marker: `GATE_D2_WINDOWS_LOCAL_RUNTIME_ACCEPTANCE_PASS`.

This is local provider-neutral runtime acceptance only. Production cross-environment transport remains unselected/unimplemented. Remote Queue/provider stays CLOSED. Issue #20 remains separate.

## 2026-09-22 P4g-P4i provider handoff

Provider decision:
`CLOUDFLARE_WORKER_DO_R2_V1`

Integrated:
- P4g Issue #37 / PR #38, exact CI `35697408554`, merge `c24f46c87dcd6cd9636c8cb4a225be54a455d84c`;
- P4h Issue #39 / PR #40, exact CI `35697832605`, merge `a69b9ee1492422daddb03e72d234cc3530a89929`;
- P4i Issue #41 / PR #42, exact accepted head `49ef3c8591a9bc01ea5d0d0817113a7bc40b7d54`, CI `35698375032`, merge `33d1d5679ad975f8c3bd201932d5dd14a3c9056f`.

P4i first CI run `35698222869` failed only because the bundle test computed the repository root incorrectly. The correction changed only the test path; provider/client/deploy semantics were unchanged.

Exact next gate:
1. use an authenticated Cloudflare operator environment;
2. create the private staging R2 bucket;
3. inject independent Big-circle and Windows HMAC secrets without recording their values;
4. deploy the exact integrated Worker/DO/R2 source;
5. capture deployment/version identity mapped to exact repo SHA;
6. run only `cloudflare-remote-gateway/deploy/smoke.py` synthetic traffic;
7. accept only if exact forward bytes + RESULT/CHECKPOINT reverse path pass with `productionDataUsed=false`, `browserRelayUsed=false`, `onesMutationUsed=false`.

No Cloudflare plugin/authenticated execution channel is available to this Lead environment. Do not claim staging deployed until external runtime evidence exists.


## 2026-09-29 Gate F2 self-open closure / next-Leader handoff

Current live main:
`18c64c6cfc2117656ba4917ee53183ff0e38f0d8`

Current runtime pair:
- Browser Bridge `0.5.15`;
- Local Relay `0.3.4`;
- open PRs: none.

Accepted and closed:
- Issue #84 self-open root-cause editor primitive is CLOSED / runtime PASS.
- Final runtime evidence: preflight `EDITOR_HOVER_REQUIRED` -> action `EDITOR_OPEN_REQUIRED` -> exactly one native open click -> exact field bind `PREWRITE_READY`; editor opened automatically; textInput=0; Save=0.
- Do not reopen #84, viewport/focus/trusted-event/center-click/selector-expansion branches without contradictory exact evidence.

Important integrated-but-not-runtime-closed lanes:
- Issue #86 post-save convergence is already implemented on main via PR #88 / merge `b711a198fc1f7d6c69b6977cf41e51d2242387e9`; exact-head CI `36387512775` PASS. Runtime acceptance remains pending. Old v0.5.7 Writer Dispatch is consumed.
- Issue #85 rendered presentation verification is already implemented on main via PR #89 / merge `c75c5f3cc1ff931dffccae9472efe0b4b5809bc8`; exact-head CI `36389593929` PASS. Runtime acceptance remains pending. Old v0.5.8 Writer Dispatch is consumed.
- Current v0.5.15 preserves both #85 and #86 code.

Next execution order:
1. Obtain one **fresh eligible unique task-level SET_CANDIDATE** from current accepted planner/reconciliation inputs. Do not rewrite YF-12439 merely for acceptance.
2. Use that one fresh target for one bounded real write acceptance that can collect evidence for #85 and #86 together:
   - exact semantic persistence;
   - one Save only;
   - convergence metadata;
   - final normal rendered root-cause view left/start.
3. Close #85 and/or #86 only if each issue's own runtime acceptance contract is satisfied. No automatic retry after uncertain delivery.
4. Only after #85/#86 are runtime-resolved, activate Issue #97.

Issue #97 — Gate F3 task-driven multi-target navigation/orchestration:
- state: QUEUED;
- implementation has not started;
- no Writer lane active;
- base must be refreshed from live main when activated;
- product goal is to remove the human pre-open-ticket dependency;
- consume only unique task-level planner targets (closed Issue #56), never raw case-level SET_CANDIDATE rows;
- initial batch executor is sequential, not concurrent;
- each target gets exact navigation, displayId->taskUuid identity proof, fresh pre-read, bounded writer primitive, durable result/checkpoint;
- NOOP/CONFLICT_REVIEW/pre-write BLOCK may continue;
- navigation drift, uncertain post-Save state, or unknown delivery stops the batch immediately;
- no hidden retry, no second Save, no automatic create/import.

Runtime page-state lesson:
- `?isHideDialog=1` removes the detail-form field from DOM and correctly yields zero canonical root-cause labels; restore normal visible detail before per-target execution.
- Normal visible detail can contain many repeated root-cause strings in activity/history. Canonical detail-form label dedupe yields exactly one accepted label/wrapper/viewer.

New Leader must not start by redesigning architecture or redispatching stale #85/#86 branches. Refresh live state, then continue from the exact order above.

