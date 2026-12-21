### ✅ [DONE] B38: Skip shell function bodies and compound blocks in progress instrumentation

> - **Note:** 2026-12-21, Verified array-literal compound depth tracking, double-quoted cmdsub case/backtick/comment lexing, += and multi-assign sh_vars resolution, post-run _pre_text filtering, and dead-symbol cleanup (4b48595)

- Fix shell progress instrumentation and step counting for function definitions, brace groups, and subshells across `src/safety.py` and `src/runner.py`:
  - **Problem**: `_bash_compound_delta()` in `src/safety.py` tracks nesting `depth` only for `if`/`for`/`while`/`until`/`case` keywords and ignores `{`, `}`, `(`, and `)`. As a result, `instrument_script_for_progress()` keeps `depth == 0` inside shell function bodies (`name() { ... }`, `function name { ... }`), brace groups (`{ ...; }`), and multiline subshells (`( ... )`), injecting `printf '%s\n' '__RB_STEP__:<k>'` markers directly inside function bodies. Calling a helper function multiple times re-emits its internal `[k/N]` progress indices on every call (closing the outer call step in `0ms`), pollutes captured stdout when a function is invoked inside `out=$(helper)`, and overwrites `step_durations` / misaligns `out_line_start..out_line_end` in `_ProgressLineFilter.operation_timings()`.
  - **Compound & function depth tracking (`src/safety.py`)**: extend `_bash_compound_delta()` and `instrument_script_for_progress()` to track shell function definitions (`name() { ... }`, `function name { ... }`, `function name() { ... }`), brace groups (`{ ... }`), and multiline subshell groups (`( ... )`) in compound nesting `depth` alongside `if`/`for`/`while`/`until`/`case`, while ignoring braces and parentheses inside quotes, comments, heredocs, parameter expansions, single-line command or arithmetic substitutions, and `case` pattern `)` delimiters so `__RB_STEP__` markers are emitted strictly before top-level statements (`depth == 0`).
  - **Action summary & top-level step numbering (`src/safety.py`)**: skip shell function declaration headers (`name() {`, `function name {`, `function name() {`) and bare `local` / `declare` / `typeset` / `export` / `readonly` identifier declarations without `=` in `summarize_script_actions()` (`CONTROL_FLOW_SKIP_RE` / `_parse_var_assignment()`) so they are not classified as `[exec]` commands or `operation_steps`. Keep commands inside shell function bodies in static `START STEP` preview summaries (`rows`, `operations`, `operation_groups`) so nested reads, writes, git commands, and exec calls remain visible before execution, while excluding function-body internals from `operation_steps` so `[k/N]` totals count top-level execution steps rather than both a helper's internal lines and every call site.
  - **Repeated-marker resilience (`src/runner.py`)**: harden `_ProgressLineFilter` (`_start_step()`, `_note_out()`, `flush()`, `operation_timings()`) when a `step_num` marker arrives more than once by accumulating `step_durations[step]` across invocations instead of overwriting previous durations and keeping `operation_timings()` `out_line_start..out_line_end` ranges monotonic, non-overlapping, and aligned with cleaned `<step>/out` lines.
  - **Tests (`tests/test_safety.py`, `tests/test_runner.py`)**: add unit and execution tests covering `name() { ... }` and `function name { ... }` called multiple times and via `res=$(helper)` stdout capture (verifying zero `__RB_STEP__` leakage into captured stdout and non-repeating `[k/N]` progress), brace groups `{ ...; }`, multiline subshells `( ... )`, `case` patterns with `)`, parameter-expansion braces, and repeated-marker `operation_timings()` duration accumulation and line-range alignment.

- Review (4ee9f68 — changes requested):
  - **Delivered & verified:**
    - Compound and shell function depth tracking in `src/safety.py` (`_bash_compound_delta()`, `_scan_bash_compound_tokens()`, `instrument_script_for_progress()`) for `name() { ... }`, `function name { ... }`, `function name() { ... }`, subshell-body functions, brace groups `{ ... }`, multiline subshells `( ... )`, `case` arms (`;;`, `;&`, `;;&`, quoted/escaped `)`), parameter expansions, arithmetic blocks/expansions, heredocs, and line continuations.
    - `summarize_script_actions()` filtering of function headers and bare `local` / `declare` / `typeset` / `export` / `readonly` declarations (while preserving printing calls like `declare -p`), keeping function-body operations in static preview summaries (`rows`, `operations`, `operation_groups`) while excluding them from `operation_steps`.
    - `_ProgressLineFilter` (`src/runner.py`) per-invocation `_runs` tracking, `step_durations` accumulation across repeated step markers, and monotonic, non-overlapping `operation_timings()` `out_line_start..out_line_end` segmentation, with unit and execution tests in `tests/test_safety.py` and `tests/test_runner.py` (346 tests passing, `python3 build.py --check` clean).
  - **To fix:**
    1. **Array literals misparsed as compound subshells (`src/safety.py`, `_scan_bash_compound_tokens()`):** After an assignment prefix (`words=(...)`, `words+=(...)`, or declaration assignments such as `local -a words=(...)` / `declare -a words=(...)`), `ch == "("` pushes a compound subshell frame `"("` with `cmd_pos = True`, parsing array elements as shell control-flow keywords. On valid Bash (`bash -n` exit `0`) such as `words=(case foo in)` (single-line, `local -a`, or multiline `words=(\n  case\n  foo\n  in\n  bar\n)`) followed by `cat a.txt`, `case ... in` pushes a `case:pat:*` frame that consumes the closing `)` as a pattern delimiter and leaves `compound_stack` permanently non-empty (`['(', 'case:body']`), suppressing `__RB_STEP__` markers for every subsequent top-level command. **Acceptance criteria:** array literal parentheses `(...)` (single-line and multiline, bare and under declaration builtins, including `+=`) must not parse array elements as shell compound keywords and must restore enclosing compound depth at `)`, covered by unit tests in `tests/test_safety.py`.
    2. **Nested `$(...)` inside double quotes breaks on `case` pattern `)`, backticks, and `#` comments (`src/safety.py`, `_scan_quote_stack()`, `_iter_logical_lines()`):** `_scan_quote_stack()` tracks `(` / `)` inside `"$(...)"` without `case ... in ... ) ... esac` pattern or backtick ``...`` handling, and `_iter_logical_lines()` joins multiline `"$(...)"` physical lines with `" "` instead of `"\n"` (with stale annotation `quote_state: str | None = None` on line 687). On valid Bash such as `x="$(case "$m" in a) printf '%s' '"' ;; esac)"` (single-line or multiline) followed by `cat after.txt`, `a)` prematurely pops `'$('`, causing `'"'` to close the outer double quote and `esac)"` to open an unclosed `quote_state = '"'` that swallows subsequent top-level lines in both `_iter_logical_lines()` and `instrument_script_for_progress()`. On multiline `"$(\n  # comment\n  echo ok\n)"` followed on the closing line by `; helper() {` or `; then`, `" ".join(cont_buf)` lets `# comment` comment out the closing `)"` and trailing compound opener in `summarize_script_actions()`. **Acceptance criteria:** `case` pattern `)`, backticks, and `#` comment lines inside single-line and multiline `"$(...)"` preserve accurate quote and compound state across `_advance_quote_state()`, `_iter_logical_lines()`, `summarize_script_actions()`, and `instrument_script_for_progress()`, covered by unit tests in `tests/test_safety.py`.
    3. **`+=` append assignments and multi-assignment lines lose variable values (`src/safety.py`, `_parse_var_assignment()`, `summarize_script_actions()`, `scan_script_risks()`):** `_ASSIGN_HEAD_RE` matches `\+?=` without distinguishing `+=` from `=`, and `_parse_var_assignment()` returns only `first_assign` on multi-assignment lines. Consequently, `dir=..` followed by `dir+=/outside_repo` overwrites `sh_vars["dir"]` with `["/outside_repo"]` instead of appending to `["../outside_repo"]`, and `a=1 dir=../outside_repo` (or `local a=1 dir=../outside_repo`) drops `dir`, leaving `cd "$dir"` unresolved (`$dir`) in `summarize_script_actions()` and `scan_script_risks()`. **Acceptance criteria:** append to existing `sh_vars` values on `+=` and record all pure `name=val` / `name+=val` operands on multi-assignment lines in both callers, covered by unit tests in `tests/test_safety.py`.
    4. **`Bundle-Post-Run` leaves pre-marker output `_pre_text` unfiltered (`src/runner.py`, `_ProgressLineFilter.filter_captured_output()`):** `clear_captured_output()` clears `self._pre_text`, whereas `filter_captured_output()` filters only `self._runs` and leaves `self._pre_text` untouched. When pre-step output exists before `__RB_STEP__:1` (e.g., an uninstrumented leading `echo`) and `Bundle-Post-Run` adds or removes lines in it, `operation_timings()` computes `pos = self.line_base + int(pre["lines"])` from unfiltered `_pre_text`, misaligning `out_line_start..out_line_end` against filtered `<step>/out`. **Acceptance criteria:** filter `self._pre_text` via `filter_fn` in `filter_captured_output()` so `operation_timings()` line ranges remain aligned with `<step>/out`, covered by a regression test in `tests/test_runner.py`.
    5. **Dead symbols, write-only fields, and duplicated regexes (`src/safety.py`, `src/runner.py`):** Remove unused `VAR_ASSIGN_RE` (`src/safety.py:125`); either derive `_FUNC_NAME_PAT` from `_BASH_RESERVED_WORDS` (`src/safety.py:132`) or remove the unused constant; deduplicate `_FUNC_HEADER_RE` vs `CONTROL_FLOW_SKIP_RE` (`src/safety.py:143, 418, 1280`); and remove unused write-only `self.step_order` and `self._op_text` fields on `_ProgressLineFilter` (`src/runner.py:367, 369, 501-502, 514, 617, 622, 634`).

---

### ✅ [DONE] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

> - **Depends on:** `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`
> - **Note:** 2026-12-20, verified: scope-ordered <session>/0 assembly with ===== Session ===== anchoring, clean-bundle streaming and headerless body decoy guards, --bundle-plan --order/--tree CLI, and Step 0 o(rder) live toggle with synchronized Part log and viewer navigation

