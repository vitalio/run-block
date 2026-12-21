### 🎯 [NEXT] B41: Fix macOS CI test failures (TMPDIR paths, Bash 3.2 cmdsub comments) and HTTPError cleanup

> - **Note:** changes requested: 3 tests still fail when symlinked TMPDIR resolves to >= 84 chars (src/bundle.py, tests/test_bundle_view.py, tests/test_ui.py, tests/test_ui_prompt.py)

- Bump: `PATCH`
- Resolve all 9 `macos-latest` unit test failures plus the Python 3.15 `HTTPError` `ResourceWarning`:
  1. **Canonical resolved `self.tmp` (`tests/helpers.py`)**: resolve `self.tmp = Path(tempfile.mkdtemp(prefix="rb_test_")).resolve()` in `RunBlockTestCase.setUp()` (`tests/helpers.py:106`) so `self.tmp` matches canonical `.resolve()` paths produced by `format_start_bundle()` (`src/bundle.py:30`) and `analyze_script()` on macOS (`/var` -> `/private/var`), fixing `test_headerless_body_fragments_and_session_loader_fallbacks_ignore_embedded_session_decoys` (`tests/test_bundle_plan.py:534`) and `test_info_plan_section_disambiguates_function_bodies_and_python_subitems` (`tests/test_ui_info.py:500`).
  2. **Wrapped inline closing status & clamped 80-col fullscreen toast assertions (`tests/test_bundle.py`, `tests/test_runner.py`, `tests/test_ui_prompt.py`)**: `_format_closing_status()` (`src/ui_prompt.py:208-213`) wraps `✓ Copied <path>[ + prompt.md] to clipboard.` across multiple `│ ...` rows at `card_cols(cols) - 2` (`68` columns), and `footer_line()` (`src/ui_layout.py:434-440`) clamps fullscreen toasts via `layout_fit()` to terminal `width` (`80` columns in `test_ui_prompt.py:464`). Update the assertions in `tests/test_bundle.py:239`, `tests/test_runner.py:140`, and `tests/test_ui_prompt.py:473, 932, 936, 1058` so inline card status checks unwrap `│ `-prefixed continuation rows and the `80`-column fullscreen toast check accounts for `layout_fit()` truncation on long `TMPDIR` paths.
  3. **2-row `Workdir:` wrapping vs `> 2`-row truncation in `START STEP` (`tests/test_ui.py`)**: in `test_visual_hierarchy_border_colors_and_block_plan_highlights` (`tests/test_ui.py:221-249`), size `other_dir` relative to `len(str(self.tmp))` so `"Workdir: <path>"` spans strictly 2 wrapped card rows (`70..120` display columns regardless of `TMPDIR` length) without hitting the `len(parts) > 2` `…` truncation in `_build_session_kv_lines()` (`src/ui.py`), and add a separate assertion covering `> 2`-row `Workdir:` truncation with `…`.
  4. **macOS `/bin/bash` 3.2 command-substitution `#` comment compatibility (`tests/test_safety.py`)**: in `test_double_quoted_cmdsub_case_backticks_and_comments` (`tests/test_safety.py:1189-1238`), macOS `/bin/bash` 3.2.57 fails `bash -n` with `syntax error near unexpected token ')'` when a `#` comment inside double-quoted command substitution contains unbalanced `)` and `"`. Keep the pure-Python quote/logical-line/summarizer/instrumentation assertions testing `)` and `"` inside command-substitution `#` comments unconditionally, while using a Bash-3.2-compatible script (or gating the Bash-4+-only comment syntax execution check on `BASH_VERSINFO[0] >= 4`) when invoking host `bash -n` (`check_script_syntax()`) and `bash -c`.
  5. **Close `urllib.error.HTTPError` wrapper (`src/agent.py`, `tests/test_agent.py`)**: close `exc` (`exc.close()` in a `finally:` block) after reading `exc.fp` in `src/agent.py:1217-1229` to eliminate `ResourceWarning: Implicitly cleaning up <HTTPError 401: 'Unauthorized'>` on Python 3.15, and assert zero `ResourceWarning` warnings in `test_http_error_wrapped_in_agent_api_error` (`tests/test_agent.py`).
