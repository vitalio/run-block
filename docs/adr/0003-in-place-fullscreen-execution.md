# 0003: In-place fullscreen step execution

**Status:** Superseded by `docs/adr/0004-two-card-tui-layout.md` (revised by D13): the fullscreen view no longer executes steps, so the in-place executor, the live `END STEP` transition, and the `Execute script` / `Stop execution (SIGINT)` dialogue choices are removed. The shared `_StepExecution` spawn/persist path stays for inline runs.

## Context

Approving a step from the fullscreen `START STEP` dialogue left the alternate
screen, streamed the child output into the normal terminal, and reopened a new
fullscreen `END STEP` view only on request. The review -> execute -> overview
cycle lost the panel layout twice per step and showed no live progress inside
the step view.

## Decision

- `run_script()` owns one `_StepExecution` class for both modes: it spawns the
  child on one merged PTY/pipe descriptor, feeds `_ProgressLineFilter`, and
  persists `<step>/out` and `meta.json` in `finish()`.
- `confirm_execution()` passes an executor callback (`_execute_in_place()`) to
  the fullscreen view. `Execute script` re-validates scripts edited inside the
  view with `bash -n` (refreshing the action summary and deferring to
  `run_script()`'s `SYNTAX ERROR` handling only when validation fails), starts
  `_StepExecution(live=True)`, and keeps the alternate screen in the
  `_run_sections()` loop: it waits on keys, `SIGWINCH`, and the child
  descriptor in one `select` (`_read_pager_key(wake_fd=..., timeout=...)`),
  pumps output in a time-boxed `_pump_live()`, and redraws `Actions` status,
  live `Output` operations, and the `Output Log` tail.
- On EOF `_finish_live()` persists the step and switches the same view to
  `END STEP` with the dialogue on `Copy to clipboard`; the view returns
  `reopen` kwargs so `_show_info_fullscreen()` history navigation reopens
  `END STEP` and `confirm_execution()` prints an inline status instead of
  re-prompting.
- The live child runs in a new session with `stdin` from `/dev/null`, so it
  cannot read keys from or draw on the terminal the TUI owns; `Stop execution
  (SIGINT)` signals its process group after an in-place modal confirmation,
  and leaving the view is blocked while it runs.

## Rejected alternatives

- A background reader thread feeding a queue: adds locking around the progress
  filter and step artifacts for no gain over a single `select` loop.
- Writing a partial `<step>/out` during the run: a crash would leave a step
  that looks finished to conflict detection and history views.
- Deferring all scripts edited inside the view to the inline run: valid edits
  pass `bash -n` in `_execute_in_place()` and run in place, returning `None` to
  `run_script()` only when syntax validation fails.

## Consequences

- Interactive scripts that read the terminal must run inline (approve on the
  card, not in the fullscreen view).
- Inline output, progress lines, and persisted artifacts are unchanged because
  both modes share `_StepExecution`.