- Bump: `MINOR`
- Consume `Bundle-Protocol: 1` `"scope": "system" | "user"` fragment metadata, place the dynamic session header block under an explicit `===== Session =====` section between `[system]` and `[user]` in `<session>/0`, and add a model-delivery order view mode alongside the source-chain hierarchy tree across `src/bundle.py`, `src/bundle_parse.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/session_meta.py`, `src/agent.py`, `src/cli.py`, `src/ui_viewers.py`, `src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Protocol `scope` ingestion & `===== Session =====` placement in `<session>/0` (`src/bundle.py`, `src/bundle_parse.py`, `src/bundle_plan.py`, `src/session_meta.py`, `src/agent.py`)**:
    - Persist `"scope": "system" | "user"` on every `bundle_plan["parts"]` entry from `Bundle-Boundary` JSON markers (defaulting `inject_embedded_block_rule()` and `kind == "rule"` parts to `"system"`, `kind == "header"` `===== Session =====` to `"user"`, and unframed/legacy fallback parts without explicit `"scope"` to `"system"` for `rule` and root `AGENTS.md` `file` parts and `"user"` otherwise), and move `[system]`/`[user]` part partitioning (`classify_bundle_parts_for_api()`) into `src/bundle_plan.py` without hardcoded filename heuristics when `"scope"` is present.
    - Assemble `<session>/0` (and `0.raw`) in `format_start_bundle()` and `reconcile_bundle_plan()` strictly in `[system] -> [user]` delivery order: all `scope == "system"` parts first from token 0, followed by `===== Session =====` containing the dynamic session headers (`Session`, `Next-Block`, `Workdir`, optional `Sandbox`, `Date`, and exposed context headers as `kind == "header"`, `scope == "user"`), followed by remaining `scope == "user"` parts (`cmd`, `file`, `prompt`), so flat clipboard/text chat sessions share the exact same byte-identical `[system]` prefix as `split_bundle_for_api()` and `--bundle-plan --order`.
    - Update `_update_bundle_text_header()`, `refresh_bundle_plan_meta()`, `refresh_bundle_plan_after_edit()`, `_merge_bundle_and_meta_headers()`, `parse_bundle_header_items()`, and archived session inspection (`_read_archived_bundle_head()` and `inspect_archived_session()` in `src/session_meta.py`, avoiding the 4 KB leading-bytes assumption when `===== Session =====` sits below `[system]`) so reading and mutating session headers works cleanly both for `===== Session =====` below `[system]` and for legacy top-of-file session preambles.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/cli.py`, `src/ui_viewers.py`, `src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` and `--tree` (default `--tree`, rejecting mutually exclusive `--order --tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`, syncing usage strings in `src/header.py`, `src/cli.py`, and `src/bundle_view.py`.
    - In `order` mode, render bundle parts in exact stitched prompt delivery order grouped under `[system]` (`scope == "system"` parts) and `[user]` (`scope == "user"` parts starting with `===== Session =====`), displaying each part's canonical part index without a `lines` column (`F126`).
    - In the `Step 0` card in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the source-chain hierarchy tree and the model-delivery order table, storing the active bundle view mode on `PanelState`, including it in the `ribbon_bundle_panels()` cache key, and synchronizing row/part selection (`#1..#N`), `_info_table_rows()`, `bundle_row_part()`, `_open_part_viewer()`, and `bundle_log_source()` (`Bundle` / `Part` tabs) in `src/ui_viewers.py`.
- Add unit tests in `tests/test_bundle.py`, `tests/test_bundle_parse.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_session_meta.py`, `tests/test_agent.py`, `tests/test_cli.py`, `tests/test_ui_viewers.py`, `tests/test_ui_ribbon.py`, `tests/test_ui_info.py`, and `tests/test_ui.py` covering `scope`-driven `<session>/0` `===== Session =====` placement, archived session header inspection after `===== Session =====` relocation, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling with synchronized `Part` log and viewer navigation in `Step 0`.

- Review (`b96ca195` — changes requested):
  - **Delivered & verified:**
    - `Bundle-Protocol: 1` `"scope": "system" | "user"` ingestion and fallback defaults (`rule` and legacy root `AGENTS.md` -> `"system"`, `header` `Session` and remaining parts -> `"user"`), `classify_bundle_parts_for_api()` in `src/bundle_plan.py`, and `[system] -> ===== Session ===== -> [user]` bundle assembly in `format_start_bundle()` and `reconcile_bundle_plan()`.
    - Streaming header extraction (`_stream_bundle_header_lines()`) past large `> 4 KB` `[system]` prefixes for `_read_archived_bundle_head()`, `inspect_archived_session()`, and `parse_bundle_header_items()`.
    - `run --bundle-plan [<session>] [--order | --tree] [--json]` CLI support with mutual-exclusion check, `[system]`/`[user]` group summary rows without a `LINES` column, and live `o` (`o(rder): model/tree`) toggling on `Step 0` with `RibbonState.cache` invalidation and `_remap_bundle_cursor()` synchronization across `Bundle` table, `Part` log tab, and `PART`/`BUNDLE` viewer (`python3 build.py --check` and all 336 unit tests pass).
  - **To fix:**
    1. **Anchor `===== Session =====` header resolution against decoy blocks inside fragment payloads (`src/session_meta.py`, `src/bundle_plan.py`, `src/bundle.py`)**: `_find_session_header_span()` and `_stream_bundle_header_lines()` currently match the first unindented `===== Session =====` followed by any single `BUNDLE_HEADER_RE` `Key: Value` line (and `_find_session_header_span()` scans the entire file for `SESSION_SECTION_RE` before checking a legacy top-of-file session header block, while `assemble_scoped_bundle()` re-scans `full_lines` from line 0 instead of using the known offset of `session_block` between `sys_clean` and `usr_clean`). If a `[system]` rule/file or a legacy bundle's `[user]` body contains an example `===== Session =====` block, `get_sandbox_mode()` silently downgrades `"strict"`/`"nonet"` sessions to `"off"`, `get_work_dir()` loses the session `Workdir`, `assemble_scoped_bundle()` leaves `[system]` parts with `line_start=None`/`line_end=None` (breaking `extract_bundle_part()` and dropping the part from `split_bundle_for_api()`), and `set_session_bundle_header()` (`_update_bundle_text_header()`) mutates the decoy block instead of the real `===== Session =====` section. Require canonical session envelope keys (`Session` and `Next-Block`/`Workdir`/`Date`) when matching session header blocks, check legacy top-of-file session headers before body lines in `_find_session_header_span()`, skip `<!-- bundle:<nonce>:part --> ... <!-- bundle:<nonce>:end -->` spans when scanning raw boundary text, use the exact assembled `session_block` span inside `assemble_scoped_bundle()`, and add regression tests in `tests/test_bundle.py` and `tests/test_session_meta.py`.
    2. **Keep `<session>/0` and `0.raw` synchronized on interactive `p(rompt)` notes and subsequent header mutations (`src/ui_prompt.py`, `src/bundle_plan.py`)**: `append_note_to_file(..., as_prompt=True)` in `src/ui_prompt.py` still calls `parse_stdin_preamble(raw_txt)` on `0.raw` and writes uncollapsed prompt text via `inject_embedded_prompt(current, prompt=text)` to `<session>/0`. When an appended note contains 3+ consecutive newlines, `<session>/0` keeps `\n\n\n` while `assemble_scoped_bundle()` in `refresh_bundle_plan_meta()` collapses `exp_clean` to `\n\n`, causing `exp_clean.strip() == text.strip()` to fail and fall back to `refresh_bundle_plan_after_edit(..., track_lines=False)`; a subsequent `set_session_bundle_header(sdir, "Sandbox", ...)` insertion or removal then leaves intermediate `[user]` part `line_start`/`line_end` ranges off by 1 line. Update `append_note_to_file()` to split `0.raw` via `split_bundle_session_section()` and keep `<session>/0` normalized in lockstep with `0.raw`, and add a regression test covering multi-blank `p(rompt)` append followed by `set_session_bundle_header()`.
    3. **Align adjacent boundary-marker separator spacing between `<session>/0` and `split_bundle_for_api()` (`src/bundle_plan.py`, `src/agent.py`)**: `_stitch()` in `assemble_scoped_bundle()` joins any consecutive fragments with `"\n"` whenever `had_blank` is `False` (and strips trailing blank lines inside `part_lines` without recording a blank separator), whereas `split_bundle_for_api()` restricts single-newline joining strictly to consecutive `rule`/`rules` fragments and always joins non-rule `[system]` chunks, `system_blocks`, and `[user]` chunks with `"\n\n"`. When boundary markers are adjacent (`<!-- bundle:<nonce>:end -->\n<!-- bundle:<nonce>:part ... -->` without an intervening blank line), `<session>/0` glues `rule -> file`, `file -> file`, and `cmd -> prompt` with `"\n"`, breaking byte-identical `[system]` prefix and `[user]` parity with `split_bundle_for_api()`. Restrict single-newline joining in `_stitch()` to consecutive `rule`/`rules` fragments (accounting for trailing blanks inside `part_lines`) and extend `tests/test_agent.py` to test adjacent boundary markers.
    4. **Deduplicate `Bundle-Boundary` marker scanning and remove dead `BUNDLE_VIEW_MODES` (`src/bundle_plan.py`, `src/ui_sections.py`)**: Extract one canonical boundary-fragment scanner in `src/bundle_plan.py` shared by `parse_bundle_fragments()` and `assemble_scoped_bundle()` instead of maintaining two parallel marker-parsing loops, and remove (or wire) the unused `BUNDLE_VIEW_MODES` constant in `src/ui_sections.py`.

- Review (`7b32f60e` — changes requested):
  - **Delivered & verified:**
    - Canonical session envelope validation (`_parse_session_envelope()`), `hint_range` / `expected_session` candidate selection, exact `session_block` span wiring in `assemble_scoped_bundle()`, unified `_scan_boundary_fragments()` boundary scanner, and removal of unused `BUNDLE_VIEW_MODES`.
    - Normalized `<session>/0` and `0.raw` synchronization in `append_note_to_file(..., as_prompt=True)` across multi-blank prompt notes and subsequent `set_session_bundle_header()` mutations (`hdr_delta` shifting in `refresh_bundle_plan_after_edit()`).
    - Byte-identical separator parity between `_stitch()` in `assemble_scoped_bundle()` and `split_bundle_for_api()` on adjacent `Bundle-Boundary` markers (`python3 build.py --check` and all 339 unit tests pass).
  - **To fix:**
    1. **Do not scan header-stripped fragment bodies for `===== Session =====` in `parse_bundle_fragments()` / `_split_section_fallback()`, and forward resolved session spans to fallback `reconcile_bundle_plan()` callers (`src/bundle_plan.py`, `src/session_meta.py`, `src/agent.py`)**: `parse_bundle_fragments()` (`src/bundle_plan.py:722`) and `_split_section_fallback()` (`src/bundle_plan.py:541, 566`) operate exclusively on header-stripped bodies (after `parse_stdin_preamble()` in `cmd_bundle_plan()` or `split_bundle_session_section()` in session loaders), yet both invoke `reconcile_bundle_plan(plan, clean_body + "\n", track_lines=False)` after boundary markers have been stripped from `clean_body`. When a piped `stdin` bundle (`cat bundle.txt | run --bundle-plan [--order | --json]`) contains a fragment with a valid `===== Session =====` envelope followed by a blank line (such as an attached `clipboard.txt` session log or documentation example), `_find_session_header_span()` matches the decoy block inside `clean_body`, fabricates a duplicate `[header] Session` part overlapping the fragment's `line_start..line_end`, inflates `part_count` and `Total` line/char/byte/token counts, and reorders `stdin` parts. In addition, `_split_section_fallback()` splits unframed file bodies at embedded `===== Session =====` headings into `kind == "header"`, `_iter_session_header_candidates()` matches mid-file `===== Session =====` lines even when not preceded by a blank separator line (e.g. immediately below `===== File: FORMAT.md =====`), and fallback callers (`load_session_bundle_plan()`, `refresh_bundle_plan_meta()`, `_enrich_bundle_plan()`, `split_bundle_for_api(bundle_text=...)`) invoke `reconcile_bundle_plan()` without passing the resolved `session_span` (`expected_session` / `hint_range`). Suppress session-header extraction when reconciling headerless fragment bodies in `parse_bundle_fragments()` and `_split_section_fallback()`, require mid-bundle `===== Session =====` candidates (`idx > 0`) to follow a blank line (or boundary close marker in raw text), forward the resolved `session_span` into `reconcile_bundle_plan()` in session loaders, and add regression tests in `tests/test_bundle_view.py`, `tests/test_bundle_plan.py`, and `tests/test_agent.py`.
    2. **Do not skip unclosed `<!-- bundle:...:part -->` lines when streaming clean `<session>/0` files (`src/session_meta.py`)**: `_iter_session_header_candidates()` (`src/session_meta.py:419-476`) only precomputes `closed_opens` when `isinstance(bundle_lines, list)`. When `bundle_lines` is a file or tar stream iterator (`closed_opens is None`), `inspect_archived_session()` (`src/session_meta.py:1063`, called with `boundary=None`, activating `_ANY_BUNDLE_PART_RE`), `parse_bundle_header_items()` (`src/session_meta.py:1007`), and `_read_archived_bundle_head()` (`src/session_meta.py:283`) enter `active_nonce` on any matching `<!-- bundle:<nonce>:part ... -->` line inside clean `<session>/0` (from which real transport markers were already stripped). If a `[system]` rule, doc, or diff fragment above `===== Session =====` quotes a single unclosed opening marker line (e.g. `<!-- bundle:example:part {"kind":"rule"} -->`), `active_nonce` stays active until EOF and swallows the real `===== Session =====` section, dropping `Session`, `Next-Block`, `Workdir`, `Sandbox`, and `Date` from `inspect_archived_session()["headers"]` and silently downgrading `get_sandbox_mode()` to `"off"` on non-boundary (or same-nonce-quoted) sessions. Only enable `Bundle-Boundary` span skipping when scanning raw boundary-marked text (such as `0.raw`), never when reading clean `<session>/0` (active or archived), and guard iterator scans so an unclosed opening marker cannot permanently blind header detection; add regression tests in `tests/test_session_meta.py`.

---

### ✅ [DONE] B36: Normalize inline progress command width, whitespace, and multiline span suffix

> - **Depends on:** `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
> - **Note:** 2026-12-18, 7c1a8ff: verified inline progress whitespace collapsing, strict _hr_width display-width bounds, and multiline (... lines) truncation suffix

- Bump: `PATCH`
- Unify single-line operation description formatting across `_ProgressLineFilter._format_step_banner()` and `_ProgressLineFilter._format_step_done()` in `src/runner.py`:
  - **Whitespace collapsing**: normalize `info["desc"]` runs of whitespace, tabs, and indentation across newlines via `re.sub(r"\s+", " ", raw_desc).strip()` instead of `.replace("\n", " ")` so multiline commands (`node -e`, `jq`, `awk`, `curl`) do not waste terminal columns on leading indentation.
  - **Display-width single-row invariant**: size `_format_step_banner()` strictly against `_hr_width()` (accounting for the leading `▸ ` / `> ` arrow prefix) and truncate via `display_width()` / `_truncate_width()` instead of `max(40, _hr_width() - 4)` and `len(desc)`, preventing multi-row terminal wrapping on narrow terminals (`< 44` columns) or wide Unicode tokens (such as `café` or `日本語`) so `\033[1A\r\033[2K` in `_format_step_done(..., collapsed=True)` always clears the entire banner cleanly.
  - **Multiline `(<N> lines)` truncation suffix**: when a truncated operation spans multiple script lines (`end_line > line` in `step_map[step_num]`, `N = end_line - line + 1 >= 2`) and its `desc` does not already include a line-count summary (`python` / heredoc `N lines`), preserve a trailing `... (<N> lines)` suffix whenever the available column budget fits both a non-empty command prefix and the suffix (falling back to standard `...` truncation on very narrow widths) across both `_format_step_banner()` and collapsed `_format_step_done()`.
- Add unit tests in `tests/test_runner.py` (and update progress expectations in `tests/test_ui.py` if needed) covering multiline indentation collapsing, `... (<N> lines)` suffix preservation and narrow-width fallback, wide Unicode `display_width()` truncation, and strict `<= _hr_width()` single-row bounds.
- Acceptance criteria:
  - Both `_format_step_banner()` and collapsed `_format_step_done()` collapse internal whitespace runs and never exceed `_hr_width()` display columns across narrow terminals and wide Unicode characters.
  - Truncated multiline non-`python`/non-heredoc operations append `... (<N> lines)` when width permits and omit the suffix when the command fits without truncation or when `desc` already reports line count.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ✅ [DONE] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

> - **Depends on:** `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
> - **Note:** 2026-12-18, Verified session archiving in --clean/--purge, auto_archive on completion and fullscreen TUI exit, in-memory --list [--archive] and --sandbox inspection, and transparent archive restoration (9b41248)

- Bump: `MINOR`
- Scope: session archiving, `--clean` / `--purge`, and auto-archive on completion (`src/inspect_cmd.py`, `src/session_meta.py`, `src/config.py`, `src/cli.py`, `src/header.py`, `README.md`).
- **Archive-by-default in `run --clean` with explicit `--purge` for deletion**:
  - Update `run --clean [--keep N | --older-than DAYS | --max-size MB | --all] [--purge] [--yes] [session...]` so that by default it packs target session directories (including `<step>/reply.raw` and `<session>/chat.json`) into `<base_dir>/archive/<session>.tar.gz` and removes the unpacked directory from active `<base_dir>/`, while `--purge` permanently deletes target sessions (and/or matching archives).
- **Auto-archiving on session completion (`--done` and fullscreen TUI completion)**:
  - Automatically archive completed sessions upon `run --done` (or fullscreen TUI session completion), controlled by `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE`.
- **Archive listing & transparent restoration**:
  - Surface archived sessions in `run --list` (or `run --list --archive`) and transparently unpack/read archived sessions when accessed via `run -i <session>`, `run --show <session>`, or `run --retry <session>`.
- Add unit tests in `tests/test_inspect_cmd.py` and `tests/test_cli.py`.

- Review (49c4522 — changes requested):
  - Delivered & verified:
    - Atomic `<base_dir>/archive/<session>.tar.gz` packing (`0700`/`0600`, symlink-skipping, `.pending-*` filtering, `reply.raw` and `chat.json` preservation, archive mtime preservation) and safe staged restoration rejecting path traversal, foreign roots, and non-regular/non-dir tar members in `src/session_meta.py`.
    - Archive-by-default `run --clean` (`--keep`, `--older-than`, `--max-size`, `--all`, `--yes`, named sessions), permanent active/archive deletion with `--clean --purge` (cleaning up empty `archive/`), and nested `IN_RUN_BLOCK=1` exit-2 guard on `--clean`.
    - `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE` setting (including `.run-block.json` project allowlist), auto-archiving after `run --done`, `[<session>] DONE` replies (`run -r`), deferred nested `--done`, `run -i` completion, and `END STEP` `i(nfo)` completion, plus in-memory `run --list [--archive]` inspection and transparent restoration across `-i`, `--show`, `--retry`, `--fix`, `--bundle-plan`, `-r`, and step execution (`python3 build.py --check`, `bash -n install.sh`, and 324 unit tests pass).
  - To fix:
    1. `src/ui_dialogue.py` (`_paste_from_clipboard()`), `src/ui_prompt.py` (`confirm_execution()`, `_in_place_status()`), and `src/runner.py` (`run_script()`): fix fullscreen TUI `[<session>] DONE` completion when entered from `START STEP`:
       - In `_paste_from_clipboard()` (`src/ui_dialogue.py:204-213`), pasting a `[<session>] DONE` reply unconditionally overwrites `view.reopen` with `{"title_kind": "START STEP", "label": done_label, ..., "rc": None}`. When a user opens `i(nfo)` on `START STEP` (`confirm_execution()` at `src/ui_prompt.py:573-616`), skips the step via `Copy prompt only` (`_skip_with_prompt()` -> `_enter_end_step(..., kind="NOT RUN")` at `src/ui_dialogue.py:229-237`), pastes `[<session>] DONE`, and exits TUI (`q` -> `y`), `info_state["reopen"]["title_kind"]` is `"START STEP"` instead of `"NOT RUN"`, so `confirm_execution()` (`src/ui_prompt.py:614-616`) returns `(True, note)` instead of `(False, PROMPT_ONLY_SKIP)`. Back in `run_script()` (`src/runner.py:1347-1430`), `in_place` is empty, the `if not approved and abort_reason in (PROMPT_ONLY_SKIP, PASTE_HANDOFF):` completion/auto-archive branch (`src/runner.py:1367-1371`) is bypassed, `run_script()` executes the skipped `block.sh` shell process on the completed session, and then crashes with `FileExistsError` in `_StepExecution.finish()` -> `write_private(self.out_path, ...)` because `record_prompt_only_skip()` already wrote `<step>/out`, leaving `END SESSION` unrendered and the session unarchived.
       - When a step executes in place (`START STEP` -> `i(nfo)` -> `Execute script` -> `Paste from clipboard` `[<session>] DONE` -> `q` -> `y`), overwriting `view.reopen` drops `rc` to `None`, so `_in_place_status()` (`src/ui_prompt.py:855-864`) renders `✗ Executed <session>/<step> in place (exit None).` on the closing status line even when the step exited `0` and the session completed.
       - In `run_script()` (`src/runner.py:1356, 1368`), capture `was_completed = is_session_completed(sdir)` before `confirm_execution()` (matching `cmd_info_view()` at `src/inspect_cmd.py:589, 609` and `offer_clipboard_copy()` at `src/ui_prompt.py:1123, 1156`) so `END SESSION` and `maybe_auto_archive_session(sdir)` only run when the session transitions to completed during that interaction. Add regression tests in `tests/test_inspect_cmd.py` covering both `START STEP` -> `i(nfo)` -> `Copy prompt only` -> `[<session>] DONE` and `START STEP` -> `i(nfo)` -> `Execute script` -> `[<session>] DONE`.
    2. `src/inspect_cmd.py` (`cmd_sandbox()`): handle archived sessions in `<base_dir>/archive/<session>.tar.gz` instead of corrupting active sessions or shadowing archives:
       - `cmd_sandbox()` (`src/inspect_cmd.py:756-803`) checks only `(ensure_base() / a).is_dir()` (`src/inspect_cmd.py:765`) and never inspects or unpacks `session_archive_path(base, session)`. Because `auto_archive` is enabled by default, running `run --sandbox <archived_session>` (e.g. `run --sandbox s2` to inspect `s2`'s sandbox mode) fails `(ensure_base() / "s2").is_dir()`, treats `"s2"` as `mode_arg`, resolves `_find_latest_session_dir()` to another active session `s3` (or starts a new session when none is active), and overwrites that session's `0` header with `Sandbox: s2`.
       - Running `run --sandbox nonet s2` on an archived `s\d+` session skips `restore_archived_session(base, "s2")` and calls `sdir.mkdir(...)` + `set_session_bundle_header(sdir, "Sandbox", ...)` (`src/inspect_cmd.py:798-800`), creating a stub `<base_dir>/s2/0` directory that permanently shadows `<base_dir>/archive/s2.tar.gz` (hiding all archived steps, `meta.json`, `chat.json`, and bundle contents of `s2`), while `run --sandbox nonet <archived_custom_name>` fails with a usage error. Recognize archived session names in `cmd_sandbox()` (reading or unpacking on inspection/update consistently without creating shadowing stub directories, and validating `mode_arg` tokens so unknown session names are never written as `Sandbox: <name>` into another session) and add unit tests in `tests/test_cli.py` or `tests/test_inspect_cmd.py`.
    3. `src/cli.py` (`main()`, `_dispatch_cli()`), `src/inspect_cmd.py` (`_warn_if_state_oversized()`), and `src/session_meta.py` (`restore_archived_session()`): unify `--clean` CLI dispatch and clean up archive maintenance edge cases:
       - Remove the duplicate `--clean` dispatch split between `main()` (`src/cli.py:396-403`) and `_dispatch_cli()` (`src/cli.py:518-524`), and reject `--sandbox` overrides passed with `--clean` (`run --sandbox strict --clean ...` currently strips `--sandbox strict` in `main()` and silently exits `0` in `_dispatch_cli()`, whereas `run --clean --sandbox strict ...` fails with usage error).
       - Update `_warn_if_state_oversized()` (`src/inspect_cmd.py:836-840`) so its remediation hint reflects `--clean --purge` (since `run --clean` without `--purge` only packs active sessions into `<base_dir>/archive/` and prints `Nothing to clean` when archived sessions alone exceed `max_state_mb`), and ensure `restore_archived_session()` (`src/session_meta.py:228-231`) removes `stage_root` in `finally:` (or `except BaseException:`) so interrupted unpacks never leave `.restore-<session>-*` directories behind.

---

### ✅ [DONE] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files

> - **Depends on:** `B27 -> B31 -> B32 -> B37 -> B35`
> - **Note:** 2026-12-18, Verified safe_repr short=True override, postponed annotations in src/header.py and tests, in-process CLI and build.py checks, unused import cleanup, and 27 mirrored test modules (320 tests passing)

- Bump: `PATCH`
- Bring `tests/` and `src/header.py` into full compliance with `vitalio/agents-rules:lang/python` and testing layout rules:
  - **Bounded `safe_repr` diagnostics (`tests/helpers.py`)**: override `unittest.case.safe_repr = lambda obj, short=True: unittest.util.safe_repr(obj, short=short)` in `tests/helpers.py` so failed `assertIn` / `assertNotIn` assertions truncate large buffers instead of dumping full text with `short=False`.
  - **Postponed annotations rule (`from __future__ import annotations`)**: remove unnecessary `from __future__ import annotations` from files that have no annotations (`src/header.py`, `tests/test_config.py`, `tests/test_inspect_cmd.py`, `tests/test_ui_markdown.py`, `tests/test_ui_ribbon.py`) or only Python 3.9-compatible annotations (`tests/test_agent.py`, `tests/test_bundle.py`, `tests/test_cli.py`, `tests/test_fix.py`, `tests/test_reply.py`, `tests/test_safety.py`, `tests/test_ui.py`, `tests/test_ui_dialogue.py`, `tests/test_ui_history.py`, `tests/test_ui_sections.py`), keeping it only in files whose annotations use `X | Y` or forward references.
  - **In-process CLI tests (`tests/test_cli.py`)**: replace redundant `self._run_subprocess([str(SCRIPT), "-h"])` calls in `test_help_layout_width_and_alignment`, `test_help_lists_session_inspection_flags`, and `test_done_cli_flags_and_help` with in-process `self._run(...)` (keeping a single process-boundary smoke test in `test_help_and_version`), and test `build.main(["-h"])` / `build.main(["--check"])` in-process instead of spawning `subprocess.run([sys.executable, str(ROOT / "build.py"), ...])`.
  - **Mirrored modular test files (`tests/test_*.py`)**: split oversized `tests/test_bundle.py` (2498L) and `tests/test_ui.py` (2447L) into mirrored test modules matching `src/` (`tests/test_bundle_parse.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_ui_info.py`, `tests/test_ui_prompt.py`).
- Acceptance criteria:
  - `tests/helpers.py` overrides `unittest.case.safe_repr` to default `short=True`.
  - Only files using Python 3.10+ annotation syntax (`|`) or forward references import `from __future__ import annotations`.
  - Every `src/<module>.py` (except `header.py`) has a corresponding `tests/test_<module>.py`, and no test file exceeds ~1200 lines.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

- Review (9d0f067 — changes requested):
  - Delivered & verified:
    - Bounded `unittest.case.safe_repr` override (`short=True` by default) in `tests/helpers.py` and truncation regression test `TestCli.test_safe_repr_truncates_large_containers_by_default` in `tests/test_cli.py`.
    - Removal of unnecessary `from __future__ import annotations` from the 14 `tests/test_*.py` modules that do not use `X | Y` unions or forward references (retaining it in `tests/helpers.py`, `tests/test_runner.py`, and `tests/test_ui_layout.py`).
    - In-process CLI help and `build.main(["-h"])` / `build.main(["--check"])` invocations in `tests/test_cli.py` (keeping a single process-boundary smoke test in `test_help_and_version`).
    - Mirrored test module split (`tests/test_bundle_parse.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_ui_info.py`, `tests/test_ui_prompt.py`, plus relocated suites in `tests/test_safety.py` and `tests/test_session_meta.py`), giving every non-header `src/<module>.py` a mirrored `tests/test_<module>.py` under 1200 lines with all 319 unit tests preserved.
  - To fix:
    1. `src/header.py` (`assemble_source()` in `build.py` and generated `./run`): restore `from __future__ import annotations` at the top of `src/header.py` (right after the module docstring) and rebuild `./run` (`python3 build.py && python3 build.py --check`). Although `src/header.py` has no annotations of its own (and the initial `B33` spec erroneously listed `src/header.py` alongside annotation-free test files), `src/header.py` is the single top-of-file import header concatenated ahead of all 27 other `src/*.py` modules into `./run` (`AGENTS.md`: `Single-header stdlib imports & module order`). Because `./run` contains 802 Python 3.10+ `X | Y` union annotations across `src/*.py` (starting at `./run:143` with `str | None`) and Python forbids `from __future__` imports mid-file, removing `from __future__ import annotations` from `src/header.py` stripped it from `./run`, violating the `Postponed annotations` rule on the built executable and crashing on import/startup under Python 3.9 with `TypeError: unsupported operand type(s) for |: 'type' and 'NoneType'`. Add a unit check in `tests/test_cli.py` asserting via `ast.parse` that `./run` includes `from __future__ import annotations` whenever its AST contains `ast.BitOr` (`X | Y`) annotation nodes.
    2. `tests/test_cli.py`, `tests/test_fix.py`, `tests/test_inspect_cmd.py`, `tests/test_ui_dialogue.py`, and `tests/test_ui_viewers.py`: remove unused top-level imports (`load_module` in `tests/test_cli.py`; `INSTALL_SH`, `ROOT`, `SCRIPT`, and `load_module` in `tests/test_fix.py`; `INSTALL_SH`, `ROOT`, and `load_module` in `tests/test_inspect_cmd.py`; `re` in `tests/test_ui_dialogue.py`; `json` in `tests/test_ui_viewers.py`) so all test modules have zero unused imports.

---

### ✅ [DONE] B34: Mark generated single-file run executable as -diff in .gitattributes

> - **Depends on:** `B27 -> B31 -> B32 -> B37 -> B35 -> B33`
> - **Note:** 2026-12-18, 2243d22: verified .gitattributes run -diff rule and isolated git diff/log/show unit tests

- Bump: `PATCH`
- Add `.gitattributes` at the repository root marking the generated standalone executable `run -diff` so `git diff`, `git show`, and `git log -p` omit duplicated multi-thousand-line text patches from the built artifact while preserving `--stat` summaries and explicit `git diff --text` inspection.
- Acceptance criteria:
  - `.gitattributes` marks `run -diff` so default `git log -p -1 -- run` omits the generated text patch while `git diff --text` remains available.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ✅ [DONE] B35: Split src/reply.py and tests/test_reply.py into modular block parser and reply dispatch layers

> - **Depends on:** `B27 -> B31 -> B32 -> B37`
> - **Note:** 2026-12-18, 2924d69: verified AST split of src/reply_parse.py and src/reply.py with mirrored test_reply_parse.py and test_reply.py suites

- Bump: `PATCH`
- Decompose `src/reply.py` and `tests/test_reply.py` (after `B27` removes the obsolete quote lexer) via programmatic AST slicing (`ast.parse` `node.lineno`..`node.end_lineno`) into two cohesive, single-responsibility source modules (~550-750L each) and two mirrored unit-test modules (`<= ~1000L` each):
  - **`src/reply_parse.py` (fence/heredoc matchers, two-pass block extraction & split-fence reassembly layer)**:
    - Fence, heredoc, and command-header regexes/matchers (`_match_heredoc_terminator()`, `_is_heredoc_terminator()`, `_match_closing_fence_line()`, `_strip_orphan_fences_preserving_heredocs()`, `_parse_reply_cmd_tokens()`, `_match_standard_reply_cmd_header()`, `_match_inline_reply_cmd_header()`, `_find_inner_heredoc_close()`, `_is_inner_open_fence()`, `_strip_unclosed_trailing_backticks()`, `_strip_inline_prefix_fences()`).
    - Outer heredoc boundary detection, split-payload reassembly, reasoning/prose cleaners, `extract_done_marker()`, and two-pass `extract_reply_block()` (`_count_available_delim_terminators()`, `_find_outer_heredoc_end_detailed()`, `_clean_trailing_prose()`, `_reassemble_split_payload_with_meta()`, `_find_unmatched_open_fence()`, `_clean_reply_reasoning()`, `extract_done_marker()`, `extract_reply_block()`).
  - **`src/reply.py` (protocol diagnostics, clipboard/API normalization & session CLI dispatch layer)**:
    - Prompt-injection detection and protocol violation reminders (`_detect_output_prompt_injection_warning()`, `_format_discarded_refs_range()`, `format_protocol_reminder_lines()`).
    - Clipboard validation, API tool-script normalization, session/fix-target resolution, and `cmd_run_reply()` (`_candidate_session_tiers()`, `_is_non_reply_clipboard_artifact()`, `clipboard_reply_error()`, `normalize_api_tool_script()`, `_resolve_reply_session()`, `_resolve_latest_fix_target()`, `cmd_run_reply()`).
  - **Build & mirrored test modules (`build.py`, `tests/test_reply_parse.py`, `tests/test_reply.py`)**:
    - Update `MODULE_ORDER` in `build.py` to `..., "reply_parse.py", "reply.py", ...` preserving top-down single-file assembly without `globals().get(...)` indirection.
    - Split `tests/test_reply.py` into mirrored `tests/test_reply_parse.py` and `tests/test_reply.py` grouped by domain behavior without task-ID prefixes.
- Acceptance criteria:
  - Both `src/reply_parse.py` and `src/reply.py` have a single clear architectural responsibility and stay within ~500-800 lines.
  - Both `tests/test_reply_parse.py` and `tests/test_reply.py` mirror their corresponding `src/` modules and stay under ~1000 lines.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly with zero symbol drift.

---

### ✅ [DONE] B37: Preserve unfenced --fix target in normalize_api_tool_script and strip indented bullet prefixes in inline headers

> - **Depends on:** `B27 -> B31 -> B32`
> - **Note:** 2026-12-18, 55e5ba5: verified unfenced --fix target preservation in normalize_api_tool_script and indented list-marker stripping in inline headers

- Bump: `PATCH`
- Address two minor out-of-scope edge cases spotted during the `B27` audit in `src/reply.py`:
  - **Unfenced multiline `--fix` heredocs in `normalize_api_tool_script()` (`src/reply.py:1530`)**: `REPLY_CMD_HEADER_RE.search(raw)` runs against a multiline `raw` tool script without `re.MULTILINE`, so an unfenced multiline `run --fix <session>/<target> <<'RUN_FIX'` wrapper passed via the API `script` tool argument (with `fix_target=None`) misses `has_fence_or_heredoc`, falls back to `_reassemble_split_payload_with_meta()`, and returns `kind="normal"` with `fix_target=None` instead of extracting `kind="fix"` and `fix_target="<session>/<target>"`. Check `any(REPLY_CMD_HEADER_RE.match(ln) for ln in raw.splitlines())` in `has_fence_or_heredoc`.
  - **Indented list-bullet markers in `_match_inline_reply_cmd_header()` (`src/reply.py:338-340`)**: `_strip_inline_prefix_fences()` preserves leading indentation (`.rstrip()`), so `re.fullmatch(r"[-*+]|\d+\.", inline_prefix)` clears unindented `- ` / `1. ` prefixes on inline-recovered headers but leaves a dangling `-` or `1.` line at the end of `reasoning` when the list item is indented (e.g. `  - ` or `  1. `). Match `re.fullmatch(r"\s*(?:[-*+]|\d+\.)", inline_prefix)` so leading indentation before a bare list marker is stripped cleanly.
- Acceptance criteria:
  - `normalize_api_tool_script()` preserves `kind="fix"` and `fix_target` on both fenced and unfenced multiline `run --fix <session>/<target>` heredoc wrappers.
  - Indented and unindented bare Markdown list markers (`-`, `*`, `+`, `<N>.`) before an end-of-reply inline `run` header are stripped cleanly without leaving a trailing bullet token in `reasoning`.
  - Covered by unit tests in `tests/test_reply.py`, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ✅ [DONE] B32: Remove dead legacy symbols, redundant globals() lookups, duplicate redraw code, and non-English literals across src/ and tests/

> - **Depends on:** `B27 -> B31`
> - **Note:** 2026-12-17, Verified dead symbol removal, direct function calls without globals(), redraw deduplication, API part classification reuse, and English-only literals

- Bump: `PATCH`
- Consolidates `B23`.
- Remove unused legacy definitions, redundant wrappers, dynamic `globals().get(...)` lookups, duplicated code, and remaining non-English test/comment literals across the repository:
  - **Dead top-level symbols and legacy aliases in `src/`**:
    - Remove unreferenced `HELP_COMMANDS` (`src/header.py:90`), `LOG_VIEW_ORDER` (`src/ui_sections.py:41`), `PANEL_HOTKEYS_HINT` (`src/ui_sections.py:13`), `_info_part_total()` (`src/ui_viewers.py:14`), `_prompt_yes_no_box` alias (`src/ui_prompt.py:316`), `_safety_prompt_prefix()` (`src/ui_prompt.py:457`), `_reassemble_split_payload()` wrapper (`src/reply.py:463`), `_char_display_width` alias (`src/ui.py:390`), and `_script_ext()` (`src/session_meta.py:1`), updating callers/tests to use the canonical functions directly (`prompt_yes_no_box`, `_reassemble_split_payload_with_meta`, `char_width`, `format_safety_box`).
    - Remove legacy `SectionLayout` class (`src/ui_sections.py:53`, whose `caps` dict is never mutated after `+/-` removal in `F125`/`F126`) and compute `max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR)` directly in `_run_sections()` (`src/ui_ribbon.py:725`).
    - Remove unused `lines_cnt` parameter and `"lines_str"` key from `_make_table_row()` (`src/bundle_view.py:121,137`) and stale `\S+L\s+` token from `_BOX_TAG_ITEM_RE` (`src/ui.py:514`).
  - **Canonical function calls instead of `globals().get(...)` & duplicate wrappers**:
    - Replace `globals().get(...)` indirection across `src/bundle.py`, `src/safety.py`, `src/ui.py`, `src/ui_artifacts.py`, `src/ui_info.py`, `src/ui_prompt.py`, and `src/ui_viewers.py` with direct calls (adjusting `MODULE_ORDER` in `build.py` if needed so all callees precede callers or resolve directly at call time).
    - Reuse `classify_bundle_parts_for_api()` inside `split_bundle_for_api()` (`src/agent.py:261,345`) instead of duplicating the `[system]` / `[user]` part-classification loop, and add unit test coverage for `classify_bundle_parts_for_api()` and `append_user_reply_turn()` in `tests/test_agent.py`.
    - Deduplicate the 20-line inline card redraw block in `offer_clipboard_copy()` (`src/ui_prompt.py:1168-1187`) by calling the local `_redraw_box()` helper (`src/ui_prompt.py:1106`).
  - **English-only comments, test fixtures, and archive text (`src/reply.py`, `tests/`, `TODO_ARCHIVE.md`, from `B23`)**:
    - Replace remaining non-English comments, sample headers (such as `Chat-Lang`), and sample reply prose across `src/reply.py` (`_match_heredoc_terminator()` comment), `tests/test_bundle.py`, `tests/test_reply.py`, `tests/test_ui.py`, and `TODO_ARCHIVE.md` (`F104` example line) with English text, keeping neutral Unicode tokens (`café`, `日本語`) for multi-byte UTF-8 test cases.
- Acceptance criteria:
  - Zero unused top-level symbols, `globals().get(...)` indirections, or non-English prose/language tags remain in `src/`, `tests/`, `TODO.md`, or `TODO_ARCHIVE.md`.
  - `split_bundle_for_api()` delegates part partitioning to `classify_bundle_parts_for_api()`, and both `classify_bundle_parts_for_api()` and `append_user_reply_turn()` are covered in `tests/test_agent.py`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ✅ [DONE] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and embedded run rule/doc sync

> - **Depends on:** `B27`
> - **Note:** 2026-12-17, Verified SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, retry out.ansi cleanup, Python 3.9 --fix EOL hint, and embedded rule/doc sync

- Bump: `PATCH`
- Consolidates `B24` and `B26`.
- Fix cross-component runtime defects, embedded rule clarifications, and documentation drift:
  - **Double `-> ->` prompt prefix in `_guard_completed_session()` (`src/runner.py:1525`)**: pass `"Reopen session {session}?"` (without a leading `"-> "`) to `prompt_yes_no_box()`, which already prepends `"-> "` (`src/ui_prompt.py:216`), so the terminal prompt renders `"-> Reopen session <session>? [y/N/i(nfo)]:"` instead of `"-> -> Reopen session <session>?"`.
  - **Missing `Actions` dialogue when opening `i(nfo)` from inline `SYNTAX ERROR` / `NOT RUN` cards (`src/ui_prompt.py:1146`)**: pass `dialogue="end"` whenever `not is_start_bundle` in `offer_clipboard_copy()` (matching `cmd_info_view()` in `src/inspect_cmd.py:336` and `_enter_end_step()` in `src/ui_dialogue.py:251`) so pressing `i` on `SYNTAX ERROR` or `NOT RUN` inline cards exposes `Copy to clipboard`, `Copy prompt only`, and `Paste from clipboard` on the `Step #: Output` card instead of `(no actions for this card)`.
  - **Stale `out.ansi` on `run --retry` (`src/runner.py:1762`)**: unlink `step_dir / STEP_OUT_ANSI_FILE` alongside `out`, `out.orig`, `meta.json`, `error`, and `aborted` in `cmd_retry()`.
  - **Python 3.9 `EOL` syntax error detection in `--fix` hint helper (`src/fix.py`, from `B24`)**: update `_fix_syntax_context()` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, and add a unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`).
  - **Bounded single-step batching vs. multi-step splitting in `CRITICAL #1` (`agents/run.md`, `agents/run-api.md`)**: update item `1.` in both `agents/run.md` (`ONE BLOCK PER MESSAGE, ALWAYS AT THE VERY END`) and `agents/run-api.md` (`ONE {{cmd:run}} CALL PER TURN`) (`<= 80` cols) so batching related reads, edits, and checks into one block/call per turn is explicitly bounded by single-turn output budget — when an edit or generated payload is large or spans many files/hunks (roughly `> 150-200` script lines), split mutations across sequential `<session>/<step>` turns rather than emitting an oversized script that risks mid-block or mid-argument output token truncation — and cover the updated embedded rules in `tests/test_bundle.py` and `tests/test_agent.py`.
  - **Clarify persistent terminal availability after `[<session>] DONE` (`agents/run.md`, `agents/run-api.md`, from `B26`)**: update the `Session completion ([<session>] DONE)` bullet in both `agents/run.md` and `agents/run-api.md` (`<= 80` cols) to state that `[<session>] DONE` only concludes the current autonomous step chain, while the `{{cmd:run}}` block/tool protocol stays active across follow-up user turns (continuing sequentially from `<session>/<last_step + 1>` with `fix_target` unset), and update contract assertions in `tests/test_bundle.py` and `tests/test_agent.py`.
  - **Documentation & ADR sync (`README.md`, `docs/adr/0003-in-place-fullscreen-execution.md`)**:
    - Update `README.md` (`Boundary markers & hierarchical Parts table`) to remove the dropped `LINES` column from the `Parts` table description (`%`, `CHARS`, `~TOKENS`, `KIND`, `SOURCE`) and clarify that top/bottom `100.0%` `[total]` rows bracket `--bundle-plan` and inline `START SESSION` tables (`totals=False` in fullscreen `Step 0`).
    - Update `docs/adr/0003-in-place-fullscreen-execution.md` (`Decision` and `Rejected alternatives`) to match `AGENTS.md`, `README.md`, and `_execute_in_place()` (`src/runner.py:1395`), where scripts edited inside the fullscreen view are re-validated with `bash -n` and executed in place.
- Acceptance criteria:
  - `_guard_completed_session()` renders a single `-> Reopen session <session>? [y/N/i(nfo)]:` prompt.
  - Opening `i(nfo)` from inline `SYNTAX ERROR` and `NOT RUN` cards binds `dialogue="end"` on the head `Output` card.
  - `cmd_retry()` removes stale `out.ansi` files before re-running.
  - `_fix_syntax_context()` emits the `RUN_FIX` heredoc escaping hint on Python 3.9 `"EOL"` syntax errors.
  - `agents/run.md` and `agents/run-api.md` (`<= 80` cols per line after `# Description:`) specify both bounded per-turn batching vs. sequential-step splitting on large scripts (`CRITICAL #1`) and persistent post-`DONE` terminal availability, covered by `tests/test_bundle.py` and `tests/test_agent.py`.
  - `README.md` and `docs/adr/0003-in-place-fullscreen-execution.md` match current protocol and execution behavior.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ✅ [DONE] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples

> - **Note:** 2026-12-17, verified: two-pass end-of-reply inline block fallback, Pass 1 column-0/DONE precedence, and removal of prose/shell quote lexer

- Bump: `PATCH`
- Simplify `B27` in `src/reply.py` and `tests/test_reply.py` to a clean, two-pass end-of-reply fallback for inline-prefixed `run` blocks, removing the ~1550-line multi-language prose/shell quote-and-apostrophe lexer introduced in `aad81f1..74bd450` so standard column-0 blocks never run prose heuristics:
  - **Pass 1 — Standard column-0 blocks and standalone `DONE` marker take strict precedence**:
    - Scan `lines` first using only standard column-0 headers (`_match_standard_reply_cmd_header()`, keeping `_STD_RUN_CMD_PREFIX` so single-word prose prefixes like `Now run ...` or `Never run ...` do not match as column-0 headers while interpreter/path wrappers like `python3 run ...`, `bash run ...`, `sh run ...`, `env run ...`, and `./run ...` continue to match).
    - Skip `#` comment lines and non-`RUN_*` inner shell heredocs (`<<'PY'`, `<<'EOF'`, etc. via `_find_inner_heredoc_close()`) when locating outer `RUN_BLOCK` / `RUN_FIX` terminators (`_find_outer_heredoc_end_detailed()`), split-fence terminators (`_reassemble_split_payload_with_meta()`, filtering outer terminator checks to `(delim,)` when `delim in ("RUN_BLOCK", "RUN_FIX")`), and `next_hdr_idx` / closing fences in `extract_reply_block()`, keeping standard column-0 nested block tracking intact without quote/apostrophe lexing.
    - If Pass 1 finds at least one non-empty standard column-0 block, or if `extract_done_marker()` matches a standalone `[<session>] DONE` line at the end of the reply, skip inline-prefix recovery altogether (still counting any hallucinated inline-prefixed block *after* a chosen column-0 block in `ignored_trailing_blocks` / `ignored_trailing_refs`).
  - **Pass 2 — Strict end-of-reply inline-prefixed fallback (only when Pass 1 finds no standard block and no `DONE` marker)**:
    - Match candidate inline-prefixed headers (`_match_inline_reply_cmd_header()`) on non-`#`-comment lines ending with balanced heredoc delimiter quoting (`HEREDOC_RUN_TAIL_RE`) and valid `run <session>/<step>` / `run --fix <session>/<target>` tokens, rejecting single-line closed backtick spans (e.g. `` `run s1/1 <<'RUN_BLOCK'` ``) and single-line quoted command mentions (e.g. `'run s141/1 <<RUN_BLOCK'`, `"run s141/1 <<RUN_BLOCK"`, or an unclosed quote before `run` paired with a quoted heredoc delimiter such as `Avoid 'inline run s141/1 <<'RUN_BLOCK'`, treating simple ASCII word-internal contractions `(?<=[A-Za-z])'(?=[A-Za-z])` as apostrophes on that header line).
    - Require an explicit matching closing terminator line for `delim` (`RUN_BLOCK` / `RUN_FIX`, optionally with a trailing inline backtick or glued closing Markdown fence) at the end of the reply (only blank lines and/or a closing Markdown fence line may follow that terminator, so mid-reply prose mentions followed by explanatory paragraphs are never executed).
    - Pair that end-of-reply terminator with the **last** matching inline-prefixed header for `delim` above it (outside `#` comments and non-`RUN_*` inner shell heredocs `<<'PY'` / `<<'EOF'`), so any earlier unterminated inline mention in preceding prose remains part of `reasoning` rather than swallowing the final block.
    - Move leading prose before `run` (stripped of any trailing opener backtick, inline opening fence token, or unmatched enclosing opening fence line via `_clean_reply_reasoning()`) into `reasoning`, strip any trailing inline backtick or glued fence from the terminator, and mark `repaired=True` so `format_protocol_reminder_lines()` emits the column-0 triple-backtick reminder.
  - **Remove obsolete quote/apostrophe/compound-shell lexer & prune brittle lexer tests**:
    - Delete `_has_valid_angle_placeholders()`, `_is_apostrophe_post_boundary()`, `_is_backtick_span_possessive()`, `_is_prose_apostrophe()`, `_scan_inline_prefix_quotes_and_code_spans()`, `_has_unclosed_quote_span()`, `_is_prose_quote_open_boundary()`, `_is_fenced_run_open()`, `_make_posix_line_balancer()`, `_posix_line_quotes_balanced()`, `_is_unclosed_shell_triple_quote()`, `_line_prefix_has_quoted_delim_or_header()`, `_record_multiline_quote_close()`, `_compute_shell_quote_closes()`, `_is_quoted_literal_terminator()`, `_inline_hdr_has_direct_terminator()`, `_strip_shell_line_comment()`, `_classify_shell_compound_step()`, `_shell_compound_straddles()`, `_inline_header_swallows_later_block()`, and `_infer_headerless_payload_delim()` from `src/reply.py`.
    - Replace the sprawling quote-lexer regression methods in `tests/test_reply.py` with focused unit tests covering the simplified two-pass contract.
- Acceptance criteria:
  - Standard column-0 `run` blocks (including multiline single-quoted shell arguments, `python3 -c '''...'''` scripts, and `<<'PY'` inner heredocs) and replies ending with `[<session>] DONE` take precedence over any inline `run` mentions in preceding prose and execute without prose/quote-lexer heuristics or mid-script truncation.
  - When no standard column-0 block or `DONE` marker is present, an end-of-reply inline-prefixed `run <session>/<step> <<'RUN_BLOCK'` or `run --fix <session>/<target> <<'RUN_FIX'` block closed by `RUN_BLOCK` / `RUN_FIX` (optionally with trailing backtick or closing fence) is recovered with `repaired=True`, clean `reasoning` (without leaked opening fence tokens), and the column-0 formatting reminder.
  - Single-line closed backtick examples, quoted inline prose mentions, and mid-reply inline mentions without an end-of-reply terminator are rejected (`ok=False`).
  - `src/reply.py` drops the ~1550-line prose/shell quote lexer, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ❌ [CANCELED] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step)

> - **Depends on:** `F93`, `F101 -> F102 -> B20`, `L1 -> F104`, `B17`, `F128`, `B27 -> B31 -> B32 -> B33`
> - **Note:** 2026-12-16, Superseded by standalone external terminal LLM agent client driving run over D9 --json contract

- Bump: `MINOR`
- Implement the step proposal state machine (`outcome: "proposed"`), `[<session>] DONE` model completion handling vs strict `awaiting_reply` handling, session continuation (`--continue`), safe autopilot, and supervisor-session CLI in `src/agent.py`, `src/runner.py`, `src/cli.py`, and `docs/adr/0001-built-in-api-agent-mode.md`:
  - Normalize tool-call `run(script, fix_target?)` (`reply_transport="api_tool"`) and plain-text fallback replies (`reply_transport="text"`) via `extract_reply_block()` (stripping accidental fence/heredoc wrappers, passing the transport mode to step execution so `api_tool` steps only emit the API wrapper reminder if `script` was wrapped in fences/heredocs while plain-text fallback uses the text-block reminder from `F104`, and converting misplaced shell scripts in `fix_target` to sequential steps).
  - When the model returns plain prose without a `run` tool call or runnable block:
    - If the reply ends with the session completion marker `[<session>] DONE` (from `F128`), record the turn as model-completed (`set_session_completed(sdir, note=...)`), save the completion report, and inform the user that the model has finished its work in `<session>` without spawning a dummy bash step.
    - Otherwise (no `run` block/tool call and no `[<session>] DONE` marker), record `outcome: "awaiting_reply"` rather than auto-closing the session via heuristics.
  - Persist all valid candidate steps under `<session>/<step>/` (`block.sh` or `fix.py`, `plan.md` reasoning, and `meta.json` with `"outcome": "proposed"`, keeping declined `aborted` / `not-run` steps materialized on disk so filesystem artifacts stay 1:1 synchronized with `tool_use` / `tool_result` turns in `<session>/chat.json`).
  - Add `run --continue [session]` (keeping `-c` exclusively for `--clipboard`) to resume an open API session directly from `<session>/chat.json` (opening `START STEP` if a step is `proposed`, sending pending `<step>/out` `tool_result` if completed but unsent, or prompting on `awaiting_reply` / completed state).
  - Add `run --step <target_session> --propose | --approve [--propose] | --reject "<reason>" [--propose] | --reply "<message>" [--propose] | --autopilot` (and `--profile <name>` / `-P`, `--autopilot` CLI flags) allowing a supervisor session (`IN_RUN_BLOCK=1`, when `<target_session>` is a distinct worker session initialized outside `IN_RUN_BLOCK=1`) or external orchestrator to inspect, approve, reject, reply to, or autopilot a worker session (surfacing `awaiting_reply` distinctly from `[<session>] DONE` `completed`).
  - Implement safe autopilot pausing automatically whenever `src/safety.py` reports risk findings, `RUN_BLOCK_APPROVE_CMD` prompts/rejects, the model enters `awaiting_reply`, the model reports `[<session>] DONE`, or `max_steps` / consecutive failure limits are reached.
  - Add unit tests in `tests/test_agent.py` and `tests/test_runner.py` covering `proposed`, `[<session>] DONE` completion, and `awaiting_reply` lifecycle, 1:1 `chat.json` step materialization, `--continue`, supervisor `--step` commands, active-session guards, and safe autopilot pause triggers.

---

### ❌ [CANCELED] F134: Color-grade bold token counts in inline Stats rows, add fullscreen panel padding, and adopt muted green TUI palette

> - **Depends on:** `F126`, `F131`, `B27 -> B31 -> B32 -> B33`
> - **Note:** 2026-12-16, Superseded by standalone external fullscreen TUI client; built-in i(nfo) stays frozen as lightweight inspector

- Bump: `MINOR`
- Update inline card `Stats:` token styling (`src/ui.py`), fullscreen TUI panel vertical content padding and active header badge styling (`src/ui_layout.py`, `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_pager.py`, `docs/adr/0004-two-card-tui-layout.md`), and the fullscreen TUI color palette (`src/ui_layout.py`, `src/ui_sections.py`):
  - **Inline card `Stats:` bold color-graded token span (`src/ui.py`)**:
    - Keep the `Stats:` header key dim/gray (`_KEY_COLOR = "\x1b[2m"`) and render all non-token segments of the `Stats:` value (`<N> chars`, `<duration>`, `(<N> parts)`, `(edited)`, and ` · ` separators) in normal unbolded default foreground text across all inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `SYNTAX ERROR`, `NOT RUN`).
    - Remove whole-row bolding of `Stats:` above `LARGE_OUTPUT_WARN_BYTES` (`_bold_stats_header_lines()` from `F131`), keeping `LARGE_OUTPUT_WARN_BYTES = 100_000` solely for outbound large-output copy/send warnings and confirmations.
    - Render only the token span (`~<lo>–<hi> tokens` or `~<n> tokens`) always bold and color-graded by the upper token estimate (`hi`):
      - `<= 10_000` tokens: bold green (`\x1b[1;32m`);
      - `10_001 .. 30_000` tokens: bold yellow (`\x1b[1;33m`);
      - `> 30_000` tokens: bold red (`\x1b[1;31m`).
    - Handle wrapped `Stats:` continuation lines (`_colorize_kv_lines()` and `_wrap_box_line()`) when `~... tokens` wraps across lines on narrow cards (`MAX_CARD_COLS = 70` or narrower terminals) so bold+color SGR applies strictly to the token span without bleeding into surrounding fields or dropping across wraps.
  - **Fullscreen TUI vertical content padding inside panels & distinct header badge fill (`src/ui_layout.py`, `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_pager.py`, `docs/adr/0004-two-card-tui-layout.md`)**:
    - Add `1` blank top padding row and `1` blank bottom padding row inside every non-collapsed card panel (`height > 0`: `Bundle`, `Reasoning`, `Script`, `Result`, `Log`, `Prompt`, `Actions`) in `render_card()` / `_card_section()` / `ribbon_panel_rows()` so panel content and `a(ctions)` pill buttons do not stick directly to horizontal divider rules (`╭─ ... ─╮`, `├─ ... ─┤`) or the card bottom border (`╰───╯`):
      - Keep collapsed panels (`height == 0`) at `0` body rows (single divider rule only).
      - Include the `+2` vertical padding rows in each non-collapsed panel's wanted row budget (including `Actions`: `len(actions) + 2`), degrading padding gracefully when terminal height squeezes a panel below `3` rows (`height == 2`: `1` top padding row + `1` content row; `height == 1`: `1` content row with `0` padding) so content is never hidden before padding collapses.
      - Size `state.heights[name]`, scroll clamping (`_follow_row`), and the right-aligned scroll range indicator (`1-N/M` in `_card_section`) strictly to visible content rows (`content_h`, excluding blank padding rows).
      - Maintain matching `1`-row top and bottom content padding in `F` full-screen panel zoom (`render_panel` / `_compose_pager_frame`) and `box_rows()`.
    - Keep the active panel title in `_card_rule()` (`├─ a(ctions) ───┤`) highlighted with a background fill badge, using a dedicated `"header"` badge fill in `THEME_PALETTE` distinct from the focused selected button fill (`bg="accent"` in `action_pill_rows()`): deeper muted forest-green fill (`bg="header"`, bold light `fg="text"`) on the active panel header badge versus lighter sage-accent fill (`bg="accent"`, bold `fg="dark"`) on the selected interactive action button.
  - **Muted sage/forest green fullscreen TUI palette (`src/ui_layout.py`, `src/ui_sections.py`)**:
    - Replace the neon `#00d75f` `(0, 215, 95)` (`ansi 92`) accent and cold blue-slate `muted`/`text` tones in `THEME_PALETTE` with an eye-friendly, desaturated sage/forest green theme across TrueColor (`24`-bit), `256`-color, and `16`-color terminals:
      - `accent`: muted sage green (around `(120, 173, 133)` / `#78ad85`, `256`-color `108`, `16`-color `32` instead of bright neon `92`);
      - `header` (active panel title badge background) and calmer active frame borders so full-height card frames and active panel badges remain comfortable on the eyes without neon glare;
      - `muted` (warm sage-gray around `(98, 112, 102)`) and `text` (soft warm off-white around `(204, 212, 206)`);
      - Harmonized muted semantic colors for `ok` (soft sage green), `warn` (warm sand/amber), and `err` (muted terracotta/coral), plus accurate dark `256`-color indices (`234..238` / dark sage) for `dark`, `pill`, `row`, `header`, and `footer` surfaces instead of quantizing dark RGB surfaces to mid-gray `59` (`#5f5f5f`);
      - Replace legacy bright cyan `_BORDER_COLOR` (`\x1b[96m`) in `section_rule()` and `_column_sep()` (`src/ui_sections.py`) with `THEME_PALETTE` `accent` / `muted` styling so `F`-zoomed views share the same muted green palette.
- Acceptance criteria:
  - Inline card `Stats:` rows across all card kinds keep `Stats:` dim gray, non-token fields normal default text (even when output exceeds `100 KB`), and the `~... tokens` span always bold with green (`<= 10k`), yellow (`10k..30k`), and red (`> 30k`) grading (including across wrapped lines).
  - Non-collapsed fullscreen card panels (including `a(ctions)`) and `F`-zoomed panels render `1` top and `1` bottom blank padding row around content (degrading cleanly below `3` rows, keeping collapsed panels at `0` rows, and preserving exact scroll/range math).
  - Active panel headers keep a filled background badge (`header`) visually distinct from the focused selected button fill (`accent`), and the fullscreen TUI uses a cohesive muted sage/forest green palette across TrueColor, `256`-color, and `16`-color modes without legacy cyan dividers.
  - Unit tests in `tests/test_ui.py`, `tests/test_ui_layout.py`, `tests/test_ui_ribbon.py`, and `tests/test_ui_sections.py` and `docs/adr/0004-two-card-tui-layout.md` are updated and pass cleanly with `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### ❌ [CANCELED] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support

> - **Depends on:** `F126 -> F134`, `B27 -> B31 -> B32 -> B33 -> F134`
> - **Note:** 2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract

- Bump: `MINOR`
- Enhance the multi-card fullscreen TUI (`src/ui_ribbon.py`, `src/ui_editor.py`, `src/ui_artifacts.py`, `src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `docs/adr/0002-inline-editor-and-editor-handoff.md`, `docs/adr/0004-two-card-tui-layout.md`) with direct in-panel `Prompt` editing, universal external editor handoff (`e`) with original artifact comparison, and `mc`-style SGR mouse support (cursor-targeted wheel scrolling and in-panel drag text selection):
  - **Direct in-panel `p(rompt)` editing with strict modal key isolation**:
    - Focusing `p(rompt)` in `Step 0` or `Step #: Output` enters text-editing mode with the text cursor directly inside the `Prompt` panel in place (across normal, `f` full-card, and `F` full-screen modes) without switching to a separate screen.
    - While editing inside `p(rompt)`, disable all single-key navigation and panel hotkeys (`1..K`, `Tab`, `[`/`]`, `f`/`F`, `L`, `b`/`r`/`s`/`l`/`a`, `q`) so all printable keys and cursor movement keys operate exclusively on the prompt text buffer; only `Esc` (auto-save `<step>/prompt.md` or `<session>/0` prompt section and return focus to `a(ctions)` in navigation mode) and `Ctrl+E` (hand off to external `$EDITOR`) act as control shortcuts, shown in the bottom bar while `Prompt` is focused.
  - **External editor (`e`) for all panels (Read-Write with `Orig` tab vs Read-Only temp file)**:
    - Pressing `e` in navigation mode (or `Ctrl+E` inside `Prompt`) opens the focused panel's content in the external editor via `_ExternalEditorScreen`:
      - **Editable panels (`Prompt`, `Script`, `Result` `<step>/out`, `Bundle` `<session>/0`)**: create the `*.orig` backup (`block.orig.sh`, `fix.orig.py`, `out.orig`, `0.orig`) before the first mutation so users can edit scripts or trim oversized `<step>/out` results before copying/sending to the model. When an artifact differs from its `*.orig` backup, mark `(edited)` in the card/panel header, refresh part tables and token/byte metrics, and expose an `Orig` tab in `l(og)` to inspect the original unmodified content.
      - **Read-only panels (`Reasoning`, `Log` part slices)**: stage content to a temporary read-only file (`0400`) so external editor saves do not mutate session artifacts.
  - **SGR mouse tracking (`?1002h` + `?1006h`), cursor-targeted wheel scrolling, & panel-scoped drag text selection**:
    - Enable button-event SGR mouse tracking (`\033[?1002h\033[?1006h` alongside `?1007h` fallback) in the fullscreen TUI and disable/restore it cleanly in `_ExternalEditorScreen` (`Shift+mouse` remains available for terminal-level fallback).
    - **Cursor-targeted mouse wheel scrolling**: route mouse wheel up/down events at `(col, row)` strictly to scroll the panel directly under the mouse cursor, regardless of which card or panel currently holds keyboard focus.
    - **Panel-scoped mouse drag text selection**:
      - Pressing and dragging the left mouse button inside any content panel (`Reasoning`, `Bundle`, `Script`, `Result`, `Log`, `Prompt`) selects text strictly clamped to that panel's content rectangle `(x_min..x_max, y_min..y_max)` (never spanning across card borders `│` or adjacent side-by-side cards/panels), auto-scrolling the panel when dragging at its top or bottom edge and highlighting the selected lines/columns in the panel.
      - Releasing the left mouse button at the end of a drag automatically copies the clean selected text from that panel (stripped of ANSI codes and box borders) to the system clipboard (with OSC 52 fallback) and shows an ephemeral toast notification (`✓ Copied selection (<N> chars)`) on the right side of the `Bottom Bar`; a single click or `Esc` clears the active selection highlight.
    - **Click actions (press + release without drag)**:
      - Activate the clicked card and focus the clicked panel (or expand/collapse a panel header in `f` mode).
      - Select a clicked row in `bundle`/`script`/`result` (switching `l(og)` to `Part`), click tab labels in the `l(og)` header (`Term`/`Script`/`Bundle`, `Part`, `Raw`, `Orig`) to switch `l(og)` tabs directly, or position the text cursor inside `Prompt`.
      - Click pill buttons in `a(ctions)` to trigger the action directly (opening the modal bottom-bar confirmation for `Execute script`, `Send to model`, `Stop execution`, or `>100KB` copy/send).
      - Click the `[ Yes ]` / `[ No ]` confirmation buttons directly inside the modal `Bottom Bar` to confirm or cancel the pending action with the mouse.
- Add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui_editor.py`, `tests/test_ui_artifacts.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py`.

---

### ❌ [CANCELED] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats

> - **Depends on:** `F103`, `F126 -> F127`
> - **Note:** 2026-12-16, Superseded by standalone external LLM agent and fullscreen TUI clients over D9 --json contract

- Bump: `MINOR`
- Connect the built-in API agent loop (`F103`) and token/cache telemetry to the multi-card fullscreen TUI ribbon (`F126`, `F127`) and inline cards (`src/ui.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_dialogue.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **Global `Clipboard` / `API` mode & model profile switcher in TUI**:
    - Provide an in-TUI mode/profile switcher to toggle between `Clipboard` mode and `API` mode and select the active model profile for the session (displaying the active profile in the right service area of the top `Session Panel`).
  - **API send (`Send to model` / `Send prompt only` alongside `Copy to clipboard` / `Copy prompt only`) & live streaming into a new `Step #: Input` card**:
    - When `API` mode (or a model profile) is active, present `Send to model` and `Send prompt only` (sending `[<session>/<step>] Output omitted (<size>); see user prompt below.` + `<step>/prompt.md`, or `[<session>/<step>] NOT RUN: skipped by user; see prompt below.` + `<step>/prompt.md`) in the `a(ctions)` panel of `Step 0` and `Step #: Output` cards alongside `Copy to clipboard` and `Paste from clipboard` (and `Send to model (<profile>)? [Y/n/a(uto)/c(opy)]` in inline cards).
    - Require a modal `Bottom Bar` confirmation (confirmable via keyboard `y`/`Enter` or mouse click on `[ Yes ]` in the bottom bar, including the 100 KB large-output warning when applicable) before dispatching `Send to model` / `Send prompt only`.
    - Upon confirmation, append the new `Step #+1: Input` card to the ribbon, shift the ribbon to make it active, show live request/streaming progress in the `Bottom Bar`, and stream incoming model reasoning and thinking live into the `r(easoning)` and `l(og)` (`Thinking`) panels of the new `Step #+1: Input` card, transitioning its `a(ctions)` panel to `Execute script` once the tool call / runnable block arrives.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), `s(cript)` and `l(og)` auto-collapse in `Step #+1: Input` so `r(easoning)` fills the card, and the paired `Step #+1: Output` card auto-collapses `r(esult)` and `l(og)` so `p(rompt)` fills the card above `a(ctions)` for writing and sending the user's reply.
  - **Provider token & cache telemetry in the top `Session Panel`**:
    - Display exact provider token usage (`input / output / cached` tokens), cache hit percentage, and remaining Anthropic cache TTL in the numeric `context:` summary on the right side of the top `Session Panel` and on inline `END STEP` / `END SESSION` cards while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui.py`, `tests/test_ui_sections.py`, and `tests/test_cli.py`.

---

### ❌ [CANCELED] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon

> - **Depends on:** `F126 -> F127`
> - **Note:** 2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract

- Bump: `MINOR`
- Add a persistent, session-wide interactive `Terminal` card that embeds directly into the fullscreen TUI card ribbon (`src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `src/ui_editor.py`, `docs/adr/0004-two-card-tui-layout.md`):
  - **Single session-wide `Terminal` instance & 3 ribbon states (`off-ribbon`, `on-ribbon off-screen`, `on-ribbon on-screen`)**:
    - Maintain one shared terminal instance per fullscreen TUI session (preserving its shell process / working directory, scrollback history, and any running command across the entire session whether the card is visible or hidden).
    - **State 1 (`off-ribbon`)**: initially not in the card ribbon. Pressing `t` in navigation mode inserts the `Terminal` card into the ribbon adjacent to the currently active card $A$ so that when $K \ge 2$ both card $A$ and the `Terminal` card remain visible on screen (or when $K = 1$, shifts the 1-card viewport to `Terminal` right next to $A$) and immediately focuses the `Terminal` card.
    - **State 2 (`on-ribbon off-screen`)**: scrolling the ribbon (`[` / `]`, `{` / `}`) moves the `Terminal` card along the ribbon by the same rules as step cards; when scrolled off screen, the terminal continues running in the background. The user can either scroll the ribbon back to it or press `t` in navigation mode to re-embed (move) the `Terminal` card next to the currently visible active card $A$ and focus it.
    - **State 3 (`on-ribbon on-screen`)**: while the `Terminal` card is visible anywhere on screen (whether focused or unfocused in a neighboring slot), pressing `t` in navigation mode removes the `Terminal` card from the ribbon (returning it to State 1 while keeping its session state alive in the background).
    - Clicking anywhere inside the `Terminal` card with the mouse (or pressing its slot key `1..K` / `Tab`) activates the `Terminal` card.
  - **Unified single-pane terminal card UI (no split `log` / `command` sub-panels) & modal input isolation**:
    - Render the `Terminal` card (`Terminal · <workdir>`) as a single full-height terminal viewport spanning the entire card interior from top border to bottom border (no internal `log` vs `command` divider), with the shell prompt and cursor inline in the output stream just like a normal terminal.
    - When the `Terminal` card is active in input mode, route keys directly to the terminal session (command input, `Enter`, `Backspace`, `Up`/`Down` history, `Ctrl+C` interrupt, `Ctrl+L` clear) while disabling TUI single-key navigation hotkeys (`1..K`, `[`/`]`, `t`, `f`/`F`, `q`).
    - Pressing `Esc` exits terminal input mode into TUI card navigation mode (allowing `t` to hide the terminal card, `F` to zoom the terminal card full-screen, `1..K` / `Tab` to switch cards, or `[`/`]` to scroll the ribbon); pressing `Enter` or `i` or clicking inside the `Terminal` card re-enters terminal input mode.
    - Support cursor-targeted mouse wheel scrollback and panel-scoped mouse drag text selection (with automatic clipboard copy) inside the `Terminal` card.
