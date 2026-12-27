### 🔵 [WIP] B58: Make n cancel the session start at the START SESSION card with --confirm

> - **Note:** changes requested: START SESSION prompt must use the [Y/n] convention instead of spelling out keys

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

### 🎯 [NEXT] L6: Define the unified interactive prompt format in AGENTS.md

Problem: interactive cards use inconsistent prompt formats (`START STEP` shows `[Y/n] · e(dit)/i(nfo):`, `END STEP` puts extra actions inside the brackets, the `--confirm` START SESSION card spelled out keys in words, `[y/N]` is used for dangerous confirmations). README describes part of this, but `AGENTS.md` has no invariant, so new cards drift.
Outcome: `AGENTS.md` states one invariant for the prompt line of every interactive card: `-> <Question>? [Y/n] · <action>/<action>:`. The yes/no decision stands alone in the brackets; `[Y/n]` (default in uppercase, Enter accepts) is for safe actions, `[y/n]` with no default (Enter ignored, explicit `y` or `n` required) is for dangerous actions, and `[y/N]` is not used. Extra actions follow `·` as mnemonics such as `p(rompt)/e(dit)/i(nfo)/r(epair)`. Keys are never spelled out in words on the prompt line; their meaning lives in `README.md`.
Files and symbols: `AGENTS.md` (Cross-File Invariants, Dialogue confirmations section).
Acceptance criteria:
- `AGENTS.md` carries the invariant above in a concise form without implementation detail.
- Existing statements in `AGENTS.md` do not contradict it.

---

### 🎯 [NEXT] F174: Remove in-place fullscreen execution and live step state

> - **Depends on:** `D13`
> - **Note:** changes requested: stale live-state references remain in docs/docstrings

Implements `docs/adr/0004-two-card-tui-layout.md` (revised) and the superseded `docs/adr/0003-in-place-fullscreen-execution.md`.

Files and symbols: `src/ui_dialogue.py` (`_begin_live`, `_pump_live`, `_finish_live`, `_enter_end_step`, `live_status_line`, `Execute script` and `Stop execution (SIGINT)` choices), `src/ui_ribbon.py` (`view.live`, `wake`/`tick` keys, live revision in `_sections_key()`), `src/ui_pager.py` (`wake_fd` / `timeout` of `_read_pager_key()`), `src/runner.py` (`_StepExecution(live=True)`, `_execute_in_place()`), `src/ui_prompt.py` (`confirm_execution()` executor callback), `src/ui_info.py`.

