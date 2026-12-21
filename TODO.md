### 🔎 [REVIEW] B39: Disambiguate unnumbered function-body operations in START STEP preview numbering

> - **Depends on:** `B38`
> - **Note:** Propagate explicit operation_items step/child metadata and disambiguate unnumbered shell function-body operations from Python AST sub-items in START STEP and i(nfo) plan previews

- Bump: `PATCH`
- Disambiguate top-level step operations, Python AST child sub-items, and unnumbered shell function-body operations across `src/safety.py`, `src/ui.py`, and `src/ui_info.py`:
  - **Problem**: `summarize_script_actions()` in `src/safety.py` records both multi-path/external Python AST child items (`_emit_py_op()`) and shell function-body commands (`in_func=True` / `include_step=False`) in `operations` and `operation_groups` without entries in `operation_steps`. `_match_operation_step_numbers()`, `_group_operations_for_display()`, and `_wrap_labeled_items()` in `src/ui.py` match `operation_steps` greedily by `(tag, desc)` text alone and treat every `num is None` item (when `has_nums` is true) as a `├─ ` / `└─ ` (`|- ` / backtick-dash) tree child of the preceding step, allowing a function-body command to steal the step number of a matching top-level command below or render false tree connectors (even before step `1.` or merged into an unrelated preceding directory group).
  - **Explicit step linkage & item kind (`src/safety.py`)**: propagate explicit per-operation step linkage and child-sub-item classification from `summarize_script_actions()` / `analyze_script()` alongside `operations`, `operation_groups`, and `operation_steps` (preserving backward-compatible `run --plan` JSON fields `operations`, `operation_groups`, and `operation_steps`) so UI callers know exact step numbers and whether an unnumbered entry is a genuine AST child sub-item vs a standalone unnumbered function-body operation.
  - **Preview grouping & tree connector rendering (`src/ui.py`, `src/ui_info.py`)**: update `_match_operation_step_numbers()`, `_group_operations_for_display()`, `_wrap_labeled_items()`, `format_safety_box()`, and `_format_info_plan_section()` so step numbers bind strictly to the top-level operations that produced `operation_steps`, `├─ ` / `└─ ` tree connectors and parent-group merging apply strictly to genuine child sub-items (such as `[read]` / `[write]` AST items under `[python]`), and unnumbered shell function-body operations render at aligned non-tree indentation without stealing top-level step numbers or collapsing into unrelated preceding directory groups.
- Acceptance criteria:
  - Helper functions whose body commands share `(tag, desc)` with later top-level commands never steal top-level step numbers in inline `START STEP` (`format_safety_box()`) or fullscreen `i(nfo)` (`_format_info_plan_section()`).
  - Unnumbered shell function-body operations (defined before step `1.` or between numbered top-level steps, including across `cd` / external-repo `operation_groups`) render without `├─ ` / `└─ ` tree connectors and without merging into unrelated preceding directory buckets, while multi-file/external `[python]` AST `[read]` / `[write]` sub-items keep `├─ ` / `└─ ` tree rendering.
  - Unit tests in `tests/test_safety.py`, `tests/test_ui.py`, and `tests/test_ui_info.py` cover shared-`(tag, desc)` helper functions, leading and mid-script helper functions, `[python]` AST sub-items (top-level and inside functions), and multi-directory groups, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### 🎯 [NEXT] B40: Preserve vertical tree continuation bars across wrapped multi-line rows

> - **Depends on:** `B39`