- Acceptance criteria:
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -W error::ResourceWarning -m unittest discover -s tests` pass cleanly, including when `TMPDIR` points to a 70+-character symlinked directory path.

- Review (6c81178 — changes requested):
  - Delivered & verified:
    - Canonical `self.tmp = Path(tempfile.mkdtemp(prefix="rb_test_")).resolve()` in `RunBlockTestCase.setUp()` (`tests/helpers.py:106`) and wrapped inline closing status helper `RunBlockTestCase._assert_inline_status()` (`tests/helpers.py:146-164`).
    - Wrapped inline closing status and `layout_fit()`-clamped fullscreen toast assertions in `tests/test_bundle.py:239`, `tests/test_runner.py:140`, `tests/test_ui_dialogue.py:158-160`, and `tests/test_ui_prompt.py:473-475, 937, 1059`, plus `> 2`-row `Workdir:` `…` truncation coverage in `tests/test_ui.py:262-273`.
    - Bash 3.2 command-substitution `#` comment compatibility in `test_double_quoted_cmdsub_case_backticks_and_comments` (`tests/test_safety.py:1226-1276`) while keeping pure-Python quote, logical-line, summarizer, and instrumentation assertions on unbalanced `)` and `"` comments unconditional.
    - `exc.close()` cleanup in `_open_sse_request()` (`src/agent.py:1224-1228`) and `ResourceWarning`-free verification for both non-empty and `None` error streams in `test_http_error_wrapped_in_agent_api_error` (`tests/test_agent.py:808-840`).
  - To fix:
    1. **`tests/test_ui.py` (`TestUi.test_visual_hierarchy_border_colors_and_block_plan_highlights`, lines `221-234`)**: `other_dir` is constructed under `self.tmp` in both branches, so when resolved `TMPDIR` is `>= 93` chars (`len(str(self.tmp)) >= 110`), `rem_len = max(1, 120 - base_w_cols - 1)` clamps to `1` and `len(f"Workdir: {other_dir}")` is `>= 121` (failing `self.assertLessEqual(..., 120)` at line `234` and hitting `…` truncation at `len(str(self.tmp)) >= 117`), violating Item 3's `70..120` display-column invariant regardless of `TMPDIR` length. Anchor or bound `other_dir` (with cleanup if outside `self.tmp`) so `f"Workdir: {other_dir}"` stays strictly within `70..120` display columns and 2 wrapped card rows across arbitrary `TMPDIR` lengths (`93..140+` chars).
    2. **`src/bundle.py` (`render_start_session_card`, lines `313-316`) & `tests/test_bundle_view.py` (`TestBundleView.test_bundle_diagnostics_details_view_and_cli`, lines `120-138`)**: unlike `format_clipboard_box()` (`src/ui.py:1497`), `render_start_session_card()` calls `build_box_body_lines(...)` without `max_width=max(24, card_cols() - 2)`, leaving `Bundle: <sessions>/s1/0` unclamped by `format_session_header_lines()` (`src/ui.py:1429-1431, 1836-1850`). When resolved `TMPDIR` is `>= 84` chars, `Bundle:` wraps onto a 3rd row in `format_info_box()`, pushing the 6th warning `[token_budget]` off the default 24-row inline card height budget (`│   ... +2 more`) and failing `self.assertIn("[token_budget]", r_start.stdout)` at `tests/test_bundle_view.py:138`. Pass consistent card width clamping in `render_start_session_card()` so `START SESSION` clamps header/extra rows to 2 lines like `format_clipboard_box()` and `test_bundle_diagnostics_details_view_and_cli` passes on `84..140+`-char symlinked `TMPDIR` paths.
    3. **`tests/test_ui_prompt.py` (`TestUiPrompt.test_end_not_run_syntax_error_headers_with_step_meta`, lines `150, 176-245`)**: `proj = self.tmp / "b10_proj"` aligned alongside 11-column `Component: ` has a 2-row inline card capacity of `2 * (68 - 11) = 114` path columns; when resolved `TMPDIR` is `>= 89` chars (`len(str(proj)) >= 115`), `format_session_header_lines()` (`src/ui.py:1845-1849`) truncates row 2 of `Workdir:` with `…`, failing `self.assertRegex(_unwrap_card(...), workdir_re)` at lines `187, 204, 213, 229, 245`. Bound the test `proj` path or match the 2-row clamped `Workdir:` rendering so all 5 card checks pass on `89..140+`-char symlinked `TMPDIR` paths, and verify `TMPDIR=<100+-char symlink> python3 -W error::ResourceWarning -m unittest discover -s tests` passes all 355 tests cleanly.

---

### 🎯 [NEXT] F135: Color-grade bold token counts in inline card Stats rows

> - **Depends on:** `F131`, `B40`, `B41`