Acceptance criteria:
- The fullscreen view never spawns a step: no `live=True` path, no executor argument, no `RUNNING` state; `_StepExecution` keeps serving inline runs unchanged (same `out`, `out.ansi`, `meta.json`).
- Inline `START STEP` / `END STEP` behavior and `--json` output are unchanged.
- Dead tests removed together with the code; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` are green.
- `AGENTS.md` bullet "In-place fullscreen execution" is removed and the editor/dialogue bullets no longer mention execution.

- Review (6dca3bf — changes requested):
  - Delivered & verified: live/executor/wake/Stop-SIGINT plumbing removed from src and tests; build, build --check and 431 unit tests green; AGENTS.md in-place bullet removed; inline runs unchanged.
  - To fix:
    1. `src/ui_layout.py` (card header segment styling, `seg.startswith("RUNNING")` branch) is dead: no RUNNING status exists any more; remove it.
    2. `README.md` ribbon shortcuts row (`1`..`9`, `Tab`...) still says "these keys also work while a step runs, and a pasted or executed step appends its card and focuses it"; drop the running/executed wording.
    3. Re-run `python3 build.py && python3 build.py --check` and the unit tests.

- Review (a931fdb — changes requested):
  - Delivered & verified: RUNNING branch removed from `src/ui_layout.py`, README ribbon row cleaned, `python3 build.py && python3 build.py --check` green, 440 unit tests green, no live/executor/wake/SIGINT code left in src or tests.
  - To fix:
    1. `AGENTS.md` fullscreen layout bullet: `_sections_key()` is described as changing on "live `revision`", but no revision exists in `src/ui_ribbon.py` any more; drop it.
    2. `src/ui_info.py` docstring of the output operation table helper says "or the live output of a running step"; no running step exists in the view any more, reword.
    3. `src/ui_dialogue.py` `fullscreen_handoff()` docstring says "an in-place conflict run"; the conflict now runs inline after the view is left, reword.
    4. Re-run `python3 build.py && python3 build.py --check` and the unit tests.

---

### 🎯 [NEXT] F185: Align interactive card prompts with the unified [Y/n] / [y/n] format

> - **Depends on:** `L6`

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

### 🎯 [NEXT] F175: Remove the Actions dialogue, paste queue, and held alternate screen

> - **Depends on:** `F174`

Implements decisions 2, 6, and 7 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: delete `src/ui_dialogue.py` (move `payload_stats`, `large_output_warning`, `large_copy_prompt` next to the `c` copy code first), `RIBBON_PANELS` `a(ctions)` and `Actions` focus in `src/ui_ribbon.py`, `action_pill_rows()` and the status badge `phase_badge()` / `ribbon_workflow_status()` in `src/ui_layout.py` and `src/ui_ribbon.py`, `fullscreen_handoff()`, `queue_pasted_reply()` and the held-screen branches in `src/ui_prompt.py`, `main_screen_write()` / `alt_screen_held()` in `src/ui_pager.py`, `src/runner.py`, `src/fix.py`, the `dialogue` argument of `_show_info_view()` / `_show_info_fullscreen()`, `src/ui_history.py`.

Acceptance criteria:
- `i` enters the alternate screen and leaving restores the main buffer; inline cards are redrawn normally and nothing is held or swallowed.
- The fullscreen view has no choices: no `Copy`, `Paste from clipboard`, `Append`/`Overwrite`, and no conflict handling; the inline cards keep their own choices and `run -r` / `-rc` pasted replies are unaffected.
- `c` (copy the current file) and its large-copy confirmation, and the `Leave fullscreen TUI?` confirmation, keep working.
- `F169` is canceled (its target is gone); no clipboard utility is probed from the fullscreen view.
- `AGENTS.md` bullets "Fullscreen step dialogue", "Held alternate screen", and "Dialogue confirmations & skips" are rewritten to the new model; dead tests removed; build, `--check`, and unit tests are green.

---

### 🎯 [NEXT] F176: Single-card inspector layout with a tab strip and goto

> - **Depends on:** `F175`

Implements decisions 1, 2, and 10 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_layout.py` (remove `ribbon_visible_count`, `ribbon_card_widths`, `ribbon_clamp`, `ribbon_shift`, `join_card_row`, `RIBBON_ZOOM_KEYS` card zoom; add a tab-strip renderer), `src/ui_ribbon.py` (`RibbonState.window` / `slot` / `zoom`, `ribbon_nav`, `ribbon_sync`, `render_ribbon`, `_run_sections`; add `g` prompt), `src/ui_pager.py` (key map: `g`, `Home`, `End`, `f`/`Enter` panel expansion, `Tab` / `Shift+Tab`), `src/config.py` (drop `card_min_cols`), `README.md` options table.

Acceptance criteria:
- Exactly one card is rendered; a tab strip lists the chain (`0:bundle | 1:in 1:out | ...`), highlights the active card, and collapses around it with `<` `>` on narrow widths.
- `[` / `]`, `{` / `}`, `Home` / `End` move; `g` opens a footer prompt accepting `0`, `3`, `3o`, `2_1`, with `Esc` cancelling and unknown targets reported in the footer.
- `f` / `Enter` expand the focused panel to the whole screen and `Esc` closes it, search, or the `g` prompt but never leaves the view; `q` / `Ctrl+C` still confirm.
- Entering with `i` focuses `b(undle)` on `Step 0`, `s(cript)` on Input, and `r(esult)` on Output.
- `card_min_cols` and `RUN_BLOCK_CARD_MIN_COLS` are removed from code, README, and tests; a stale key in `config.json` is ignored without an error.
- Resize keeps the active card; `_sections_key()` and caches still key on every input; build and unit tests are green; the "Fullscreen layout & caching" bullet in `AGENTS.md` is rewritten.

---

### 🎯 [NEXT] F177: Bundle laboratory: sys/usr scope badges, summaries, and part details

