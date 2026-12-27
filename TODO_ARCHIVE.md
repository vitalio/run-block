### ✅ [DONE] F186: Align README prompt tables with the unified prompt line

> - **Note:** 2026-12-28, Review passed: conflict card and README prompt tables follow the unified prompt line; build and 429 tests pass

README.md prompt table (lines around 197-213) still shows [y/N] for SESSION COMPLETED and CLEAN SESSIONS and puts extra actions inside brackets for START SESSION and END STEP, contradicting the AGENTS.md invariant. Impact: docs and card rendering drift from the invariant until the cards and README are aligned.

---

### ✅ [DONE] F187: Remove absolute home-directory paths from tracked files

> - **Note:** 2026-12-28, Review passed: no home paths in tracked files, build check and 429 tests pass

Problem: tracked files, including source and tests, contain absolute home-directory paths of a developer machine. The repository must stay free of machine-specific paths.

Outcome: no tracked file contains an absolute path under a user home directory; tests and code that need such paths build them from a temporary directory or a neutral placeholder, and their meaning is preserved.

Acceptance criteria:
- `git grep -i -E "/home/"` over tracked files prints nothing.
- The full test suite and the repository's documented verification pass.

- Review (8a12138 — changes requested):
  - Delivered & verified: no `/home/` hits in src or tests; `USER_HOME` placeholder in `tests/helpers.py` and the `/(?:home|Users)/` alternation in `src/safety.py` preserve meaning; build check and all 429 tests pass.
  - To fix:
    1. `tests/test_ui.py` lines ~542-545 (kv-wrap test) still use `/Users/me/Projects/...` and `startswith("Workdir:   /Users/")`. Replace with a neutral placeholder path (for example built from parts like `USER_HOME`, or a neutral non-home path of equal length so wrapping behaviour is preserved). Acceptance: `git grep -n -i -E "/(home|Users)/"` shows no real-username or machine path in tracked files other than this card text, and the tests still pass.

---

### ✅ [DONE] F190: Remove unused clipboard_reply_error from src/reply.py

> - **Note:** 2026-12-28, Review passed: clipboard_reply_error removed, parser coverage kept via extract_reply_block; build, --check and 429 tests green. Patch release cut.

`clipboard_reply_error` in `src/reply.py` has no callers outside tests since the fullscreen paste flow was removed. Impact: dead code and tests that exercise only it.

Files and symbols: `src/reply.py` (`clipboard_reply_error`), `tests/test_reply.py` (`test_clipboard_reply_error_validates_session_and_block` and the call near line 662), `tests/test_reply_parse.py` (calls near lines 460, 479, 544, 634, 782).

Acceptance criteria:
- `clipboard_reply_error` and any helper used only by it are removed from `src/reply.py`.
- Tests that exist only to cover it are deleted; tests in `tests/test_reply_parse.py` that also guard reply parsing (complex standard reply, fix with a block, done marker, wrong session, invalid reply) are kept by switching them to the parser entry points still in use, so coverage is not lost.
- `git grep clipboard_reply_error` over source and tests prints nothing.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] F179: Edit every artifact in the external editor and drop the built-in editor

> - **Depends on:** `F178`
> - **Note:** 2026-12-27, Review pass: external-editor-only edits verified, built-in editor and E/Ctrl-E removed, reasoning sync covered by tests; build and 430 tests green

Implements decision 5 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: delete `src/ui_editor.py` `run_inline_editor` and the built-in editor, keep `_ExternalEditorScreen` (move it if the file empties), `src/ui_artifacts.py` (`_edit_artifact`, `_edit_artifact_inline`, `_edit_step_prompt_inline`, `_edit_for_key`, `_artifact_backup_path`), `src/ui_ribbon.py` edit keys (`e`, `E`, `m`, `Delete` in `Prompt`), `src/ui_pager.py` key map, `src/ui_prompt.py` inline `_edit_inline` untouched.

Acceptance criteria:
- `e` opens the external editor for the selected bundle part, script, `Prompt`, `Reasoning`, or result; `m` opens `meta`; `E` and `Ctrl-E` are gone.
- `*.orig` is created before the first change and dropped when the artifact ends unchanged; after an edit syntax (`bash -n`) and safety findings are re-evaluated and the `edited` mark is set.
- There is no editing inside panels and no `Alternate Scroll` / editor terminal-mode code left outside `_ExternalEditorScreen`.
- Unit tests for the removed editor are deleted; build and tests are green; the `README.md` hotkey table is updated.

---

### ✅ [DONE] F178: Script laboratory: findings in the margin and part details

> - **Depends on:** `F177`
> - **Note:** 2026-12-27, review passed: margin severity markers and Part log details verified; build and 441 tests green; safety.py and shell_lex.py untouched

Implements decision 4 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_info.py` (`_format_safety_warning_lines`, `_script_operation_metrics`), `src/ui_sections.py` (`_mark_parts`, `part_log_section`), `src/ui_viewers.py` (`step_part_lines`), `src/safety.py` findings consumed read-only.

Acceptance criteria:
- Script part rows carry a margin marker for `src/safety.py` findings (severity-coded, text marker under `NO_COLOR`).
- The Part log shows the exact part text, its operations, and its findings.
- `src/safety.py` and `src/shell_lex.py` are not modified; tests cover safe, risky, and unparsable scripts; build and unit tests are green.

---

### ✅ [DONE] F177: Bundle laboratory: sys/usr scope badges, summaries, and part details

> - **Depends on:** `F176`
> - **Note:** 2026-12-27, review passed: scope badges, node summaries, delivery-ordered Order groups, and Part log details verified; build and 435 tests green; plain output unchanged

Implements decision 3 of `docs/adr/0004-two-card-tui-layout.md`. Scope and `chain` are independent, so the tree keeps its shape and Order is a second view; no new data model.

Files and symbols: `src/bundle_view.py` (`_build_bundle_tree`, `_collect_order_rows`, `_make_table_row`, part rows), `src/bundle_plan.py` (`classify_bundle_parts_for_api()` reused as is), `src/ui_ribbon.py` (`bundle_card_panels`), `src/ui_viewers.py` (`bundle_row_part`, part viewer).

Acceptance criteria:
- Tree rows show a `sys` / `usr` badge per part and each node shows a `<n> sys / <n> usr` summary; a node with both scopes renders correctly.
- Order (`o`) groups follow delivery order `[system]` -> Session -> `[user]` and each group header shows count and size (for example `system | 4 parts | 12K`).
- The Part log of a selected part shows scope, `chain`, and `line_start`..`line_end` (1-based, from `bundle_plan`).
- Plain-text output (`--show`, `--json`) is unchanged; `NO_COLOR` output keeps the badges as text.
- Tests cover mixed-scope nodes, empty scopes, and legacy plans without `scope`; build and unit tests are green.

---

### ✅ [DONE] F176: Single-card inspector layout with a tab strip and goto

> - **Depends on:** `F175`
> - **Note:** 2026-12-27, review passed: single-card tab strip, goto, expand, config removal verified; build and 432 tests green

Implements decisions 1, 2, and 10 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_layout.py` (remove `ribbon_visible_count`, `ribbon_card_widths`, `ribbon_clamp`, `ribbon_shift`, `join_card_row`, `RIBBON_ZOOM_KEYS` card zoom; add a tab-strip renderer), `src/ui_ribbon.py` (`RibbonState.window` / `slot` / `zoom`, `ribbon_nav`, `ribbon_sync`, `render_ribbon`, `_run_sections`; add `g` prompt), `src/ui_pager.py` (key map: `g`, `Home`, `End`, `f`/`Enter` panel expansion, `Tab` / `Shift+Tab`), `src/config.py` (drop `card_min_cols`), `README.md` options table.

Acceptance criteria:
- Exactly one card is rendered; a tab strip lists the chain (`0:bundle | 1:in 1:out | ...`), highlights the active card, and collapses around it with `<` `>` on narrow widths.
- `[` / `]`, `{` / `}`, `Home` / `End` move; `g` opens a footer prompt accepting `0`, `3`, `3o`, `2_1`, with `Esc` cancelling and unknown targets reported in the footer.
- `f` / `Enter` expand the focused panel to the whole screen and `Esc` closes it, search, or the `g` prompt but never leaves the view; `q` / `Ctrl+C` still confirm.
- Entering with `i` focuses `b(undle)` on `Step 0`, `s(cript)` on Input, and `r(esult)` on Output.
- `card_min_cols` and `RUN_BLOCK_CARD_MIN_COLS` are removed from code, README, and tests; a stale key in `config.json` is ignored without an error.
- Resize keeps the active card; `_sections_key()` and caches still key on every input; build and unit tests are green.

---

### ✅ [DONE] F175: Remove the Actions dialogue, paste queue, and held alternate screen

> - **Depends on:** `F174`
> - **Note:** 2026-12-27, Review passed: Actions dialogue, paste queue, held alternate screen removed; build, --check and 428 tests green; no stale references. Dead clipboard_reply_error tracked in F190.

Implements decisions 2, 6, and 7 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: delete `src/ui_dialogue.py` (move `payload_stats`, `large_output_warning`, `large_copy_prompt` next to the `c` copy code first), `RIBBON_PANELS` `a(ctions)` and `Actions` focus in `src/ui_ribbon.py`, `action_pill_rows()` and the status badge `phase_badge()` / `ribbon_workflow_status()` in `src/ui_layout.py` and `src/ui_ribbon.py`, `fullscreen_handoff()`, `queue_pasted_reply()` and the held-screen branches in `src/ui_prompt.py`, `main_screen_write()` / `alt_screen_held()` in `src/ui_pager.py`, `src/runner.py`, `src/fix.py`, the `dialogue` argument of `_show_info_view()` / `_show_info_fullscreen()`, `src/ui_history.py`.

Acceptance criteria:
- `i` enters the alternate screen and leaving restores the main buffer; inline cards are redrawn normally and nothing is held or swallowed.
- The fullscreen view has no choices: no `Copy`, `Paste from clipboard`, `Append`/`Overwrite`, and no conflict handling; the inline cards keep their own choices and `run -r` / `-rc` pasted replies are unaffected.
- `c` (copy the current file) and its large-copy confirmation, and the `Leave fullscreen TUI?` confirmation, keep working.
- `F169` is canceled (its target is gone); no clipboard utility is probed from the fullscreen view.
- Dead tests removed; build, `--check`, and unit tests are green.

---

### ❌ [CANCELED] F189: Unused clipboard_reply_error after Actions dialogue removal

> - **Note:** 2026-12-27, duplicate of F190

clipboard_reply_error() in src/reply.py has no callers outside tests since the fullscreen Paste choice was removed (F175). Decide whether to delete it with its tests or reuse it for run -r validation.

---

### ✅ [DONE] L5: Review AGENTS.md: remove implementation details

