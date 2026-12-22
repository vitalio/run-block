### 🔎 [REVIEW] B44: Fix NOT RUN clipboard handoff, multiline box wrapping, and --fix backslash-anchor diagnostics

> - **Depends on:** `F137`
> - **Note:** Unified NOT RUN clipboard handoff with optional r(epair), split embedded newlines in inline box rendering and anchor previews, and added --fix backslash-collapse guard and raw-string hints.

- Bump: `PATCH`
- Affected files/symbols: `src/ui.py` (`_render_block()`, `_wrap_box_line()`, `_clipboard_prompt_line()`, `format_clipboard_box()`), `src/fix.py` (`_propose_anchor_repair()`, `_is_backslash_escape_mismatch()`, `_fix_anchor_hints()`, `cmd_fix()`), `src/ui_prompt.py` (`read_clipboard_key()`, `offer_clipboard_copy()`), `src/reply.py` (`cmd_run_reply()`), `tests/test_ui.py`, `tests/test_fix.py`, `tests/test_reply.py`.
- Fix three bugs in `NOT RUN` and `--fix` interactive anchor handling:
  1. **Multiline string splitting in inline boxes & anchor diff previews (`src/ui.py`, `src/fix.py`)**:
     - Split embedded `\n` across `content_lines` and `prompt_line` in `_render_block()` (and guard `_wrap_box_line()` so `\n` is never kept as a zero-width whitespace token inside a single wrapped row), ensuring every rendered line carries the left `│ ` border and accurate display-width wrapping.
     - Format multiline anchor diff previews line-by-line (`- <line>` for each line of `old` and `+ <line>` for each line of `window`) instead of embedding raw `\n` inside single strings.
  2. **Backslash-unescaping mismatch guard & raw-string hints (`src/fix.py`)**:
     - Detect when a missing `--fix` anchor `old` differs from the target script or closest match `window` due to collapsed backslashes (`\\` -> `\`, e.g. non-raw `'...\\/...'` in `RUN_FIX` patching a script containing literal `\\/`): suppress anchor auto-repair so `cmd_fix()` never patches `old` alone while leaving `new` with unescaped single backslashes, and emit an explicit `Hint:` in `_fix_anchor_hints()` to use raw Python string literals (`r'...'` / `r'''...'''`) for both `old` and `new` in `RUN_FIX`.
  3. **Unified single-card `NOT RUN` clipboard handoff (`src/fix.py`, `src/ui_prompt.py`, `src/ui.py`, `src/reply.py`)**:
     - Replace the standalone `prompt_yes_no_box('NOT RUN', ...)` repair prompt (which defaulted `Enter` to `N -> ✗ Canceled by user.` and exited `2` without calling `offer_clipboard_copy()`) with the standard `NOT RUN` clipboard flow: persist `<step>/out`, `<step>/fix.py`, and `meta.json` (`outcome: 'not-run'`) and call `offer_clipboard_copy()` so `clipboard=auto` copies immediately and interactive `clipboard=prompt` copies `<step>/out` on `Enter`/`y` by default while exposing an optional `r(epair)` key (`[Y/n/p(rompt)/r(epair)] · i(nfo):`) when an unambiguous, non-backslash-collapsed closest match exists (selecting `r` cleans up the `not-run` artifacts and re-runs `cmd_fix` with the repaired anchor).
     - In `cmd_run_reply()`, when `_reassemble_split_payload_with_meta()` returns `split_err` (such as an unclosed `RUN_BLOCK` or `RUN_FIX` heredoc) and a target session can be resolved, route the error through `not_run_exit()` on the target/next step instead of printing only to `stderr`, persisting and offering clipboard copy on the first `run -rc` invocation.
- Acceptance criteria:
  - `_render_block()` and `_wrap_box_line()` never emit unprefixed continuation lines when input strings contain `\n`, and multiline anchor previews prefix every line with `- ` / `+ ` inside the left border.
  - Backslash-collapsed `--fix` anchors (`\/` vs `\\/`) never offer `old`-only auto-repair and emit a dedicated raw-string (`r'...'` / `r'''...'''`) hint in `<step>/out`.
  - Every `NOT RUN` outcome in `cmd_fix()` and resolvable-session `cmd_run_reply()` passes through `offer_clipboard_copy()` (`clipboard=auto` copies immediately; `clipboard=prompt` copies on `Enter`/`y` and supports `r(epair)` when safe).
  - Covered by unit tests in `tests/test_ui.py`, `tests/test_fix.py`, and `tests/test_reply.py`, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] B45: Show executed command first in Script summaries for inline env assignments and env wrappers

> - **Depends on:** `F137 -> B44`

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`_split_leading_env_prefix()`, `summarize_script_actions()`), `tests/test_safety.py`, `tests/test_ui.py`.
- Show the actual executed command up front when summarizing shell statements with leading inline environment overrides or `env` wrappers:
  1. **Quote-aware leading env prefix & `env` wrapper parser (`src/safety.py`)**:
     - Add `_split_leading_env_prefix(stmt)` (reusing `_ASSIGN_HEAD_RE` and `_consume_pure_assign_rhs()` / shell atom scanning) to split a shell command statement into `(env_items, core_cmd)` whenever one or more leading `NAME=VALUE` / `NAME+=VALUE` inline assignments and/or an `env` command wrapper (`env`, `-i`, `--ignore-environment`, `-u NAME`, `--unset=NAME`, `NAME=VALUE`, `--`) precede a non-empty executed command `core_cmd`.
     - Keep standalone variable/array assignments with no trailing command (such as `tmp_dir="$(mktemp -d)"`) and `*_CWD=...` working-directory grouping in `_infer_op_dir()` intact.
  2. **Command-first tag classification & compact `(env: ...)` suffix (`src/safety.py`)**:
     - Classify operation tags (`git`, `write`, `read`, `python` heredoc / `python -c`, `exec`) in `summarize_script_actions()` against `core_cmd` so env-prefixed statements such as `GIT_PAGER=cat git diff`, `LC_ALL=C grep ...`, `PYTHONPATH=src python3 -c ...`, `env -u ZON_DIR node --test`, and multiline `XDG_DATA_HOME=... XDG_CACHE_HOME=... XDG_STATE_HOME=... context ...` receive accurate tags.
     - Format human-facing operation descriptions (`operations`, `operation_groups`, `operation_steps`) with `core_cmd` first followed by a compact `(env: ...)` suffix listing variable names and `env` flags without long RHS values (e.g. `context ticket_agent.ticket=100101 >/dev/null (env: XDG_DATA_HOME, XDG_CACHE_HOME, XDG_STATE_HOME)` and `node --test (env: -u ZON_DIR)`).
     - Keep `scan_script_risks()` scanning the full unstripped script and logical lines so risk rules on environment assignments (`LD_PRELOAD`, secrets, external paths) remain active.
- Acceptance criteria:
  - Single-line and `\`-continued statements with leading inline `NAME=VALUE` assignments or `env` wrappers place `core_cmd` first with a compact `(env: ...)` suffix in `summarize_script_actions()` and classify `[git]`, `[read]`, `[write]`, `[python]`, and `[exec]` from `core_cmd`.
  - Standalone assignments (`tmp_dir="$(mktemp -d)"`), `*_CWD=...` directory grouping, and `scan_script_risks()` full-line risk detection remain unchanged.
  - Covered by unit tests in `tests/test_safety.py` and `tests/test_ui.py` (verifying 70-column `START STEP` previews keep consecutive long `XDG_*=...` commands distinct and readable), and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F136: Extract shell lexer and unify compound/quote state machines in safety.py

> - **Depends on:** `B38`, `F135 -> F137 -> B44 -> B45`

- Bump: `PATCH`
- Extract Bash lexing, logical-line folding, pure variable/array assignment parsing, and progress marker instrumentation from `src/safety.py` into `src/shell_lex.py` (placed between `sandbox.py` and `safety.py` in `MODULE_ORDER` in `build.py`), unifying the parallel shell state machines:
  - **Unified Bash quote & compound scanner (`src/shell_lex.py`):** replace the separate tokenizers `_scan_quote_stack()`, `_skip_shell_atom()`, and `_scan_bash_compound_tokens()` with a single stack-based scanner sharing one grammar across top-level scripts, unquoted `$(...)`, double-quoted `"$(...)"`, `${...}`, and `$((...))`:
    - Quote and atomic expansion frames: `'...'`, `$'...'`, `"..."`, backticks, `${...}` (nested braces and inner quotes/substitutions), and `$((...))` (nested parentheses plus inner `$(...)`, `${...}`, double quotes, and backticks).
    - Command and compound frames: command substitutions `$(`, subshells and `<(` / `>(` process substitutions `(`, brace groups `{}`, arithmetic commands `(( ... ))` (`((:<depth>`), scalar and array-literal assignments (`name=rhs`, `name+=rhs`, `arr:<mode>:<depth>`), shell function declarations (`_FUNC_DECL_PAT` with `func:` frame tagging), declaration builtins (`local`, `declare`, `typeset`, `export`, `readonly`), and control-flow compounds (`if`/`then`/`elif`/`else`/`fi`, `for`/`while`/`until`/`select`/`do`/`done`, `case` header -> pattern -> body `;;`/`;&`/`;;&` -> `esac`), tracking command, declaration, argument, and assignment positions across single-line and multiline contexts.
    - Barrier-scoped frame recovery: prevent stray or unclosed inner compound closers (`fi`, `done`, `esac`, `}`) from popping frames across an enclosing quote, `${...}`, `$((...))`, `$(`, or `(` boundary, while allowing `)` to close unclosed inner compound frames up to its matching `(` or `$(`.
    - Keep `_advance_quote_state(line, state)` (quote-rooted when the stack is empty; full unified compound/quote tracking inside open quotes such as `"$(...)"`), `_bash_compound_delta(line, stack=None)` (compound-tracking mode where inline `$(...)` closed within the same scan contributes `0` net opens/closes while unclosed multiline `$(` persists on `stack`), and `_skip_shell_atom(s, i)` as thin wrappers over the unified scanner.
  - **Shell lexical helpers, pure assignment parsing, and progress instrumentation (`src/shell_lex.py`):** move shell grammar regexes and constants (`PY_HEREDOC_START_RE`, `PY_DASH_C_START_RE`, `SHELL_HEREDOC_START_RE`, `HEREDOC_REDIRECT_TARGET_RE`, `FOR_LOOP_RE`, `_DECL_BUILTIN_RE`, `_DECL_FLAG_RE`, `_IDENT_RE`, `_ASSIGN_HEAD_RE`, `_BASH_RESERVED_WORDS`, `_FUNC_NAME_PAT`, `_FUNC_DECL_PAT`, `_FUNC_HEADER_PAT`, `_FUNC_HEADER_RE`, `_FUNC_INLINE_BODY_RE`, `_COMPOUND_CLOSER_START_RE`, `CONTROL_FLOW_SKIP_RE`), line/comment/quote helpers (`_has_trailing_continuation()`, `_detect_heredoc_eof()`, `_iter_logical_lines()`, `_strip_unquoted_comment()`, `_split_unquoted_semicolons()`, `_strip_single_quoted_literals()`, `_has_unquoted_redirect()`), pure variable/array assignment parsing (`_consume_pure_assign_rhs()` reusing unified atom skipping while rejecting backticks and `$(...)`, `_parse_var_assignment()`, `_apply_var_assignments()`, `_parse_for_items()`, `_expand_sh_vars()`), and `instrument_script_for_progress()` into `src/shell_lex.py`.
  - **Focused static action & risk analyzer (`src/safety.py`):** retain `RISK_RULES`, `get_active_risk_rules()`, `_SHELL_EXEC_CMD_RE`, Python AST path/risk analysis (`_extract_py_path_expr()`, `_extract_py_iter_paths()`, `_analyze_python_ast()`, `_add_unique()`), `summarize_script_actions()`, `scan_script_risks()`, `check_script_syntax()`, `analyze_script()`, `run_approve_cmd()`, and `cmd_plan()` in `src/safety.py`, deduplicating the multiline array `sh_vars` tracking shared by `summarize_script_actions()` and `scan_script_risks()`.
  - **Tests & `AGENTS.md` invariant (`tests/test_shell_lex.py`, `tests/test_safety.py`, `AGENTS.md`):**
    - Add `tests/test_shell_lex.py` covering the unified scanner across top-level, unquoted `$(...)`, double-quoted `"$(...)"`, `${...}`, and `$(( $(cmd) ))` contexts (including brace groups, `if`/`for`/`while`/`case` arms, C-style `for (( ... ))`, array literals `arr=(case in)`, multiline quoted assignment RHS inside `$(...)`, barrier-scoped closer recovery, `_advance_quote_state()`, `_iter_logical_lines()`, `_bash_compound_delta()`, and `instrument_script_for_progress()`), moving lexer and progress-instrumentation tests out of `tests/test_safety.py`.
    - Record the unified Bash quote/compound state machine invariant (`src/shell_lex.py` vs `src/safety.py` and `src/sandbox.py`) in `AGENTS.md` under `Cross-File Invariants`.
- Acceptance criteria:
  - `_scan_quote_stack()`, `_skip_shell_atom()`, and `_scan_bash_compound_tokens()` are unified into a single Bash quote/compound state machine in `src/shell_lex.py` with zero duplicated quote or compound tokenizers across `src/shell_lex.py` and `src/safety.py`.
  - Both `src/shell_lex.py` and `src/safety.py` (as well as `tests/test_shell_lex.py` and `tests/test_safety.py`) stay cohesive and within ~1,000 lines each, preserving `_advance_quote_state()`, `_iter_logical_lines()`, `_bash_compound_delta()`, `instrument_script_for_progress()`, `summarize_script_actions()`, `scan_script_risks()`, `analyze_script()`, and `cmd_plan()` contracts on assembled `./run`.
  - Unit tests verify `$(( $(cmd) ))`, `{ ...; }` / `if` / `loop` / `case` / `arr=(...)` parity across top-level, `$(...)`, and `"$(...)"`, barrier-scoped closer recovery, and shared multiline array `sh_vars` resolution in both `summarize_script_actions()` and `scan_script_risks()`.
  - `AGENTS.md` documents the unified shell lexer invariant, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F136`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`, `src/shell_lex.py`), OS sandbox executor (`bwrap` / `sandbox-exec` in `src/sandbox.py`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/sandbox.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile/compaction settings in `src/config.py`), decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` (`src/sandbox.py`) stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D4`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/ui.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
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