> - **Depends on:** `F176`

Implements decision 3 of `docs/adr/0004-two-card-tui-layout.md`. Scope and `chain` are independent, so the tree keeps its shape and Order is a second view; no new data model.

Files and symbols: `src/bundle_view.py` (`_build_bundle_tree`, `_collect_order_rows`, `_make_table_row`, part rows), `src/bundle_plan.py` (`classify_bundle_parts_for_api()` reused as is), `src/ui_ribbon.py` (`bundle_card_panels`), `src/ui_viewers.py` (`bundle_row_part`, part viewer).

Acceptance criteria:
- Tree rows show a `sys` / `usr` badge per part and each node shows a `<n> sys / <n> usr` summary; a node with both scopes renders correctly.
- Order (`o`) groups follow delivery order `[system]` -> Session -> `[user]` and each group header shows count and size (for example `system | 4 parts | 12K`).
- The Part log of a selected part shows scope, `chain`, and `line_start`..`line_end` (1-based, from `bundle_plan`).
- Plain-text output (`--show`, `--json`) is unchanged; `NO_COLOR` output keeps the badges as text.
- Tests cover mixed-scope nodes, empty scopes, and legacy plans without `scope`; build and unit tests are green.

---

### 🎯 [NEXT] F178: Script laboratory: findings in the margin and part details

> - **Depends on:** `F177`

Implements decision 4 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_info.py` (`_format_safety_warning_lines`, `_script_operation_metrics`), `src/ui_sections.py` (`_mark_parts`, `part_log_section`), `src/ui_viewers.py` (`step_part_lines`), `src/safety.py` findings consumed read-only.

Acceptance criteria:
- Script part rows carry a margin marker for `src/safety.py` findings (severity-coded, text marker under `NO_COLOR`).
- The Part log shows the exact part text, its operations, and its findings.
- `src/safety.py` and `src/shell_lex.py` are not modified; tests cover safe, risky, and unparsable scripts; build and unit tests are green.

---

### 🎯 [NEXT] F179: Edit every artifact in the external editor and drop the built-in editor

> - **Depends on:** `F178`

Implements decision 5 of `docs/adr/0004-two-card-tui-layout.md` and the "External editor handoff" invariant in `AGENTS.md`.

Files and symbols: delete `src/ui_editor.py` `run_inline_editor` and the built-in editor, keep `_ExternalEditorScreen` (move it if the file empties), `src/ui_artifacts.py` (`_edit_artifact`, `_edit_artifact_inline`, `_edit_step_prompt_inline`, `_edit_for_key`, `_artifact_backup_path`), `src/ui_ribbon.py` edit keys (`e`, `E`, `m`, `Delete` in `Prompt`), `src/ui_pager.py` key map, `src/ui_prompt.py` inline `_edit_inline` untouched.

Acceptance criteria:
- `e` opens the external editor for the selected bundle part, script, `Prompt`, `Reasoning`, or result; `m` opens `meta`; `E` and `Ctrl-E` are gone.
- `*.orig` is created before the first change and dropped when the artifact ends unchanged; after an edit syntax (`bash -n`) and safety findings are re-evaluated and the `edited` mark is set.
- There is no editing inside panels and no `Alternate Scroll` / editor terminal-mode code left outside `_ExternalEditorScreen`.
- Unit tests for the removed editor are deleted; build and tests are green; `AGENTS.md` and `README.md` hotkey tables are updated.

---

### 🎯 [NEXT] F180: Input: coalesce queued keys and add tmux-style mouse with a hit map

> - **Depends on:** `F179`

Implements decision 8 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_pager.py` (`_ALT_SCROLL_ON` / `_ALT_SCROLL_OFF`, `_read_pager_key()`, escape-sequence reader, new SGR mouse parser), `src/ui_layout.py` (hit-map recording per frame), `src/ui_ribbon.py` (`_run_sections()` coalescing and click/wheel dispatch), `src/config.py` and `src/header.py` (new `mouse` setting, `RUN_BLOCK_MOUSE`, default `on`, `--help` and `README.md` tables).