> - **Depends on:** `D14`
> - **Note:** 2026-12-27, Review passed: AGENTS.md reduced to invariants, rationale in ADR 0006, denylist rule removed; build, 443 tests, todo --check green. No release: AGENTS.md is not a shipped deliverable

Problem: AGENTS.md of this repository contains implementation details (source files, modules, functions, step-by-step behavior) that go stale on refactors and duplicate code, README and help text. It also carries a rule built around a local denylist that was only meant as a one-off history cleanup.

Outcome: AGENTS.md holds only what belongs in project agent guidance under the current authoring rules for such files: philosophy, invariants, negative constraints, boundaries and verification. No invariant is lost; the rationale of removed text is preserved in `docs/adr/`.

Agreed decisions:
- Rationale is recorded in one ADR in `docs/adr/` by the prerequisite design task before this task starts. This task only slims AGENTS.md and keeps ADR references where they apply. Pure implementation detail (function and file names, `meta.json` field lists, render order) is dropped, not moved; user-facing behavior stays in `README.md`, the rest in code docstrings. Existing ADR references in AGENTS.md stay where they still apply.
- The "Tool-agnostic tree" rule is removed from AGENTS.md without replacement; a shared rule is discussed separately in the shared rules repository.
- The embedded-rules sync invariant (`agents/run.md` and `agents/run-api.md`) and the verification commands stay.
- Worker tasks no longer edit AGENTS.md (already removed from the F174..F182 criteria).

Acceptance criteria:
- AGENTS.md has no implementation inventories or walk-throughs: no per-function or per-file behavior lists, no field-by-field artifact layouts, no step-by-step flows.
- Every statement removed from AGENTS.md is either kept as a shorter invariant, covered by the ADR from the prerequisite task, or deliberately dropped as implementation detail.
- AGENTS.md contains no "Tool-agnostic tree" rule and no denylist-based verification; `git grep -i denylist` over tracked files finds nothing outside `TODO.md` and `TODO_ARCHIVE.md`.
- `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `todo --check` pass.

---

### ✅ [DONE] F174: Remove in-place fullscreen execution and live step state

> - **Depends on:** `D13`
> - **Note:** 2026-12-27, review passed: fullscreen view never spawns steps; build, build --check, 443 tests, denylist grep clean

Implements `docs/adr/0004-two-card-tui-layout.md` (revised) and the superseded `docs/adr/0003-in-place-fullscreen-execution.md`.

Files and symbols: `src/ui_dialogue.py` (`_begin_live`, `_pump_live`, `_finish_live`, `_enter_end_step`, `live_status_line`, `Execute script` and `Stop execution (SIGINT)` choices), `src/ui_ribbon.py` (`view.live`, `wake`/`tick` keys, live revision in `_sections_key()`), `src/ui_pager.py` (`wake_fd` / `timeout` of `_read_pager_key()`), `src/runner.py` (`_StepExecution(live=True)`, `_execute_in_place()`), `src/ui_prompt.py` (`confirm_execution()` executor callback), `src/ui_info.py`.

Acceptance criteria:
- The fullscreen view never spawns a step: no `live=True` path, no executor argument, no `RUNNING` state; `_StepExecution` keeps serving inline runs unchanged (same `out`, `out.ansi`, `meta.json`).
- Inline `START STEP` / `END STEP` behavior and `--json` output are unchanged.
- Dead tests removed together with the code; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` are green.

- Review (6dca3bf — changes requested):
  - Delivered & verified: live/executor/wake/Stop-SIGINT plumbing removed from src and tests; build, build --check and 431 unit tests green; AGENTS.md in-place bullet removed; inline runs unchanged.
  - To fix:
    1. `src/ui_layout.py` (card header segment styling, `seg.startswith("RUNNING")` branch) is dead: no RUNNING status exists any more; remove it.
    2. `README.md` ribbon shortcuts row (`1`..`9`, `Tab`...) still says "these keys also work while a step runs, and a pasted or executed step appends its card and focuses it"; drop the running/executed wording.
    3. Re-run `python3 build.py && python3 build.py --check` and the unit tests.

- Review (a931fdb — changes requested):
  - Delivered & verified: RUNNING branch removed from `src/ui_layout.py`, README ribbon row cleaned, `python3 build.py && python3 build.py --check` green, 440 unit tests green, no live/executor/wake/SIGINT code left in src or tests.
  - To fix:
    1. `src/ui_info.py` docstring of the output operation table helper says "or the live output of a running step"; no running step exists in the view any more, reword.
    2. `src/ui_dialogue.py` `fullscreen_handoff()` docstring says "an in-place conflict run"; the conflict now runs inline after the view is left, reword.
    3. Re-run `python3 build.py && python3 build.py --check` and the unit tests.

---

### ✅ [DONE] D14: Record rationale of AGENTS.md invariants in one ADR

> - **Note:** 2026-12-27, ADR 0006 records rationale for static risk triage vs sandbox, session lifecycle, and bundle transport headers; gaps marked not recorded

Problem: AGENTS.md carries the rationale of several architectural decisions inside implementation-heavy bullets. The planned slimming of AGENTS.md (`L5`) would drop that rationale unless it is first recorded in `docs/adr/`.

Outcome: one ADR `docs/adr/NNNN-<slug>.md` (next free number) in the format of the existing ADRs (context, decision, rejected alternatives, consequences), covering three topics taken from the current AGENTS.md bullets:
- Static risk triage versus the OS sandbox: why scanning is advisory best-effort triage and isolation is enforced by the sandbox, why shell analysis stays zero-dependency, and the sandbox mount rules (bullets "Shell lexing & static risk triage vs OS sandbox" and "Sandbox mounts").
- Session lifecycle: nested-run guard, completion by the `DONE` marker, auto-archive, and cancelled session start (bullets "Nested `IN_RUN_BLOCK=1` guard" and "Cancelled session start").
- Bundle transport headers: why `Bundle-*` headers live only in `<session>/meta.json`, delivery order of parts, and prompt merging (bullet "Bundle Input Protocol").
The ADR records the why, not function or field inventories. Where the original reasoning or rejected alternatives cannot be found in AGENTS.md, existing ADRs, README, code, or history, the ADR says "not recorded" instead of inventing them.

Acceptance criteria:
- The ADR exists with context, decision, rejected alternatives, and consequences, and covers all three topics.
- It names no internal tools, hosts, home-directory paths, or the owning company.
- `AGENTS.md` is not modified by this task.
- `python3 build.py --check` and `todo --check` pass.

---

### ✅ [DONE] B59: Test suite leaks RUN_BLOCK_* environment when run inside a step

> - **Note:** 2026-12-27, Review passed: tests isolate RUN_BLOCK_* and IN_RUN_BLOCK by prefix, restore after each test; 443 tests pass in a leaky step env and a clean env. No release: tests-only change.

Running `python3 -m unittest discover -s tests` from inside a `run` step fails (39 failures, 3 errors). The code is fine: the child environment carries `IN_RUN_BLOCK` and `RUN_BLOCK_*` settings (`RUN_BLOCK_AUTO_CONFIRM_START`, `RUN_BLOCK_AUTO_CONFIRM_ALLOW`, `RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE`, `RUN_BLOCK_AUTO_CONFIRM_END_BYTES`, `RUN_BLOCK_AUTO_CONFIRM_REOPEN`, `RUN_BLOCK_HANDOFF`, `RUN_BLOCK_LARGE_OUTPUT_BYTES`, `RUN_BLOCK_PARENT_*`), and `tests/helpers.py` clears only a fixed subset of them. Leaked values make `get_setting` report source `env` instead of `default` and trigger auto-confirmation in UI tests. With every `RUN_BLOCK_*` variable and `IN_RUN_BLOCK` unset, all 443 tests pass.

Acceptance criteria:
- `tests/helpers.py` isolates tests from every environment variable with the `RUN_BLOCK_` prefix plus `IN_RUN_BLOCK` (prefix-based, not a hand-maintained list), so new settings need no helper update.
- `python3 -m unittest discover -s tests` passes when started from inside a running step with those variables set, and on a clean shell.
- Isolation is restored after each test (no leakage into the parent process environment).

---

### ✅ [DONE] F185: Align interactive card prompts with the unified [Y/n] / [y/n] format

> - **Depends on:** `L6`
> - **Note:** 2026-12-27, Review passed: unified [Y/n] / [y/n] prompts, Enter ignored on dangerous confirmations, tests and README aligned

