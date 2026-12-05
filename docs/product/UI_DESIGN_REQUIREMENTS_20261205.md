# ONES desktop and browser UI design requirements

Date: 2026-12-05. This records approved design direction, not implementation, runtime acceptance, or a change to write authorization.

## Visual direction

- Reuse the Northstar-style visual language: deep navy, a quiet starfield, restrained edge streams, layered panels and clear interactive feedback. Borrow the patterns and layout hierarchy, not Northstar's old character artwork. Keep tables, status labels, focus and dialogs readable without effects.
- Use the approved **Shared Tiny Crew** designs: Blue Maid, Little Dragon and Amber Companion. Each uses its approved idle and reactive poses. Use the separately approved production assets; don't substitute old mascots, redraw them, or ship the composite reference sheet as a runtime asset. Keep private artwork and source references out of this public repository.
- ONES uses its own blue-to-violet two-node link as the shared mark. The extension toolbar uses static, crisp small-size icons. The desktop window and portable launch shortcut use the same static mark; a subtle in-app gradient motion is optional. This does not change Setpoint's mark.

## Interaction

- A direct character click or a normal UI action may trigger a brief, non-blocking reaction. Visual feedback is driven by the actual UI or reported task state; it must not fire product commands, steal focus, intercept confirmation, cover controls, or imply a save succeeded.
- Keep status readable as text: received, reconciling, awaiting confirmation, saved, failed, or unknown where applicable. A Relay receipt is not a ticket save receipt. If a conflicting arrival invalidates an open confirmation, make that visible and prevent a stale submission.
- Respect reduced motion and an effects-off mode with a static presentation. Preserve keyboard navigation, focus, small-window layouts and confirmation-dialog readability. Use [Google Modern Web Guidance](https://github.com/GoogleChrome/modern-web-guidance/tree/9eb7c2884b645e85d6da1731fcaa96f5146f01a6) as a reference, not a runtime dependency.

## Product boundaries and acceptance

The desktop exposes local Excel import and distinguishes the two asynchronous adapters: scheduled JSON intake and a bot adapter. All three feed the existing Relay reconciliation and explicit confirmation path; design work neither enables a bot nor activates formal automation or production writes. Keep same-batch retry, uncertain results, and version guards unchanged.

Verify the actual desktop entry and extension icon, keyboard/focus and reduced motion, non-interference with approval and debug states, and a stale-confirmation case using synthetic inputs. Verify asset equivalence before marking the approved characters or their motion as delivered. No production or external integration acceptance follows from this document.