- Bump: `PATCH`
- Fix missing vertical tree trunk connectors (`│` in UTF-8, `|` in ASCII fallback) on wrapped 2-line and multi-line tree rows across `src/ui.py` and `src/bundle_view.py`:
  - **Problem**: `_wrap_labeled_items()` in `src/ui.py` computes `sub_indent = " " * len(prefix)` for all items, replacing non-final child branch markers (`├─ ` / `|- `) with spaces on continuation rows (`wrapped[1:]`). When a non-final sub-operation wraps onto a second (or subsequent) line in inline `START STEP` (`format_safety_box()`, `max_lines=2`) or fullscreen `i(nfo)` / `Script` plan previews (`_format_info_plan_section()` in `src/ui_info.py`), the vertical trunk `│` (`|`) disappears between sibling `├─` / `└─` nodes. Direct tree-row wrapping in `_detect_box_hanging_indent()` / `_wrap_box_line()` (`src/ui.py`) and narrow bundle-table wrapping in `_render_bundle_table()` (`src/bundle_view.py`) likewise replace active tree connectors with spaces, and `_colorize_operation_lines()` / `_colorize_bundle_lines()` do not style continuation trunk bars with `_KEY_COLOR`.
  - **`_wrap_labeled_items()` (`src/ui.py`)**: when `sub_marker` is `"├─ "` or `"|- "` (`is_last_sub == False`), emit `"│  "` or `"|  "` in the `sub_marker` column of `sub_indent` across all continuation lines while keeping pure spaces for final children (`"└─ "` / `"\x60- "`) and non-tree items (`sub_marker == ""`).
  - **`_detect_box_hanging_indent()` & `_wrap_box_line()` (`src/ui.py`)**: for tree rows matched by `_BOX_TAG_ITEM_RE`, `_BOX_TREE_ITEM_RE`, or pre-wrapped continuation rows with leading `│` / `|` trunk columns, build `sub_indent` of matching display width by preserving existing `│` / `|` trunk columns, converting `├─` -> `│ ` and `|-` -> `| `, and converting `└─` / `"\x60- "` and non-tree prefix tokens (step numbers, `[tag]`, table metrics) to spaces (styling continuation bars with `_KEY_COLOR` only when the input line already carries ANSI SGR, and preserving narrow-width fallbacks when `max_width - indent_w < 8`).
  - **`_render_bundle_table()` (`src/bundle_view.py`)**: when a row carries a non-empty `tree_prefix` (`_tree_connector()`), preserve active ancestor `│  ` / `|  ` columns and convert `├─ ` -> `│  ` (`|- ` -> `|  `, `└─ ` / `"\x60- "` -> `"   "`) in the `tree_prefix` portion of `sub_indent` after blanking `cols_prefix` to spaces so wrapped `SOURCE` descriptions in `format_bundle_parts_lines()`, `START SESSION`, and `--bundle-plan` keep unbroken tree trunks.
  - **ANSI coloring (`src/ui.py`: `_colorize_operation_lines()`, `_colorize_bundle_lines()`)**: on wrapped continuation rows containing vertical tree trunk bars (`│` / `|`), style the trunk bar(s) with `_KEY_COLOR` (`\x1b[2m`) matching first-line `├─ ` / `└─ ` connectors, apply the tag's regular `body_col` (or `_colorize_python_op_rest()` for `[python]`) strictly to the continuation description text, preserve existing plain-space continuation coloring for non-tree rows, and emit zero ANSI codes when `_use_color()` is false (`NO_COLOR` or non-TTY).
- Acceptance criteria:
  - 2-line and multi-line `├─` (`|-`) child operations in `START STEP` (`format_safety_box()`) and `i(nfo)` (`_format_info_plan_section()`, `build_step_sections()`) render `│` (`|`) aligned beneath `├─` (`|-`) on every continuation line, while `└─` (`"\x60- "`) final children and top-level numbered steps indent continuation lines with spaces only.
  - Direct `_wrap_box_line()` wrapping of tree rows (including re-wrapping continuation rows and updating existing tree hanging-indent assertions in `tests/test_ui.py`) and narrow `format_bundle_parts_lines()` tree rows preserve active `│` (`|`) trunk columns across wrapped lines without exceeding `max_width`.
  - With color enabled, continuation `│` (`|`) bars render in `_KEY_COLOR` (`\x1b[2m`) without bleeding tag `body_col` onto the trunk or dropping tag tint on the continuation description; with `NO_COLOR=1` or non-TTY output, zero ANSI escapes are emitted.
  - Unit tests in `tests/test_ui.py` and `tests/test_bundle_plan.py` (or `tests/test_bundle_view.py`) cover 2-line and >2-line `├─` vs `└─` items, UTF-8 and ASCII fallback modes, ANSI coloring (`[read]`, `[write]`, `[python]`) and `NO_COLOR=1`, `_wrap_box_line()` tree wrapping, and narrow wrapped bundle tree rows, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### 🎯 [NEXT] F135: Color-grade bold token counts in inline card Stats rows

> - **Depends on:** `F131`, `B40`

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