Problem: card prompt lines differ in structure and dangerous confirmations use `[y/N]`, which lets Enter pick a default for destructive actions.
Outcome: every interactive card prompt follows the invariant from `AGENTS.md`: `-> <Question>? [Y/n] · <action>/<action>:` for safe actions and `[y/n]` without a default for dangerous ones (`CLEAN SESSIONS` archive/purge, `Discard unsaved changes?`, `START STEP` with safety warnings). Extra actions sit after `·`, never inside the brackets. Enter is ignored on `[y/n]` prompts; EOF and non-interactive input still cancel rather than answer.
Files and symbols: `src/ui.py` (`_clipboard_prompt_line()` and other prompt-line builders), `src/ui_prompt.py`, `src/ui_editor.py` (discard confirmation), `src/ui_dialogue.py`, `src/cli.py` (`--clean` confirmation), `README.md` (interactive prompt table), `tests/`. Modal TUI confirmations (`view.confirm`) are reviewed for the same rule.
Acceptance criteria:
- Every card prompt line matches the unified format; tests assert the exact lines for `START SESSION`, `START STEP` (clean and warning), `END STEP`, `CLEAN SESSIONS`, and the discard confirmation.
- `[y/n]` prompts ignore Enter and require an explicit `y` or `n`; EOF and non-interactive input cancel.
- `README.md` prompt table matches the new lines.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` are green.
- Bump: PATCH

---

### ✅ [DONE] L6: Define the unified interactive prompt format in AGENTS.md

> - **Note:** 2026-12-27, review passed: AGENTS.md states the unified prompt line invariant without contradictions; docs-only change, no release

Problem: interactive cards use inconsistent prompt formats (`START STEP` shows `[Y/n] · e(dit)/i(nfo):`, `END STEP` puts extra actions inside the brackets, the `--confirm` START SESSION card spelled out keys in words, `[y/N]` is used for dangerous confirmations). README describes part of this, but `AGENTS.md` has no invariant, so new cards drift.
Outcome: `AGENTS.md` states one invariant for the prompt line of every interactive card: `-> <Question>? [Y/n] · <action>/<action>:`. The yes/no decision stands alone in the brackets; `[Y/n]` (default in uppercase, Enter accepts) is for safe actions, `[y/n]` with no default (Enter ignored, explicit `y` or `n` required) is for dangerous actions, and `[y/N]` is not used. Extra actions follow `·` as mnemonics such as `p(rompt)/e(dit)/i(nfo)/r(epair)`. Keys are never spelled out in words on the prompt line; their meaning lives in `README.md`.
Files and symbols: `AGENTS.md` (Cross-File Invariants, Dialogue confirmations section).
Acceptance criteria:
- `AGENTS.md` carries the invariant above in a concise form without implementation detail.
- Existing statements in `AGENTS.md` do not contradict it.

---

### ✅ [DONE] B58: Make n cancel the session start at the START SESSION card with --confirm

> - **Note:** 2026-12-27, review passed: n/no/q cancel with --confirm, prompt uses [Y/n] convention; tests green in a clean env

Problem: with `--start --confirm` the START SESSION card asks "Send output to model? [Y/n/p(rompt)/e(dit)/i(nfo)]:" (or "Copy to clipboard?" without the tool handoff), but only q, Esc, Ctrl+C, Ctrl+D and EOF cancel the start and `n` is treated as `skip`: the status line says "Skipped model handoff." and the start proceeds, so the caller launches the model anyway. The prompt shows `n` and does not show `q`, so the operator who answers `n` expects nothing to be sent.
Outcome: in `--confirm` mode `n` and `no` cancel the start exactly like `q`: the session is marked cancelled, the command exits with 130 and the `cancelled` error code in the `--json-out` document, and no payload is handed off. The prompt line of the card follows the common `[Y/n]` convention (default in uppercase, as on the other cards) and does not spell out the keys in words: `-> Send output to model? [Y/n] · p(rompt)/e(dit)/i(nfo):` (or `Copy to clipboard?` without the tool handoff). The cancel status line reads "Cancelled." Without `--confirm` nothing changes: `n` still means skip (no clipboard copy or model handoff) and the prompt text is the same as before.
Files and symbols: `src/ui_prompt.py` (`read_clipboard_key()` key and line parsing for `n`/`no` when `confirm` is set; `confirm_start_continue()` prompt text and result mapping; `offer_clipboard_copy()` status line for the cancel action), `src/ui.py` (`_clipboard_prompt_line()` gains a confirm variant), `src/bundle.py` (`render_start_session_card()`, `_render_start_card()` pass `confirm` through both the clipboard-prompt branch and the branch that calls `confirm_start_continue()`), the `--confirm` help line in `src/cli.py` and `README.md`, `tests/`.
Acceptance criteria:
- With `--start --confirm` on a terminal, pressing `n`, `N` or typing `no` + Enter at the card cancels the start: exit code 130, `cancelled` error in the `--json-out` document, the session carries the cancelled marker, and no clipboard copy or model handoff happens. Both card paths are covered (the clipboard/handoff prompt and the `Continue?` prompt).
- `q`, Esc, Ctrl+C, Ctrl+D and EOF still cancel; Enter and `y` still continue; `p`, `e` and `i` behave as before.
- The prompt line in `--confirm` mode reads `-> <question> [Y/n] · p(rompt)/e(dit)/i(nfo):`, with `<question>` matching the handoff mode (model handoff vs clipboard); it contains no `Enter/y continue, n/q cancel` wording, and tests assert the exact line.
- Without `--confirm`, `n` still returns `skip` with "Skipped model handoff." / "Skipped clipboard copy." and the prompt text is unchanged; tests assert this.
- Help for `--confirm` and the README describe `n` and `q` as cancel keys.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` are green.
- Bump: PATCH

---

### ✅ [DONE] B57: Make the compound parity test independent of the bash version

> - **Depends on:** `F184`
> - **Note:** 2026-12-25, Review pass: wrapper ${V:-$(...)} is valid in every bash; 440 tests and build check pass locally on bash 5.2.21. Runner CI not reachable offline; verified by the tag push.