Acceptance criteria:
- All input already pending on the tty (wheel bursts, key repeats) is coalesced into one redraw per frame; scrolling by key and wheel does not redraw per event.
- With `mouse=on`: `?1000h` + `?1006h` are enabled and restored on leave (including `SIGWINCH`, suspend, and external-editor handoff); wheel scrolls the panel under the pointer, a click focuses a panel or selects a row, a double click expands a part, and a click on the tab strip jumps to the card; `Shift`+drag selects text in the terminal.
- With `mouse=off` the view uses `?1007h` as before; invalid values fail with the usual config error.
- Partial or malformed mouse sequences never leak into text or searches; tests drive a fake pointer stream; build and unit tests are green; `AGENTS.md` records the single mouse owner.

---

### 🎯 [NEXT] F181: Muted gruvbox-style green theme

> - **Depends on:** `F180`

Implements decision 9 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_layout.py` (`THEME_PALETTE`, `theme_sgr`, `theme_paint`, `theme_row_highlight`, `_paint_card_header`, `render_card`, pills, footer, tab strip), `src/ui_sections.py` and `src/ui_markdown.py` color uses.

Acceptance criteria:
- Roles (TrueColor, with the existing 256 / 16-color fallbacks): `text #d5c4a1`, `muted #928374`, `accent #8ec07c`, `ok #a9b665`, `warn #d8a657`, `err #ea6962`, `sys #7daea3`, `usr #a9b665`, `pill #3c3836`, `row #32302f`, `footer #1d2021`, `border #504945`, `dark #282828`.
- The terminal background is never painted; surfaces use backgrounds only for pills, selected rows, and the footer; 16-color selection stays inverse video; `NO_COLOR` and non-TTY output stay plain.
- Focus, status, `sys` / `usr` badges, and findings use consistent roles; no saturated pure colors remain in `src/ui_*.py`.
- Tests assert palette roles and fallbacks; build and unit tests are green.

---

### 🎯 [NEXT] F182: Update documentation and agent rules for the inspector laboratory

> - **Depends on:** `F181`

Final consistency pass after the layout, editing, mouse, and theme tasks.

Files: `AGENTS.md` (fullscreen invariants: layout and caching, editor handoff, held alternate screen, dialogue, in-place execution, terminal colors), `README.md` (`i(nfo)` section, hotkeys, `mouse` option, removed `card_min_cols`), `docs/adr/0004-two-card-tui-layout.md` (status and filename reference check), `agents/run.md` and `agents/run-api.md` only if they mention removed behavior, `--help` tables in `src/header.py`.

Acceptance criteria:
- No document mentions `Actions`, `Execute script`, `Paste from clipboard` in the fullscreen view, `card_min_cols`, the card ribbon window, or the built-in editor.
- `AGENTS.md` stays a concise invariant guide without per-file inventories or unimplemented specs.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ⚪ [NEW] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`, `F168`

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md` and `agents/run-api.md`, which stays as the tool-mode rule for wrappers that bind an external agent to `run` over the `--json` contract), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D8`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec` in `src/sandbox.py`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_sandbox.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⚪ [NEW] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] L5: Review AGENTS.md: remove implementation details

Problem: AGENTS.md of this repository contains implementation details (source files, modules, functions, step-by-step behavior) that go stale on refactors and duplicate code, README and help text. It also carries a rule built around a local denylist that was only meant as a one-off history cleanup.

Outcome: AGENTS.md holds only what belongs in project agent guidance under the current authoring rules for such files: philosophy, invariants, negative constraints, boundaries and verification. Rationale that is removed stays available elsewhere in the repository in the form the project planner chooses, and no invariant is lost.
Every mention of the denylist and the denylist-based verification is removed from AGENTS.md and from open task criteria in TODO.md. Whether the "Tool-agnostic tree" rule (neutral wording, no internal tool or host names) stays at all is decided during this review; if it stays, it carries no denylist.
This file is the largest in the project group and needs the most care.

Acceptance criteria:
- AGENTS.md has no implementation inventories or walk-throughs.
- Nothing needed to work correctly on the project is lost.
- `git grep -i denylist` over tracked files finds nothing outside `TODO.md` and `TODO_ARCHIVE.md`.
- The repository verification commands and todo --check pass.