- Bump: `MINOR`
- Update inline card `Stats:` token styling in `src/ui.py` (`_kv_line_colors()`, `_colorize_kv_line()`, `_colorize_kv_lines()`, `_build_end_step_lines()`) while keeping fullscreen `bright=True` header callers (`src/ui_info.py`, `src/ui_viewers.py`, `src/ui_sections.py`) unchanged:
  - **Key & non-token segments:** keep the `Stats:` header key dim (`_KEY_COLOR = "\x1b[2m"`) and render all non-token segments of the `Stats:` value (`<N> chars`, `<duration>`, `(<N> parts)`, `(edited)`, and ` · ` separators) in normal unbolded default foreground text across all inline cards (`START SESSION`, `START STEP`, `END STEP`, `SYNTAX ERROR`, `NOT RUN`).
  - **Remove large-output whole-row bolding:** remove `_bold_stats_header_lines()` and its `len(out_bytes) > LARGE_OUTPUT_WARN_BYTES` call in `_build_end_step_lines()` (introduced in `F131`), keeping `LARGE_OUTPUT_WARN_BYTES = 100_000` solely for outbound large-output copy/send warnings and confirmations (`src/ui_dialogue.py`, `src/ui_prompt.py`, `src/ui_ribbon.py`).
  - **Always-bold color-graded token span:** when `_use_color()` is enabled (`bright=False`), render only the token span (`~<lo>–<hi> tokens` or `~<n> tokens`) always bold and color-graded by the upper token estimate (`hi`, consistently across both `_phase_stats_line()` and preformatted `stats: str` callers of `build_box_body_lines()`, `format_clipboard_box()`, and `format_info_box()`):
    - `<= 10_000` tokens (`<= 10.0k`): bold green (`\x1b[1;32m`);
    - `10_001 .. 30_000` tokens (`10.1k .. 30.0k`): bold yellow (`\x1b[1;33m`);
    - `> 30_000` tokens (`> 30.0k`): bold red (`\x1b[1;31m`).
  - **Wrapped continuation lines:** handle both pre-wrapped `Stats:` continuation lines produced by `format_session_header_lines()` (`val` + `cont_vals` in `_colorize_kv_lines()`, including when `~... tokens` splits across lines) and post-colorization wrapping in `_wrap_box_line()` on narrow cards (`MAX_CARD_COLS = 70` or narrower terminals) so bold+color SGR applies strictly to the token span without bleeding into adjacent segments or dropping across line wraps, and emit zero ANSI codes when `_use_color()` is false (`NO_COLOR` or non-TTY).
- Acceptance criteria:
  - Inline card `Stats:` rows across `START SESSION`, `START STEP`, `END STEP`, `SYNTAX ERROR`, and `NOT RUN` keep `Stats:` dim gray, render non-token segments as normal unbolded default text (even when `END STEP` output exceeds `100_000` bytes), and render the `~... tokens` span always bold in green (`<= 10k`), yellow (`10k..30k`), or red (`> 30k`), including when wrapped across continuation lines.
  - Fullscreen `bright=True` `_colorize_kv_line()` rendering and `NO_COLOR` / non-TTY plain-text output remain unaffected, and `LARGE_OUTPUT_WARN_BYTES = 100_000` remains intact for outbound copy/send guards.
  - Unit tests in `tests/test_ui.py` cover all three color thresholds (range and single-value token spans), all inline card kinds, `> 100_000`-byte `END STEP` output, wrapped `Stats:` continuation lines splitting the token span, `bright=True` invariance, and `NO_COLOR=1`, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F136`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`), OS sandbox executor (`bwrap` / `sandbox-exec`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile/compaction settings in `src/config.py`), decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

---

### ⚪ [NEW] F136: Extract shell lexer and unify compound/quote state machines in safety.py

> - **Depends on:** `B38`, `F135`

- **Problem**: `src/safety.py` has grown to 3,081 lines mixing four distinct responsibilities: shell quote/compound lexing and progress instrumentation (`_scan_quote_stack()`, `_iter_logical_lines()`, `_scan_bash_compound_tokens()`, `instrument_script_for_progress()`), static action summarization and risk scanning (`summarize_script_actions()`, `scan_script_risks()`, `run_approve_cmd()`, `cmd_plan()`), `--fix` Python AST validation (`validate_fix_ast()`), and secret scanning / OS sandbox construction (`scan_content_secrets()`, `scrub_child_env()`, `build_sandbox_exec()`).
- **Evidence**: `_scan_quote_stack()` (`src/safety.py:508..957`) and `_scan_bash_compound_tokens()` (`src/safety.py:1973..2391`) maintain two separate ~430-line Bash tokenizers tracking parallel command/declaration positions, array literals (`arr:*`), arithmetic blocks (`((:*`), and `case` header/pattern/body states.
- **Impact**: Exceeds the ~300-800 / ~1,000-line single-responsibility module guideline by more than 3x and increases drift risk whenever shell grammar coverage is extended in one state machine without the other.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D4`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⚪ [NEW] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`, preserving compatibility with external API drivers after `D9` removes `agents/run-api.md`), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`src/ui.py`: `START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.