- Bump: `MINOR`
- Affected files/symbols: `tests/test_shell_lex.py` (`test_unified_compound_parity_across_top_level_cmdsub_and_dq_cmdsub`, the `param_cmdsub` context), `src/` shell lexer helpers only if the lexer itself is wrong.
- Problem: on the hosted `ubuntu-latest` runner this test fails for 9 of 10 compounds in the `param_cmdsub` context with `unexpected EOF while looking for matching '"'` from `check_script_syntax`, while all 440 tests pass locally on bash 5.2.21. The context is built as `OUT="${ V:-$(<compound>) }"` (a space after `${`). Newer bash releases treat `${ ... }` as a command-substitution form, so the generated script is not the parameter expansion the test assumes. Every push since the commit that introduced this test has a red CI, no tag has produced a GitHub Release since then (v0.67.0, v0.67.1, v0.68.0 have none), and the reviewed tasks after v0.68.0 are unreleased.
- First record the bash version used by the hosted runner (for example by a temporary `bash --version` step or from the job log) and confirm the cause.
- Change: make the `param_cmdsub` wrapper a form with the same meaning in every supported bash (no space after `${`), or skip the syntax check for that wrapper when the interpreter reads it differently; keep the quote-state and compound-stack assertions for all contexts. If the lexer mis-handles a real `${ cmd; }` form, record that as a separate task instead of widening this one.
- This release also carries the reviewed but unreleased tasks that followed v0.68.0 (`F167`, `F171`, `F172`, `B55`, `B56`, `F183`), hence `MINOR`.
- Acceptance criteria:
  - The test passes on bash 5.2 and on the runner bash; CI on `main` is green.
  - `python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] F184: Run CI on ubuntu-latest only

> - **Note:** 2026-12-25, review passed: ci.yml has no macos runner, release job keeps needs: test and tag condition, docs make no macOS CI claim; build check and 440 tests pass; no release since only CI config changed

- Bump: `PATCH`
- Affected files/symbols: `.github/workflows/ci.yml` (`jobs.test.strategy.matrix.os`, `jobs.test.runs-on`), `AGENTS.md` / `README.md` only if they state macOS CI coverage.
- Problem: the `test` job runs on `[ubuntu-latest, macos-latest]`. macOS arm64 runners are frequently not acquired (job waits 15 minutes and fails with "The job was not acquired by Runner"), and a failure on either OS cancels the other and skips the tag-gated `release` job, so releases are blocked by runner capacity rather than by code.
- Change: run the `test` job on `ubuntu-latest` only (drop the matrix or reduce it to the single Linux entry). The tag-versus-`VERSION` check and the `release` job stay unchanged.
- Acceptance criteria:
  - `.github/workflows/ci.yml` contains no `macos-*` runner; the `release` job still has `needs: test` and the `refs/tags/v*` condition.
  - No documentation claims macOS CI coverage.
  - Local verification commands of the project pass.

---

### ✅ [DONE] F183: Add run --reopen to continue a completed session before proposing

> - **Note:** 2026-12-25, reviewed: reopen shares one decision with step runs, archive preserved on decline and session_completed, tests/build/denylist green

Problem: a completed session can only be reopened while an already proposed step is being executed (`src/runner.py` reopen branch around `clear_session_completed`), but `--propose` refuses completed sessions with `session_completed` (`propose_doc()` in `src/json_api.py`) and `_propose_session()` unpacks an archived session before that check, so API clients such as run-pi cannot continue a finished session and an archived one is left unpacked after the failed call.

Contract: `run --reopen SESSION [--json | --json-out PATH]`.
- Restores an archived session (same helper as `_propose_session()`), then, if the session is completed, asks `Reopen session?` (default No) unless `RUN_BLOCK_AUTO_CONFIRM_REOPEN` is on, `-y`/`--yes` is given, or `--headless`; on yes calls `clear_session_completed()`. The question and card use the inherited TTY (same box as `SESSION COMPLETED`), so callers run it on the TTY and read the result from `--json-out`; `--json` on stdout follows the existing envelope rules for non-interactive use.
- Result document: `ok: true` with `session` and `reopened` (false when the session was not completed); `ok: false` with error code `declined` (exit 1, session stays completed and, if it was archived, is left as before the call), `not_found`, `usage`, or `session_cancelled`.
- A hold file (`RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE`) disables the auto confirmation as for other `auto_confirm_*` decisions.
- Also make `--propose` on an archived completed session leave the archive intact when it fails with `session_completed`.

Files: `src/cli.py` (argument parsing, `--help` text), `src/json_api.py`, `src/runner.py` (share the reopen decision instead of duplicating it), `README.md` (command table, `RUN_BLOCK_AUTO_CONFIRM_REOPEN` row), `AGENTS.md` if the JSON contract bullets change.

Acceptance criteria:
- Tests: reopen of a completed session (prompt yes, prompt no, `auto_confirm_reopen` on, `-y`, hold file set), of an archived completed session, of a non-completed session (`reopened: false`), unknown session, and the failed `--propose` leaving an archive packed.
- A following `--propose --json --session S` succeeds after a successful reopen.
- `--help`, README, and build/`--check` stay in sync; unit tests are green.

---

### ✅ [DONE] D13: Design fullscreen i(nfo) as a read-only inspector with a muted gruvbox-style green theme

> - **Note:** 2026-12-24, Design agreed; see revised ADR 0004 and tasks F174..F182

Context: the fullscreen card ribbon (`docs/adr/0004-two-card-tui-layout.md`) was built as a full agent TUI. After the `--json` extraction (`docs/adr/0005-json-runner-contract-and-api-client-extraction.md`) it is used to inspect what `run` is about to execute or has executed. F134 (muted green palette) was canceled as superseded by an external client; this task revives the theme goal inside `run`.
Decisions agreed with the owner:
- Remove the `Actions` dialogue entirely (`src/ui_dialogue.py`, `Execute script`, `Copy`/`Paste from clipboard`, conflict `Append`/`Overwrite`) and in-place fullscreen execution (`docs/adr/0003-in-place-fullscreen-execution.md`); the inline `START STEP` / `END STEP` cards stay the only place to decide and run.
- Retheme to a muted, gruvbox-style green palette: calm contrast, no harsh saturated colors, consistent accents for focus, status, and findings (`src/ui_layout.py` theme, `NO_COLOR` stays plain).
Open questions to settle in the design:
- Which panels, hotkeys, and settings survive (`Step 0`, `Input`, `Output`, `Log` tabs, search, `h`, `e`/`E`/`m`, `f`/`F` zoom, `card_min_cols`, multi-card ribbon vs a simpler layout), and what can be dropped without losing inspection value.
- What to do with the held alternate screen, queued pastes, and the status pill once the dialogue is gone (`src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_sections.py`).
- Exact palette (background, foreground, accent, warning, error, dim) and how it maps to existing theme roles.
Deliverables: revised `docs/adr/0004-two-card-tui-layout.md` (and a note superseding the dialogue parts of `docs/adr/0003-in-place-fullscreen-execution.md`), an amendment to section 1 of `docs/adr/0005-json-runner-contract-and-api-client-extraction.md` replacing the "no new features" freeze with the agreed inspector scope, and a breakdown into sequential `F*` tasks (removal, layout, theme) that each leave build and tests green.
Acceptance criteria: ADRs updated; follow-up `F*` tasks created with files, symbols, and acceptance criteria and wired to depend on this task; `AGENTS.md` fullscreen invariants flagged for the follow-up tasks to update.

---

- ❌ [CANCELED] F169: Review handoff=tool: Paste from clipboard still probes clipboard utilities — *2026-12-24, Superseded by D13: the Paste from clipboard dialogue choice is removed with the Actions dialogue* · depends: `D13`
- ✅ [DONE] F173: Publish with a history free of internal references — *2026-12-24, History rewritten with tags preserved: denylist scans of all commits, diffs, and tags are clean; authors unified; tests and todo --check pass. Old history kept in a local mirror backup; not pushed.* · depends: `B56`
- ✅ [DONE] B56: Remove internal tool and company references from the tree; keep run-block abstract — *2026-12-24, Reviewed: denylist scan of tracked files is clean, ADR neutralized, AGENTS.md rule and verification added; todo --check, build --check and 441 tests pass. Note: older commit message 33c7839 still names a tool (history rewrite not done).*
- ✅ [DONE] F170: Cancel a session start from the START SESSION card (--start --confirm) — *2026-12-24, Reviewed: README and AGENTS.md updated, embedded rules untouched, build and 441 tests green* · depends: `F171`, `F172`
- ✅ [DONE] F172: Add run --start --confirm: confirmation at START SESSION card and cancelled start result — *2026-12-24, Review passed: tests green, build check ok, cancel path/json/help verified* · depends: `F171`
- ✅ [DONE] F171: Mark a session as cancelled: cancelled marker, --list/--clean handling, step refusal — *2026-12-24, Review passed: marker, list/JSON, step refusal verified; build, 434 tests, todo --check OK*
- ✅ [DONE] B55: Handle leading and attached redirections in the cd target — *2026-12-24, Reviewed: redirections stripped via unquoted-position regex; acceptance cases covered; build and 432 tests pass*
- ✅ [DONE] F167: Add auto_confirm_hold_file: a file that suspends every auto-confirm — *2026-12-24, Reviewed: all four decisions honor the hold file at decision time; tests, build check pass* · depends: `F166`
- ✅ [DONE] F166: Add auto_confirm_reopen setting to skip the Reopen session question — *2026-12-24, Review passed: setting wired in config/runner/help/README, tests and build check pass* · depends: `F164`
- ✅ [DONE] F164: Add handoff=tool setting: model-oriented card labels without clipboard use — *2026-12-24, Reviewed: handoff=tool setting verified; labels switch, no clipboard lookup/spawn, default unchanged, build and 429 tests pass* · depends: `F165`
- ✅ [DONE] F165: Add run --start --json-out PATH: render START SESSION card and write the start document — *2026-12-24, Reviewed: --start --json-out renders card then writes start doc/error envelope atomically, also on declined card; tests, build check pass* · depends: `B54`
- ✅ [DONE] B54: Strip shell redirections from the cd target in BLOCK PLAN and START STEP Workdir line — *2026-12-24, Review passed: redirections stripped from cd target; build, check and 424 tests pass*
- ✅ [DONE] F168: Add output and prompt fields to the step JSON result — *2026-12-24, Review passed: output/prompt fields verified, tool_result unchanged, build and 424 tests pass*
- ✅ [DONE] F163: Refresh ADR 0005 wording after profile shim removal — *2026-12-24, review passed: ADR 0005 section 7 refreshed, no stale MAJOR/deprecation claims; build check and 422 tests pass*
- ✅ [DONE] F160: Auto-append conflicting step when reopening a session — *2026-12-24, Review passed: auto_append setting appends conflicting step without prompt; tests, build check pass* · depends: `F159`
- ✅ [DONE] F159: Add auto-confirm settings for START STEP and END STEP cards — *2026-12-24, Review passed: settings, exclusions, min() rule and json-out budget covered; build and 420 tests pass* · depends: `F158`, `F161`, `F162`
- ✅ [DONE] F162: Limit git-history to mutating stash/notes subcommands — *2026-12-24, Review passed: read-only stash/notes forms no longer flagged, mutating forms (incl. git -C) still flagged; build and tests pass*
- ✅ [DONE] F158: Make the large-output warning threshold a byte setting — *2026-12-24, Review passed: setting, allowlist, label and tests verified; build and 415 tests pass*
- ✅ [DONE] F154: Drop the deprecated -P/--profile error handling and legacy profile config warning — *2026-12-24, Review passed: shims removed from src/cli.py and src/config.py, README and AGENTS.md updated, unknown-option test added, build check and 413 tests pass* · depends: `F153`
- ✅ [DONE] F161: Require explicit confirmation for Git history-changing commands — *2026-12-24, Review passed: git-history category, tests, build and 414 tests green* · depends: `F143`, `B52`
- ✅ [DONE] B52: Summary drops operations after a leading set/echo/printf in a chained line — *2026-12-24, Review passed: clauses after leading set/echo/printf are classified; tests, build and check pass*
- ✅ [DONE] B53: Roll the version back to the 0.x line — *2026-12-24, Pass: VERSION, src/header.py placeholder and built run agree on 0.62.0; no 1.x strings; build --check and 412 tests pass. Note: local/remote v1.0.0 and v1.0.1 tags still exist (owner-approved deletion not performed)*
- ✅ [DONE] F143: Compress _scan_shell() and summarize_script_actions() heuristics — *2026-12-24, Review pass: net -301 lines (3085 -> 2784), helper removed, build and 412 tests pass; F162 recorded for pre-existing summary gap* · depends: `F141`
- ✅ [DONE] F156: Execute proposed fix steps and write --json-out for --fix — *2026-12-24, Review passed: build check and 411 tests OK; --fix runs proposed fix steps with --json, --json-out, --expect-sha256* · depends: `F155`
- ✅ [DONE] F155: Document the proposed step outcome in AGENTS.md and show it in step cards — *2026-12-24, Review passed: AGENTS.md lists proposed outcome, format_step_status labels it, START STEP reasoning test added; build and 408 tests OK*
- ✅ [DONE] F157: Remove stale chat.json fixtures from archive tests — *2026-12-24, Verified: chat.json fixtures and unused meter limit removed, build check and 407 tests pass*
- ❌ [CANCELED] B51: Document the proposed step outcome in AGENTS.md — *2026-12-24, Duplicate of F155*
- ✅ [DONE] F153: Update README, AGENTS.md, and embedded rules for the JSON runner contract — *2026-12-24, Review passed: README/AGENTS.md document the JSON runner contract; stale API-agent references removed; build and 407 tests pass* · depends: `F152`
- ✅ [DONE] F152: Remove model profile settings, deprecate -P/--profile, and finalize secret scrubbing — *2026-12-24, Review passed: profile settings removed, -P exits 2, legacy keys warned, scrubbing verified in all modes, help rows restored; 407 tests pass* · depends: `F151`
- ✅ [DONE] F151: Remove the built-in LLM API client and decouple the UI and CLI from src/agent.py — *2026-12-24, review passed: agent.py and chat.json coupling removed, build check and 408 tests pass; stale chat.json test fixtures recorded as follow-up* · depends: `F149`, `F150`
- ✅ [DONE] F150: Add run --show --system --transport api_tool for the tool-protocol rule — *2026-12-24, Verified: tool-protocol swap, default, archived and --transport validation covered; build and 426 tests pass* · depends: `F144`
- ✅ [DONE] F149: Add --json step execution, --json-out, --expect-sha256, and executed-script hashes — *2026-12-24, Reviewed: all acceptance criteria met incl. edited-script json-out test; build and 426 tests pass* · depends: `F148`
- ✅ [DONE] F148: Add run --propose, --reject, reasoning flags, and script hashes — *2026-12-24, review passed: propose/reject/reasoning verified, 415 tests and build check pass* · depends: `F144`
- ✅ [DONE] F144: Add common --json envelope, session --json commands, --no-archive, and ext/ artifacts for external brokers — *2026-12-24, Review passed: envelope, session --json commands, --no-archive, --report-file and ext/ round trip verified; build and 403 tests pass* · depends: `B50`
- ✅ [DONE] B50: Parse only the cd target before compound operators in _classify_shell_stmt — *2026-12-24, review passed: cd target split from tail, tests and build check pass* · depends: `F147`
- ✅ [DONE] F147: Add e(dit) to END STEP, NOT RUN, SYNTAX ERROR and other inline cards — *2026-12-24, Review passed: e(dit) offered on END STEP/NOT RUN/SYNTAX ERROR cards when artifact exists, reuses _edit_inline, tests/docs/ADR updated; build and 394 tests pass* · depends: `F146`
- ✅ [DONE] F146: Add e(dit) to START SESSION and START STEP inline cards — *2026-12-24, Reviewed: inline e(dit) on START STEP and START SESSION verified; build and 392 tests pass* · depends: `F145`
- ✅ [DONE] D9: Design machine-readable --json runner contract and extract built-in LLM API client — *2026-12-24* · depends: `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F141`, `F139 -> F140`, `F142`
- ✅ [DONE] F145: Require brief run-block intent in model reasoning (embedded rules) — *2026-12-24, Review passed: both embedded rules carry the intent-in-reasoning requirement, covered by a unit test; build check and 386 tests pass*
- ✅ [DONE] B49: Reject inapplicable execution flags on read-only inspection commands — *2026-12-24, Verified: inspection commands reject -y/--yes/--headless/--sandbox forms before/after target; headless passed explicitly; tests pass*
- ✅ [DONE] B48: Reject unknown options in run --retry and run --fix — *2026-12-24, Review passed: dash-prefixed tokens rejected for --retry and --fix before lookup/stdin read; regression tests cover -x, --bogus, --, -; build check and 383 tests pass*
- ✅ [DONE] B47: Reject unknown options and duplicate scope/artifact flags in run --show — *2026-12-24, verified 147e27d: unknown dash-prefixed options and duplicate --script/--out/--system/--user flags in run --show exit 1 with the --show usage error; regression tests, build.py --check, install parity, and 382 unit tests pass*
- ✅ [DONE] F140: Expand inline cards to full terminal width by default with optional MAX_CARD_COLS cap — *2026-12-24, verified: a792de1 full-width inline cards and 96d91b9 README.md/ADR 0004 sync pass build check and 381 tests; two non-blocking test style notes left as-is* · depends: `F139`
- ✅ [DONE] F141: Simplify shell_lex.py and fail-closed python -c risk scanning — *2026-12-24, Verified remote-exec -c revert, AGENTS.md advisory boundaries, valid Bash 3.2 fail-closed fixtures (51/51 pass bash -n), negative echo/grep checks, build check, and 380 passing tests* · depends: `F136`
- ✅ [DONE] F142: Add --system and --user bundle split output to run --show — *2026-12-24, verified: split_bundle_by_scope() extracted to src/bundle_plan.py with default Bash-rule preservation and no EMBEDDED_RULE_API ref, split_bundle_for_api() delegates cleanly, run --show [<session>[/0]] --system|--user outputs raw scope text for active/archived sessions with help and README docs, build check and 380 tests pass (892d72b)*
- ✅ [DONE] F136: Extract compact shell lexer and simplify static python -c risk scanning — *2026-12-23, Verified 375f8ea (Bash 3.2 case syntax test fix); 378 tests, build --check, and install.sh pass* · depends: `B38`, `F135 -> F137 -> B44 -> B45 -> F139`
- ❌ [CANCELED] B46: Scan Python AST risks on env-prefixed and env-wrapped python -c commands — *2026-12-23, Folded into F136 under simplified direct-AST + fail-closed RISK_RULES static scanner boundary* · depends: `F136`
- ❌ [CANCELED] F138: Instrument unredirected linear compound bodies for step progress markers — *2026-12-23, Keep progress marker injection strictly at top-level depth 0; injecting printf inside compound bodies is fragile across exit codes, pipelines, and redirections* · depends: `F136 -> B46`
- ✅ [DONE] F139: Raise inline Stats yellow-to-red token color threshold from 30k to 50k — *2026-12-22, Verified 50k yellow-to-red inline Stats token color threshold (_STATS_TOK_MID_MAX = 50_000), preserved LARGE_OUTPUT_WARN_BYTES, Parts, bright=True, and NO_COLOR/non-TTY invariants, and passed 372 unit tests and build check.* · depends: `F135`, `F137 -> B44 -> B45`
- ✅ [DONE] B45: Show executed command first in Script summaries for inline env assignments and env wrappers — *2026-12-22, verified quote-aware leading env/wrapper splitting, unquoted parameter expansions, numeric/named FD redirection guards, \*_CWD continuations/unsets, env -u identifier validation, core-command summary tags, and 372 passing unit tests* · depends: `F137 -> B44`
- ✅ [DONE] B44: Fix NOT RUN clipboard handoff, multiline box wrapping, and --fix backslash-anchor diagnostics — *2026-12-22, verified a3f30c1: single-card NOT RUN clipboard handoff with optional r(epair) in cmd_fix and resolvable-session cmd_run_reply split_err routing, embedded newline splitting across inline box rendering and line-by-line anchor previews, and --fix backslash-collapse guard with raw-string hints* · depends: `F137`
- ✅ [DONE] F137: Extract secret scanning, OS sandbox builder, and --fix AST validator from safety.py — *2026-12-22, verified b6a17f1: secret scanning, scrub_child_env, and OS sandbox builder extracted into src/sandbox.py; --fix AST validation and SAFE_FIX_BUILTINS moved into src/fix.py; 366 tests pass* · depends: `B38`, `F135`
- ✅ [DONE] F135: Color-grade bold token counts in inline card Stats rows — *2026-12-22, Verified inline card Stats: bold color-graded token spans across thresholds and wraps, removal of whole-row large-output bolding, bright=True invariance, and unit test coverage* · depends: `F131`, `B40`, `B41`, `B42 -> B43`
- ✅ [DONE] B43: Clamp non-interactive NOT RUN and SYNTAX ERROR card headers to card width — *2026-12-22, Verified non-interactive NOT RUN and SYNTAX ERROR inline card header clamping via card_cols() max_width and TestRunner path/height parity regression tests.* · depends: `B42`
- ✅ [DONE] B42: Close urllib.error.HTTPError in fetch_remote_script on --update HTTP failures — *2026-12-22, Verified lazy urllib.error import, HTTPError stream closure in fetch_remote_script(), and offline HTTP 4xx/5xx ResourceWarning regression tests in TestCli.*
- ✅ [DONE] B41: Fix macOS CI test failures (TMPDIR paths, Bash 3.2 cmdsub comments) and HTTPError cleanup — *2026-12-22, Verified macOS symlinked/long TMPDIR path bounding, START SESSION card clamping and KV continuation alignment, Bash 3.2 cmdsub comment compatibility, and HTTPError cleanup*
- ✅ [DONE] B40: Preserve vertical tree continuation bars across wrapped multi-line rows — *2026-12-21, Verified vertical tree continuation bars and dim SGR styling across wrapped operation, box, and bundle table rows* · depends: `B39`
- ✅ [DONE] B39: Disambiguate unnumbered function-body operations in START STEP preview numbering — *2026-12-21, Verified operation_items step/child classification, non-tree function-body rendering and directory grouping across START STEP and i(nfo), and unit test coverage (330224c)* · depends: `B38`
- ✅ [DONE] B38: Skip shell function bodies and compound blocks in progress instrumentation — *2026-12-21, Verified array-literal compound depth tracking, double-quoted cmdsub case/backtick/comment lexing, += and multi-assign sh_vars resolution, post-run _pre_text filtering, and dead-symbol cleanup (4b48595)*
- ✅ [DONE] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info — *2026-12-20, verified: scope-ordered <session>/0 assembly with ===== Session ===== anchoring, clean-bundle streaming and headerless body decoy guards, --bundle-plan --order/--tree CLI, and Step 0 o(rder) live toggle with synchronized Part log and viewer navigation* · depends: `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`
- ✅ [DONE] B36: Normalize inline progress command width, whitespace, and multiline span suffix — *2026-12-18, 7c1a8ff: verified inline progress whitespace collapsing, strict _hr_width display-width bounds, and multiline (... lines) truncation suffix* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion — *2026-12-18, Verified session archiving in --clean/--purge, auto_archive on completion and fullscreen TUI exit, in-memory --list [--archive] and --sandbox inspection, and transparent archive restoration (9b41248)* · depends: `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files — *2026-12-18, Verified safe_repr short=True override, postponed annotations in src/header.py and tests, in-process CLI and build.py checks, unused import cleanup, and 27 mirrored test modules (320 tests passing)* · depends: `B27 -> B31 -> B32 -> B37 -> B35`
- ✅ [DONE] B34: Mark generated single-file run executable as -diff in .gitattributes — *2026-12-18, 2243d22: verified .gitattributes run -diff rule and isolated git diff/log/show unit tests* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33`
- ✅ [DONE] B35: Split src/reply.py and tests/test_reply.py into modular block parser and reply dispatch layers — *2026-12-18, 2924d69: verified AST split of src/reply_parse.py and src/reply.py with mirrored test_reply_parse.py and test_reply.py suites* · depends: `B27 -> B31 -> B32 -> B37`
- ✅ [DONE] B37: Preserve unfenced --fix target in normalize_api_tool_script and strip indented bullet prefixes in inline headers — *2026-12-18, 55e5ba5: verified unfenced --fix target preservation in normalize_api_tool_script and indented list-marker stripping in inline headers* · depends: `B27 -> B31 -> B32`
- ✅ [DONE] B32: Remove dead legacy symbols, redundant globals() lookups, duplicate redraw code, and non-English literals across src/ and tests/ — *2026-12-17, Verified dead symbol removal, direct function calls without globals(), redraw deduplication, API part classification reuse, and English-only literals* · depends: `B27 -> B31`
- ✅ [DONE] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and embedded run rule/doc sync — *2026-12-17, Verified SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, retry out.ansi cleanup, Python 3.9 --fix EOL hint, and embedded rule/doc sync* · depends: `B27`
- ✅ [DONE] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples — *2026-12-17, verified: two-pass end-of-reply inline block fallback, Pass 1 column-0/DONE precedence, and removal of prose/shell quote lexer*
- ❌ [CANCELED] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step) — *2026-12-16, Superseded by standalone external terminal LLM agent client driving run over D9 --json contract* · depends: `F93`, `F101 -> F102 -> B20`, `L1 -> F104`, `B17`, `F128`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F134: Color-grade bold token counts in inline Stats rows, add fullscreen panel padding, and adopt muted green TUI palette — *2026-12-16, Superseded by standalone external fullscreen TUI client; built-in i(nfo) stays frozen as lightweight inspector* · depends: `F126`, `F131`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F134`, `B27 -> B31 -> B32 -> B33 -> F134`
- ❌ [CANCELED] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats — *2026-12-16, Superseded by standalone external LLM agent and fullscreen TUI clients over D9 --json contract* · depends: `F103`, `F126 -> F127`
- ❌ [CANCELED] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F127`
- ❌ [CANCELED] D12: Design mc-style fullscreen session catalog and session browser — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F127`, `F123`, `F129`
- ❌ [CANCELED] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27 -> B24`
- ❌ [CANCELED] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27`
- ❌ [CANCELED] B23: Replace remaining non-English text and language tags in code, tests, and archive — *2026-12-15, Consolidated into B32*
- ✅ [DONE] F131: Bold Stats line in inline END STEP cards when output exceeds 100k chars — *2026-12-15, verified: LARGE_OUTPUT_WARN_BYTES in src/ui.py, bold Stats row on END STEP output > 100k bytes, and unit tests in tests/test_ui.py* · depends: `B28`
- ✅ [DONE] B28: Wrap inline card status lines to card width before closing bottom border — *2026-12-15, Verified inline card closing status wrapping to card_cols(term_cols) - 2 via _format_closing_status across offer_clipboard_copy, confirm_execution, and prompt_yes_no_box with terminal grid simulation tests.* · depends: `F130 -> F126 -> B29`, `B30`
- ✅ [DONE] B29: Match wrapped 70-column Workdir lines and normalize macOS /private/var symlinks in UI tests — *2026-12-15, verified wrapped Workdir KV SGR continuation, full cwd comparison, and absolute-only symlink resolution in _shorten_home_path* · depends: `F130 -> F126`
- ✅ [DONE] B30: Fail fast on empty piped stdin in cmd_start_session without creating a session — *2026-12-15, Verified: cmd_start rejects empty piped stdin before start_session while preserving TTY rule-only sessions and explicit stdin_text callers*
- ✅ [DONE] F126: Redesign fullscreen TUI into multi-card state ribbon with f/F panel zoom, modal bottom bar, and persistent fullscreen lifecycle — *2026-12-15, verified multi-card ribbon fullscreen TUI, all 12 remediation items, and 309 unit tests* · depends: `F125 -> F128 -> F130`
- ✅ [DONE] F132: Add Bundle-Pre-Run shell prologue hook and Bundle-Post-Run output filter hook for sessions and steps — *2026-12-15, verified: Bundle-Pre-Run shell prologue hook and Bundle-Post-Run fail-closed output filter hook for sessions and steps*
- ❌ [CANCELED] B25: Normalize macOS /private/var symlink in Top Bar home-shortening test — *2026-12-14, Merged into B29*
- ❌ [CANCELED] F133: Remove legacy START SESSION pager paths left after the card ribbon — *2026-12-12, folded into F126 review remediation*
- ✅ [DONE] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support — *2026-12-12, Verified live SSE streaming with on_thinking, cache-aware prompt context token accounting, Vertex /openapi resolution, and profile headers/auth_header* · depends: `F102`, `F118 -> F125`
- ✅ [DONE] F130: Limit inline cards to 70 columns with open-right 48-col borders and no inline resize redraw — *2026-12-12, Verified 70-col inline card cap, open-right 48-col rules, no right borders, and no inline SIGWINCH resize redraw* · depends: `F128`
- ✅ [DONE] F128: Unify 80-col inline cards, add 3-tab terminal log with line wrapping, separate progress/toast/modal channels, and replace model --done with [<session>] DONE marker — *2026-12-05, verified 80-col unified cards, 3-tab Term/Part/Raw logs with Step 0 Bundle/Part, content-aware panel rows, separated progress/toast/modal channels, and [<session>] DONE completion report* · depends: `F125`
- ✅ [DONE] F125: Redesign fullscreen TUI into fixed Input/Output split columns with Top Bar, Context/Step stats, 100KB output guard, and exit confirmation — *2026-12-03, verified 2-card fullscreen TUI, Top Bar + Context Meter, out.ansi colors, 100KB output guard, and exit/interrupt confirmations* · depends: `F118`
- ✅ [DONE] F118: Add in-place fullscreen script execution with live Script Output parts and Log streaming — *2026-12-02, verified in a648e7f: in-place fullscreen execution via _StepExecution(live=True), live Actions status/Interrupt, Script Output operation timings, Log tail streaming, and END STEP transition* · depends: `F124`
- ✅ [DONE] F124: Add quest-dialogue Actions menu, compact START STEP prompt cleanup, in-TUI clipboard copy/paste with session check, and run -i — *2026-12-02, verified: Actions step dialogue (START STEP decisions, END STEP copy/paste/prompt/--done) with diagnostics, strict clipboard session validation and queued paste runs, compact START STEP prompt, and run -i* · depends: `F122`
- ✅ [DONE] F122: Add multi-mode Log panel (part view, raw input/output, model request/response with reply.raw) and Script+Log split fullscreen — *2026-12-02, verified: multi-mode Log panel (Input/Output/Request/Response/Thinking + Script part preview), Script+Log split fullscreen with l/Esc round-trip, and verbatim <step>/reply.raw persistence* · depends: `F121`
- ✅ [DONE] F121: Restructure step view into 6 fixed-height horizontal panels with 50/50 Headers and Script (Input | Output) splits — *2026-12-02, verified: 6 focusable fixed-height horizontal panels, 50/50 Headers and Script (Input | Output) splits, fullscreen toggles, and synchronized part cursor* · depends: `F120`
- ✅ [DONE] F120: Restore native mouse selection (?1007h wheel scroll), []{} history keys, Prompt-only inline editor, and clean part table columns — *2026-12-02, Verified in d997437: native mouse selection with ?1007h wheel scroll, []{}b-only history keys, Prompt-only inline editor, and LINES/CHARS/~TOKENS part tables without operation totals*
- ❌ [CANCELED] B22: Remove unused subprocess import from tests/test_bundle.py — *2026-12-02, Consolidated into F120 (which already updates tests/test_bundle.py) to save a standalone session turn*
- ✅ [DONE] F117: Add in-TUI pager search, minimalist inline text editor with $EDITOR handoff, and SGR mouse/pane resize — *2026-12-02, Verified in 2431f9e; follow-up 6-panel TUI architecture, native mouse selection with wheel scroll, multi-mode Log, and Actions lifecycle scoped in F119 and F118* · depends: `F113`
- ✅ [DONE] F113: Render terminal Markdown in Reasoning section on START STEP cards and fullscreen info — *2026-12-01, verified terminal Markdown rendering in Reasoning across START STEP cards and fullscreen info views* · depends: `F116`
- ✅ [DONE] F116: Separate fullscreen Script/Output/Log sections, side-by-side split, default Parts cursor, and Prompt deletion — *2026-12-01, Verified 5 fullscreen step sections (Headers, Reasoning, Script | Output, Log, Prompt) with blank separators, side-by-side Script | Output at >= 80 cols, direct h/r/s/o/l/p hotkeys, Parts-first Script/Output navigation with Tab full toggle, separate script vs output operation viewers, and confirmed d-to-delete Prompt; 168 tests pass* · depends: `F115`
- ❌ [CANCELED] B21: Drop dead v(iew) aliases from inline card prompt parsers — *2026-12-01, Merged into F118 (including dead e/edit and v/view cleanup in src/ui_prompt.py)*
- ❌ [CANCELED] F119: Mirror ui_pager and ui_viewers unit tests into dedicated test modules — *2026-12-01, Merged into F117 to avoid a standalone test-move session*
- ✅ [DONE] F115: Split src/ui_info.py pager, viewers, and step section loop into focused modules — *2026-12-01, Verified pure structural split of src/ui_info.py into src/ui_pager.py, src/ui_artifacts.py, src/ui_viewers.py, and src/ui_sections.py via explicit InfoViewState; 167 tests pass* · depends: `F109`
- ✅ [DONE] F114: Support Bundle-Workdir and Bundle-Mount file/directory sandbox mounts in bwrap, Seatbelt, and safety checks — *2026-12-01, verified in 1bc82f8: Bundle-Workdir resolution, validated Bundle-Mount file/directory mounts in bwrap/Seatbelt, mount-aware safety analysis, and legacy header cleanup*
- ✅ [DONE] F109: Fix START/END STEP card symmetry, non-dimmed Stats, conflict C(opy) default, and session/step timestamps — *2026-12-01, Verified symmetric START/END STEP cards with per-operation Output, non-dimmed Stats, conflict C(opy) default with existing Output in i(nfo), session/step ISO-8601 UTC timestamps, and bold-underlined Parts table header.* · depends: `F93`
- ✅ [DONE] F112: Remove remaining legacy step artifact, bundle plan bytes, and runner step-header fallbacks — *2026-12-01, Verified removal of legacy step artifact parsing, bundle_plan bytes fallback, runner _block header fallback, and config migrate parameter.* · depends: `F110`
- ✅ [DONE] L4: Forbid wrapping commands in python3 subprocess/os.system inside run blocks in agents/run.md and agents/run-api.md — *2026-11-30, Required direct top-level bash execution without python3 subprocess/os.system wrapping in agents/run.md and agents/run-api.md (v0.42.5)*
- ✅ [DONE] F110: Remove legacy run_block, .agents_bundle, and models.json migration shims — *2026-11-28, Verified legacy run_block, .agents_bundle, and models.json shim removal, tests/test_config.py extraction, and AGENTS.md compaction* · depends: `F108`, `F93`
- ✅ [DONE] F93: Split src/runner.py into src/reply.py, src/fix.py, src/inspect_cmd.py, and src/runner.py — *2026-11-28* · depends: `F94`, `B15`, `B16`, `D11`, `F101`, `F104`, `F108`, `F107`
- ❌ [CANCELED] F111: Move TestConfigSettings from tests/test_runner.py into tests/test_config.py — *2026-11-28, Consolidated into F110*
- ✅ [DONE] F107: Extract session and step metadata persistence from src/config.py into src/session_meta.py — *2026-11-28, Extracted session and step metadata persistence from src/config.py into src/session_meta.py.* · depends: `F101`, `D11`, `F108`
- ✅ [DONE] F108: Simplify CLI flags, remove in-step child-session handoff, and group run -h commands into thematic sections — *2026-11-28, Simplified CLI flags, removed in-step child-session handoff, and grouped run -h into thematic command sections (v0.42.0).* · depends: `D11`
- ✅ [DONE] F102: Add Bundle-Protocol v1 cache-prefix splitter, stdlib HTTP/SSE clients, and chat.json transcript — *2026-11-28, Added src/agent.py, agents/run-api.md (EMBEDDED_RULE_API), Bundle-Protocol v1 cache-prefix splitter, stdlib Anthropic/OpenAI SSE clients, chat.json transcript/compaction, and tests/test_agent.py.* · depends: `F101`, `L3`
- ✅ [DONE] D11: Audit run-block CLI commands, flags, settings, and TUI workflows for simplicity and user value — *2026-11-27, 2026-11-28, audited CLI flags, removed in-step child-session handoff, defined F107/F93 module split, and designed symmetric START/END STEP cards, multi-section fullscreen info, editor prompts, and history navigation*
- ✅ [DONE] B19: Fix quadratic regex backtracking in CR_LINE_RE and _clean_out_text on long single-line output — *2026-11-27, Anchored CR_LINE_RE with re.MULTILINE, guarded CR_LINE_RE in _clean_out_text after CRLF normalization, and reused captured_child_text in run_script.*
- ✅ [DONE] F104: Repair glued RUN_BLOCK/fence lines and inject mode-aware protocol reminders into step output — *2026-11-27, Repaired glued RUN_BLOCK/fence lines, added transport-aware protocol reminders, and added output prompt-injection warnings.* · depends: `B16`, `L1`, `L2`, `L3`
- ✅ [DONE] L3: Trim host CLI flags, child-session handoff instructions, and duplicate glued-fence prose in agents/run.md — *2026-11-26, Trimmed duplicate glued-fence parenthetical, host CLI flags, and child-session handoff instructions in agents/run.md and wrapped prose at 80 columns*
- ✅ [DONE] L2: Forbid fenced code blocks and triple backticks inside internal thinking in agents/run.md — *2026-11-26, Forbade fenced code blocks, triple backticks, and standalone RUN_BLOCK/RUN_FIX lines inside internal thinking in agents/run.md (v0.40.1).*
- ✅ [DONE] F101: Add unified config.json settings loader, model/role profile resolution, and unconditional child env API key scrubbing — *2026-11-26, config.json/.run-block.json settings, model profiles and roles, --config, -P/--profile, unconditional provider key scrubbing* · depends: `D10`, `F85`
- ✅ [DONE] L1: Codify terminal execution boundaries and untrusted output framing in agents/run.md — *2026-11-26, Codified terminal execution boundary, untrusted output framing, and glued/trailing fence rules in agents/run.md*
- ✅ [DONE] B18: Resolve repository audit findings across CLI help alignment, CI tag guard, state dir resolution, dead code, and docs — *2026-11-25, Resolved audit findings across help column alignment, CI tag guard, state dir resolution, dead code removal, and documentation sync*
- ✅ [DONE] B17: Guard --fix and run -r/-rc against duplicate slot allocation on repeated runs — *2026-11-25, Guarded --fix and run -r/-rc against duplicate slot allocation on repeated runs*
- ✅ [DONE] F105: Add clipboard ingestion for run -r (run -rc / --clipboard) and pre-allocation reply validation — *2026-11-24, Added clipboard ingestion for run -r (run -rc / --clipboard), read_clipboard_text(), and pre-allocation reply validation.* · depends: `B16`
- ✅ [DONE] F100: Refine README.md progressive disclosure, add Options table, and update producer chain example — *2026-11-24, Refined README.md progressive disclosure, added Options table under CLI Reference, and updated producer chain example to vitalio/todo-md*
- ✅ [DONE] D10: Design built-in API agent mode in run-block (single run tool, reasoning in BLOCK PLAN, prompt caching, and key isolation) — *2026-11-24, Designed built-in API agent mode, prompt caching, and supervisor-session orchestration in docs/adr/0001-built-in-api-agent-mode.md* · depends: `F86`, `F89`, `F82`, `F74`, `F95`
- ✅ [DONE] F85: Export non-interactive pager defaults in child step execution environment — *2026-11-24* · depends: `D3`
- ✅ [DONE] B16: Fix run -r session resolution override and audit full-reply block extraction edge cases — *2026-11-23, Fixed run -r session resolution override, multi-candidate template filtering, unfenced glued-fence extraction, and double-pass nested heredoc preservation* · depends: `F84`, `B15`
- ✅ [DONE] B15: Fix --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, and AssertionError root-cause hints — *2026-11-23, Fixed --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, AssertionError root-cause hints, and decoupled -y/--yes from --headless* · depends: `F74`
- ✅ [DONE] F94: Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards — *2026-11-23, Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards* · depends: `B14`
- ✅ [DONE] F84: Add run -r / --run [session] full-reply editor mode with automatic block extraction, repair, and step inference — *2026-11-23, Added run -r / --run [session] full-reply editor/stdin mode with block extraction, repair, step inference, and reasoning display* · depends: `F83`, `F74 -> B14 -> F92`
- ✅ [DONE] F92: Split src/ui.py into focused TUI card, fullscreen inspector, and clipboard/prompt modules and remove ticket prefixes from unit tests — *2026-11-23, Split src/ui.py into src/ui.py, src/ui_info.py, and src/ui_prompt.py and renamed ticket-prefixed unit tests* · depends: `B14`
- ✅ [DONE] F99: Update stale run_block and agents/blocks/bash.md references across open tasks in TODO.md — *2026-11-23, Updated legacy run_block, agents/blocks/bash.md, todo_md, and agents_bundle references across open tasks in TODO.md*
- ✅ [DONE] F72: Rename project to run-block and cut over CLI entrypoint from run_block to run — *2026-11-23, Renamed project to run-block, switched build output and CLI entrypoint to run, removed legacy run_block binary on install/update, and cut over GitHub repository to vitalio/run-block.* · depends: `F98`
- ✅ [DONE] F98: Prepare run-block state migration, dual run/run_block parsing, agents/run.md, and --uninstall — *2026-11-23, Prepared run-block state migration with live-step symlink fallback, dual run/run_block parsing, agents/run.md, workdir hyphen/underscore fallback, and --uninstall [--purge]* · depends: `F89`, `F95`, `F97`
- ✅ [DONE] F97: Remove transitional Bundle-Expose/Bundle-Hide headers and legacy fragment kind aliases — *2026-11-23* · depends: `F95`, `F96`
- ✅ [DONE] B14: Fix fullscreen i(nfo) meta hotkey in START SESSION part viewer, END STEP table refresh on out edit, and progress line range edge cases — *2026-11-23* · depends: `F86 -> F74`
- ✅ [DONE] F96: Align context-bundle-protocol parser and prompt-note merger with canonical 4 fragment kinds (rule, file, cmd, prompt) — *2026-11-23, Normalized context-bundle-protocol fragment kinds to rule/file/cmd/prompt, checked fragment_empty on prompt parts, and distinguished upstream chain prompt fragments from root user Prompt parts during dedup and note merging* · depends: `F95`
- ✅ [DONE] F95: Drop Windows and PowerShell support (install.ps1, agents/blocks/pwsh.md, windows-latest CI) and accept export-driven preamble headers — *2026-11-22, Dropped Windows/PowerShell support (install.ps1, agents/blocks/pwsh.md, pwsh/nt branches) and enabled export-driven preamble headers by default with Bundle-Name transport recognition.* · depends: `F82`
- ❌ [CANCELED] F70: Support model-aware token counting once model API integration is added — *Consolidated provider API token/cache usage accounting into D10 and F88* · depends: `D10`
- ✅ [DONE] F74: Diagnose broken blocks, root-cause errors, and interactively repair --fix anchors — *2026-11-22* · depends: `F57`, `B8`, `F81`, `F86`
- ✅ [DONE] F86: Unify fullscreen i(nfo) inspector with END STEP output breakdown table, step-output slice viewer, and artifact hotkeys — *2026-11-22* · depends: `F81`, `B8`, `F87`, `B13`, `F89`, `F90`
- ✅ [DONE] F90: Always render full Parts table in --bundle-plan (remove Summary/--full) and wrap --help to 100 columns — *2026-11-22* · depends: `F89`
- ✅ [DONE] F91: Refresh stale Target files symbol slices in F90 and F86 after the bundle_plan.py split — *2026-11-22, Removed stale src/bundle_plan.py symbol slices from F90 and F86 after F89 split*
- ✅ [DONE] F89: Split bundle_plan.py by responsibility into bundle_parse.py, bundle_plan.py, and bundle_view.py — *2026-11-22* · depends: `F87`, `B13`
- ✅ [DONE] B13: Keep <session>/0 free of raw boundary markers during and after START SESSION editor (_edit_artifact) — *2026-11-22*
- ✅ [DONE] F87: Deduplicate identical or contained bundle fragments and warn on partial text overlaps in bundle plan — *2026-11-22*
- ✅ [DONE] F20: Enhance session management CLI for searching, inspecting headers/bundles/blocks, and retrying steps — *2026-11-22* · depends: `F83`, `F82`
- ✅ [DONE] B8: Preserve stdout/stderr interleaving order in captured out after separate stderr capture — *2026-11-22* · depends: `B12`, `F80`
- ✅ [DONE] F82: Support Bundle-Protocol: 1, task/context fragment kinds, and RUN_BLOCK_STEP_STDOUT_INO — *2026-11-21*
- ✅ [DONE] F83: Implement session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Implemented session lifecycle states, structured step outcomes, and next/last display in run_block -l* · depends: `D1`
- ✅ [DONE] D3: Prevent unintended interactive pagers during block execution — *2026-11-21, Designed non-interactive child pager defaults (CHILD_PAGER_ENV_VARS and RUN_BLOCK_PAGER) in AGENTS.md and created F85*
- ✅ [DONE] D1: Design session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Designed session lifecycle states (bundle-only/active/done), structured step outcomes (ok, exit <rc>, syntax-error, not-run, aborted, saved), and run_block -l next/last formatting in AGENTS.md and F83* · depends: `F42`
- ✅ [DONE] F81: Add Tab operation/part cursor and Enter slice viewer in block i(nfo) inspector — *2026-11-21* · depends: `F69`, `F80`
- ✅ [DONE] F80: Restructure README.md with Quick Start workflow, TUI shortcut table, and scannable feature sections — *2026-11-21, Restructured README.md with Key Features, Quick Start workflow, TUI shortcut tables, and scannable feature sections*
- ✅ [DONE] B12: Stabilize flaky test_f56_progress_alignment_colors_and_silent_collapse (stdout/stderr ordering in live progress output) — *2026-11-21, Use single-threaded select loop prioritizing stdout before stderr in _iter_child_streams*
- ✅ [DONE] F69: Sequential dim bundle table row numbers, folder/part Tab cursor viewer, preserve boundary markup on e(dit), and omit Sandbox: off — *2026-11-21, Sequential dim bundle table row numbers without # header, folder/part Tab cursor viewer, boundary markup preservation on e(dit), and Sandbox: off omission from session bundle preamble* · depends: `F77`
- ✅ [DONE] F79: Defer nested END SESSION and START SESSION cards until after outer END STEP and guard nested step execution — *2026-11-21, Deferred nested END SESSION and START SESSION cards after outer END STEP, linked parent/child session meta, and guarded nested step execution* · depends: `D2`
- ✅ [DONE] D2: Design nested run_block contract (IN_RUN_BLOCK=1) for session initialization and subcommand guards — *2026-11-21, Designed nested run_block contract, subcommand guards, and post-END STEP deferred END SESSION / START SESSION cards in F79* · depends: `F42`
- ✅ [DONE] F77: Unify p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts, hierarchical %, and [total] rows — *2026-11-21, Unified p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts (#1 [header]), hierarchical % column, and top/bottom [total] rows* · depends: `F57`
- ✅ [DONE] F57: Add a(ppend) prompt editor action across clipboard TUI cards (START SESSION, END STEP, SYNTAX ERROR, NOT RUN) — *2026-11-21*
- ✅ [DONE] F42: Support marking sessions as completed (--done) with confirmation before reopening — *2026-11-21*
- ❌ [CANCELED] F48: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Re-prefixed as D9 per ADR 0001* · depends: `F42`, `D2`
- ❌ [CANCELED] F38: Design explicit parent-step DAG lineage for session branches and retries — *Re-prefixed as D8 per ADR 0001* · depends: `F35`
- ❌ [CANCELED] F36: Design pre-flight sandbox dry-run preview via temporary git worktree — *Re-prefixed as D7 per ADR 0001* · depends: `F37`
- ❌ [CANCELED] F37: Design session execution policies and post-step revert guards — *Re-prefixed as D6 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F35: Design tamper-evident hash chain and parent-step verification for session history — *Re-prefixed as D5 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F34: Design workspace state fingerprinting and drift detection across steps — *Re-prefixed as D4 per ADR 0001*
- ❌ [CANCELED] F16: Prevent unintended interactive pagers during block execution — *Re-prefixed as D3 per ADR 0001*
- ✅ [DONE] F15: Forbid trailing prose after closing fence in block rules — *2026-11-20, Already enforced in Rule 1 of src/rules/blocks/bash.md and pwsh.md*
- ✅ [DONE] F78: Speed up test suite and CLI startup (remove tiktoken, lazy urllib, in-process runner) and split test_run_block.py into modular tests/test_*.py — *2026-11-20, Removed tiktoken, made urllib.request lazy, split tests/ into modular files with in-process runner, and fixed test_f59 SIGWINCH race*
- ✅ [DONE] F73: Support -p/--prompt flag to embed prompt text into session bundle — *2026-11-20, Added repeatable -p/--prompt flag to embed prompt text into session bundle across TTY and piped start modes* · depends: `F66`
- ✅ [DONE] F64: Record part line ranges and support viewing individual parts by number in Details and CLI — *2026-11-19* · depends: `F63`, `F54`, `F68`
- ✅ [DONE] F68: Redesign bundle breakdown table in top style, fix header/kind attribution, and highlight heavy parts — *2026-11-19* · depends: `F54`
- ✅ [DONE] F76: Show only Parts without duplicate Summary in START SESSION i(nfo) — *2026-11-19*
- ✅ [DONE] F75: Require explicit choice on safety warnings without default N — *2026-11-20*
- ✅ [DONE] F54: Remove Steps from END box and add hybrid i(nfo) metadata viewer across TUI blocks — *2026-11-20, Remove Steps from END STEP box and unify fullscreen i(nfo) viewer across TUI prompts* · depends: `B11`
- ✅ [DONE] F71: Rename TUI boxes to START SESSION / START STEP / END STEP, unify [Y/n] prompts, and improve renumber UX — *2026-11-19, v0.23.2*
- ✅ [DONE] B11: Fix TUI box height overflow, header duplication on redraw, and keep inline boxes minimal — *2026-11-19*
- ✅ [DONE] F67: Remove obsolete src/bundles/run_block.bundle export and bundle references — *2026-11-19* · depends: `F66`
- ✅ [DONE] F66: Embed terminal block rules in run_block and start rule-only session on bare invocation — *2026-11-19, Embed bash/pwsh terminal block rules in built run_block, inject/deduplicate into session bundles, and start rule-only sessions on bare TTY invocation.*
- ✅ [DONE] F56: Align operation progress lines, update status colors, and collapse silent steps — *2026-11-19*
- ✅ [DONE] F58: Wrap long lines inside all TUI boxes while preserving hanging indents — *2026-11-18, Enforced terminal-width wrapping with hanging indents across all TUI boxes*
- ✅ [DONE] F59: Redraw active TUI box in place on terminal resize (SIGWINCH) — *2026-11-18, Redraw active TUI box in place on terminal resize (SIGWINCH)*
- ✅ [DONE] F61: Auto-detect existing step number collisions in run_block and offer interactive renumbering to the next free step — *2026-11-18, Offer interactive r(enumber) to next free step on step number collision*
- ✅ [DONE] F62: Colorize full PLAN operation lines with bold tags and regular body tint — *2026-11-18*
- ✅ [DONE] F63: Unify Stats and hierarchical tabular bundle Summary/Details with char sizes and clean Preamble — *2026-11-18, Unify Stats/Summary/Details with char sizes, neutral chain hierarchy, and header reconciliation*
- ✅ [DONE] F65: Rename TUI box titles START BUNDLE to BUNDLE and BLOCK PLAN to PLAN — *2026-11-18, Renamed START BUNDLE to BUNDLE and BLOCK PLAN to PLAN across UI, bundle start, help, docs, and tests; rebuilt standalone run_block.*
- ✅ [DONE] B10: Forward all session headers into END and fix session dir resolution — *2026-11-18, Fixed _resolve_session_dir(), passed sdir into offer_clipboard_copy(), added regression tests, and rebuilt run_block.*
- ✅ [DONE] F60: Unify [python] operation tree expansion in BLOCK PLAN — *2026-11-18, Unified [python] operation tree expansion in BLOCK PLAN*
- ✅ [DONE] F55: Hide Bundle-* transport headers from TUI boxes and clamp long Title headers — *2026-11-18, Exclude Bundle-\* transport headers from TUI boxes and clamp long exposed headers* · depends: `F46`
- ✅ [DONE] F47: Add bundle diagnostics, START BUNDLE details view, and --bundle-plan CLI — *2026-11-18* · depends: `F46`
- ✅ [DONE] F46: Implement Bundle Input Protocol header filtering and fragment marker parser — *2026-11-18*
- ✅ [DONE] F53: Hide Sandbox: off in TUI boxes and show Sandbox only when enabled — *2026-11-18, Omit Sandbox: off in TUI boxes while keeping it in session bundles and --sandbox status*
- ✅ [DONE] F43: Brighten Error line, title and border colors, and keep confirmation prompt distinct from Safety warnings — *2026-11-17, Brighten Error, title, and border colors and keep confirmation prompt distinct from safety warnings*
- ✅ [DONE] F49: Record and display execution duration for blocks and numbered operations — *2026-11-17, Record block/operation durations and nest AST sub-items in BLOCK PLAN*
- ✅ [DONE] F52: Support e(dit) on END output (and 0.orig on START BUNDLE) with original backup and stats recalculation — *2026-11-17*
- ✅ [DONE] F51: Support e(dit) on BLOCK PLAN script with original backup and plan/token recalculation — *2026-11-17*
- ✅ [DONE] B9: Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags — *2026-11-17, Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags*
- ✅ [DONE] F50: Recalculate and redraw bundle statistics after e(dit) in START BUNDLE — *2026-11-17, Recalculate bundle statistics and redraw full START BUNDLE box after edit*
- ✅ [DONE] F45: Prefer Workdir from the piped bundle header over the current directory — *2026-11-17, Prefer existing Workdir from stdin preamble when RUN_BLOCK_CWD is auto; synced docs, help, rules, and tests.*
- ✅ [DONE] F44: Connect python-stdlib and python-annotations rules in .agents_bundle — *2026-11-16, Connected stack/python-stdlib and stack/python-annotations rules in .agents_bundle*
- ✅ [DONE] B7: Capture child stderr separately to extract accurate Error lines in END box — *2026-11-16*
- ✅ [DONE] B6: Track multiline quoted strings in BLOCK PLAN analyzer and step instrumentation — *2026-11-16, Track multiline single, ANSI-C, and double-quoted strings in _iter_logical_lines and instrument_script_for_progress*
- ✅ [DONE] F40: Assign distinct non-overlapping ANSI tag colors to all BLOCK PLAN operation types — *2026-11-16*
- ✅ [DONE] F41: Highlight Exit and Error values and dim Fix, Output, and Stats in status boxes — *2026-11-16, Highlight non-zero Exit in bold red, Error in red, and dim Fix/Output/Stats in status boxes*
- ✅ [DONE] F39: Omit redundant Esc label in yes/no confirmation prompt suffixes — *2026-11-16*
- ✅ [DONE] F30: Display plan step numbers in BLOCK PLAN and live progress markers during execution — *2026-11-16, Numbered BLOCK PLAN operations and added live progress markers during interactive execution* · depends: `F29`
- ✅ [DONE] F31: Render read operations in neutral foreground instead of dim gray in BLOCK PLAN — *2026-11-16*
- ✅ [DONE] F32: Unify Esc cancel prompts across interactive TUI boxes — *2026-11-16, Unify Esc cancel prompts across interactive TUI boxes, README, and unit tests*
- ✅ [DONE] F29: Track operation start lines and build instrumented script copies for plan progress — *2026-11-16*
- ✅ [DONE] F33: Replace v(iew) with e(dit) in START BUNDLE to edit session bundle in default editor — *2026-11-16*
- ✅ [DONE] F28: Parse stdin header preamble into session metadata and exclude from session 0 bundle — *2026-11-16*
- ✅ [DONE] F27: Improve BLOCK PLAN and TUI block visual hierarchy and colors — *2026-11-16, Removed brackets around block titles, matched dim border colors to titles, and added BLOCK PLAN color hierarchy for Workdir, Sandbox, Operations, and Safety warnings.*
- ✅ [DONE] F23: Format session bundle Date header in UTC (YYYY-MM-DD HH:MM UTC) — *2026-11-16*
- ✅ [DONE] F26: Refine TUI block borders, key-value alignment, and TTY status colors — *2026-11-16*
- ✅ [DONE] F24: Remove blank lines between directory groups in BLOCK PLAN Operations — *2026-11-16*
- ✅ [DONE] F25: Add # prefix and compact # borders around TUI blocks — *2026-11-16, Rendered all TUI blocks with compact # borders and # line prefixes*
- ✅ [DONE] F22: Replace box-drawing horizontal rules with plain [TITLE] section headers — *2026-11-15, Replaced box-drawing horizontal rules with plain [TITLE] section headers and simplified in-place prompt redraws.*
- ✅ [DONE] F17: Limit --fix to small targeted patches rather than full-block replacements — *2026-11-15*
- ✅ [DONE] B3: Keep subproject working directory when initializing session from subdir — *2026-11-15, Keep subproject working directory when initializing session from subdir*
- ✅ [DONE] F11: Per-step directory layout and extensionless session/output artifacts — *2026-11-15, Implemented per-step directory layout (<session>/<step>/{block.sh|block.ps1,fix.py,out,error,aborted}) and extensionless <session>/0 bundle.*
- ✅ [DONE] F21: Replace bordered TUI boxes with full-width horizontal rule separators — *2026-11-15, Replaced full-perimeter TUI box borders with full-width horizontal rule separators in v0.19.2*
- ✅ [DONE] B5: Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards — *2026-11-15, Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards*
- ✅ [DONE] F19: Store sessions in persistent state directory (~/.local/state/run_block) and add size/prune controls — *2026-11-15, Store sessions in XDG/LocalAppData state directory and add size/prune controls*
- ✅ [DONE] B2: Fix BLOCK PLAN analyzer for backslash continuations, external paths, quoted echo, and multi-dir Python AST — *2026-11-15, Handled shell line continuations, quoted redirects in echo/printf, external paths and \*_CWD prefixes, and multi-directory Python AST loop/deletion grouping*
- ✅ [DONE] F18: Reassemble split run_block payloads caused by inner triple backticks on paste/stdin — *2026-11-15, Implemented _reassemble_split_payload in src/runner.py and added unit tests*
- ✅ [DONE] B4: Add --fix diagnostics, non-overwriting fix slots, and max-attempts loop guard — *2026-11-15, Implemented rich --fix exception diagnostics, non-overwriting fix slot allocation with chain fallback, RUN_BLOCK_MAX_FIX_ATTEMPTS loop guard, and updated bash/pwsh block rules.*
- ✅ [DONE] F1: Native PowerShell (`pwsh`) block execution mode on Windows — *15f24a8*
- ✅ [DONE] F2: Custom user-defined safety rules in config — *15f24a8*
- ✅ [DONE] F3: Session cleanup command (`--clean`) — *15f24a8*
- ✅ [DONE] F4: Smart budget-aware repository map (--tree) — *15f24a8*
- ✅ [DONE] F5: Modular agent rules knowledge base (--rules) — *f618c65*
- ✅ [DONE] F6: Modularize run_block source into src/ with build.py single-file bundler — *83863e7*
- ✅ [DONE] F8: Extract context bundler and engineering rules catalog into standalone agents_bundle project — *99bc5e1*
- ✅ [DONE] F7: Plugin architecture (pre/post hooks, LLM block analyzer, and headless stdout mode) — *412de9c*
- ✅ [DONE] F9: Audit run_block and todo_md architecture against unix-philosophy.md — *412de9c*
- ✅ [DONE] F12: Standardize minimalist TUI box titles and Key: Value body fields; suppress duplicate boxes on interactive decline — *2026-11-14, Release v0.16.3*
- ✅ [DONE] F10: Prompt injection defenses, safe --fix AST validator, and session Sandbox contract — *2026-11-14*
- ✅ [DONE] B1: Parse multiline python3 -c in BLOCK PLAN and prevent RUN_BLOCK closing-fence concatenation — *2026-11-14, fd3d533*
- ✅ [DONE] F13: Add src/bundles/run_block.bundle and remove --agents CLI flag — *2026-11-14*
- ✅ [DONE] F14: Unify TUI box titles and render session headers (Block/Session, Workdir, Sandbox, Role, Task) inside every box — *2026-11-15, Unify TUI box titles and render session headers in every box*