- Add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py` covering the 3 ribbon states of the `Terminal` card (`off-ribbon`, `on-ribbon off-screen`, `on-ribbon on-screen`), `t` toggle/re-embed behavior across $K=1$ and $K \ge 2$, mouse activation, and modal input isolation.

---

### ❌ [CANCELED] D12: Design mc-style fullscreen session catalog and session browser

> - **Depends on:** `F127`, `F123`, `F129`
> - **Note:** 2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract

- Design an interactive Midnight Commander-style fullscreen session catalog (`run -i` / `run --list` interactive mode in `src/inspect_cmd.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_layout.py`) for browsing active and archived (`F123`) sessions:
  - Two-panel session browser layout: filterable/sortable session list table on the left (session ID, date, workdir, role, task/title, step count, status/completed badge, total tokens/size) and live session preview / step list on the right.
  - Seamless drill-down: pressing `Enter` on any session opens its full-screen Card Ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) to inspect history or resume/continue execution from any step, and returning from the session ribbon goes back to the session catalog.
  - Management actions in the catalog: archive/unarchive, clean/delete with bottom-bar modal confirmation, search/filter (`/`), and sort by recency/size/project.

---

### ❌ [CANCELED] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE

> - **Depends on:** `B23 -> B27 -> B24`
> - **Note:** 2026-12-15, Consolidated into B31

- Bump: `PATCH`
- Update the `Session completion ([<session>] DONE)` section in both `agents/run.md` and `agents/run-api.md` (injected into `./run` via `build.py`) so models do not treat `[<session>] DONE` as disabling terminal access for subsequent user turns in the same conversation:
  - Clarify that `[<session>] DONE` only concludes the current autonomous chain of steps (omitting a `{{cmd:run}}` block/tool call in that final reply).
  - Explicitly state that the `{{cmd:run}}` block/tool protocol remains active across all follow-up user messages in the chat: if a later user message requires shell/file actions and does not include a fresh `Next-Block:` header, continue sequential step numbering from `<session>/<last_step + 1>` (leaving `fix_target` unset for normal sequential steps in API mode).
- Acceptance criteria:
  - `agents/run.md` and `agents/run-api.md` stay aligned (`<= 80` columns) and clearly distinguish ending the current step chain via `[<session>] DONE` from persistent terminal block availability across follow-up turns.
  - Update contract tests in `tests/test_bundle.py` and `tests/test_agent.py` to verify the follow-up terminal availability rule after `[<session>] DONE` while preserving the ``- Session completion (`[<session>] DONE`):`` prefix.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ❌ [CANCELED] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper

> - **Depends on:** `B23 -> B27`
> - **Note:** 2026-12-15, Consolidated into B31

- Bump: `PATCH`
- Update `_fix_syntax_context()` in `src/fix.py` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, so the `RUN_FIX` heredoc escaping hint is emitted consistently across Python 3.9 and 3.10+.
- Acceptance criteria:
  - `_fix_syntax_context()` emits the `Hint: the RUN_FIX heredoc passes text literally...` line when `SyntaxError.msg` contains `"EOL"` (Python 3.9) as well as `"unterminated"` (Python 3.10+).
  - Add an explicit unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`) verifying `_fix_syntax_context()` hint detection across both Python 3.9 and 3.10+ syntax error messages.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### ❌ [CANCELED] B23: Replace remaining non-English text and language tags in code, tests, and archive

> - **Note:** 2026-12-15, Consolidated into B32

- Bump: `PATCH`
- Replace all remaining non-English text, comments, test fixtures, and non-English language tags across `src/reply.py` (comment on `_match_heredoc_terminator()`), `tests/test_bundle.py`, `tests/test_reply.py`, `tests/test_ui.py`, and the `F104` example line in `TODO_ARCHIVE.md`:
  - Rewrite non-English comments, sample headers (such as `Chat-Lang`), and sample reply prose to English.
  - Keep multi-byte UTF-8 test cases using short neutral Unicode tokens (for example `café` or `日本語`) rather than non-English prose.
  - Rebuild `run` via `python3 build.py && python3 build.py --check`.
- Acceptance criteria:
  - No non-English prose or non-English language tags remain in `src/`, `run`, `tests/`, `README.md`, `docs/`, `agents/`, `AGENTS.md`, `TODO.md`, or `TODO_ARCHIVE.md`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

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
