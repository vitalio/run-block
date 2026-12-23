### 🔎 [REVIEW] F141: Simplify shell_lex.py and fail-closed python -c risk scanning

> - **Depends on:** `F136`
> - **Note:** Reverted remote-exec -c widening, documented backslash-escape and quoted-executable advisory boundaries in AGENTS.md, replaced 4 invalid Bash fixtures with valid Bash 3.2 cases (all 51 fail_closed_cases pass bash -n -c), and added echo/grep -ceval negative checks; 380 tests OK.

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`RISK_RULES`), `tests/test_safety.py`, `AGENTS.md`.
- Context (already delivered and verified in `4374d20` and `43d5aa5`):
  - Removed the 14 legacy lexer/extractor symbols (`_extract_py_dash_c_from_shell()`, `_scan_embedded_cmd_subs_in_token()`, `_PY_EXEC_NAME_RE`, `_PY_SHORT_FLAGS_RE`, `_PY_SHORT_DASH_C_RE`, `_PY_ATTACHED_DASH_C_RE`, `_DP_CACHE`, `_populate_dp_run()`, `_scan_double_paren()`, `_is_subshell_double_paren()`, `_normalize_legacy_frame()`, `_decode_clean_shell_literal()`, `_unquote_dynamic_dash_c_token()`, `_iter_shell_cmd_subs()`), keeping `src/shell_lex.py` + `src/safety.py` at `3,064L` (below the pre-`B46` `3,315L` baseline).
  - Coarsened `_SHELL_EXEC_CMD_RE` (`src/safety.py:125-130`) to match `python` / `python3` / `python3.x` followed by `-<flags>c` without option/redirection grammar or trailing `\b` (catching quoted `-W`/`-X`/redirection args and attached redirections including `&>/dev/null`).
  - Excluded bare AST-scanned `python`/`python3 -c` stubs from unmasking unrelated trailing single-quoted segments (`src/safety.py:1232-1246`), while keeping trailing active commands and chained wrapped `python3 -c` calls detected.
  - Stopped `__RB_STEP__` markers after unclosed parameter expansions (`unclosed_param`) in `src/shell_lex.py:770-776` and `src/shell_lex.py:1617-1618`.
  - Preserved `summarize_script_actions()`, `_split_leading_env_prefix_details()`, heredoc AST analysis, `< 50 ms` deep-nesting scaling, and passing checks (`bash -n install.sh`, `python3 build.py --check`, `380` unit tests on Bash 3.2.57 / Python 3.9.6).
- Remaining work (explicit advisory-scanner boundary; no Bash grammar or backslash-escape emulation):
  1. **Revert `RISK_RULES` `remote-exec` attached-`-c` widening (`src/safety.py:57`):**
     - Restore `\b(?:eval|exec|__import__)\s*\(` (replacing `(?:\b|(?:^|[\s\\])-[{_PY_NONARG_FLAG_CHARS}]*c)`), so unrelated commands such as `echo -ceval('1')` and `grep -ceval(1) file.txt` stop triggering `remote-exec` while quoted forms (`python3 -c'eval(1)'`, `env FOO=1 python3 -BIRc'eval("1+1")'`) keep matching via `\b`.
  2. **Record explicit static-scanner boundary (`AGENTS.md`):**
     - In `Cross-File Invariants` (`Shell lexing & static risk triage vs OS sandbox`), state explicitly that `scan_script_risks()` does not guarantee detection of backslash-escaped Python code outside quotes (such as `python3 -cimport\ os\;os.remove\('/tmp/x'\)` or `python3 -ceval\('1+1'\)`) or quoted executable names (such as `'python3' -c '...'`), because runtime isolation is enforced by `src/sandbox.py`.
  3. **Fix invalid Bash fixtures and add negative regression checks (`tests/test_safety.py:1199-1206`):**
     - Remove or replace the 4 invalid Bash syntax test entries (`attached_dunder_import`, `attached_bc_dunder_import`, `attached_eval`, `attached_exec`, which fail `bash -n -c` with exit `2`).
     - Keep valid Bash 3.2 quoted/env/chained attached-flag fail-closed tests (and verify every added or edited shell fixture passes `bash -n -c`).
     - Add negative checks verifying `echo -ceval('1')` and `grep -ceval(1) file.txt` return `[]`, while quoted forms such as `python3 -c'eval(1)'` and `env FOO=1 python3 -BIRc'eval("1+1")'` remain detected.
- Out of scope (accepted advisory-scanner limitations; do not reopen `F141` for these):
  - Backslash-escaped Python calls outside quotes (e.g. `os.remove\(`, `eval\(`), quoted executable names (`'python3' -c`, `"python3" -c`), non-command-position mentions (`echo python3 -c 'rm -rf /tmp/x'`), and non-`-c` script flags (`python3 -m unittest -c '...'`, `python3 tool.py -c '...'`).
  - Pre-existing `_split_leading_env_prefix()` cleanup (tracked in `F143`) and `#` comments containing single-quoted risk text.
- Acceptance criteria:
  - `src/safety.py:57` uses `\b(?:eval|exec|__import__)\s*\(`; `echo -ceval('1')` and `grep -ceval(1) file.txt` return `[]`, and `python3 -c'eval(1)'` / `env FOO=1 python3 -BIRc'eval("1+1")'` remain flagged as `remote-exec`.
  - `AGENTS.md` documents the backslash-escaped out-of-quote Python and quoted-executable exclusions under `Shell lexing & static risk triage vs OS sandbox`.
  - All added or modified shell fixtures in `tests/test_safety.py` pass `bash -n -c` (exit `0`).
  - `src/shell_lex.py` unclosed `${...}` marker-stop behavior and bare-tail masking stay intact, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass on Bash 3.2+.

---

### 🎯 [NEXT] B47: Reject unknown options and duplicate scope/artifact flags in run --show

- Bump: `PATCH`
- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`).
- Problem: In `--show` argument parsing, unknown `-*` options (e.g., `run --show --bogus --system`, `run --show -x`) fall through into `show_rest` as a session name and fail with `bundle --bogus/0 not found` instead of a usage error, and duplicate `--script`, `--out`, `--system`, or `--user` flags (e.g., `run --show s1 --system --system`) exit `0` because `len(set(only_flags)) > 1` checks only distinct flag names.
- Evidence: Observed in read-only CLI checks during `F142` review (`--show --bogus --system` exited `1` with `run: bundle --bogus/0 not found (...)`; `--show bnd --system --system` exited `0`).
- Impact: Typos or repeated flags in `--show` invocations produce misleading filesystem errors or silently succeed instead of matching the explicit usage rejection of `--part`, `--info`, and `--run`.
- Acceptance criteria:
  - Unknown `-*` flags (`startswith("-")`) passed to `run --show` exit non-zero with the `--show` usage error.
  - Repeated `--script`, `--out`, `--system`, or `--user` flags exit non-zero with the `--show` usage error.
  - Regression unit tests in `tests/test_cli.py` / `tests/test_inspect_cmd.py` cover both cases.

---

### 🎯 [NEXT] F140: Expand inline cards to full terminal width by default with optional MAX_CARD_COLS cap

> - **Depends on:** `F139`

- Bump: `PATCH`
- Affected files/symbols: `src/ui.py` (`MAX_CARD_COLS`, `card_cols()`, `rule_cols()`, `format_safety_box()`), `src/ui_prompt.py` (`_format_closing_status()`), `docs/adr/0004-two-card-tui-layout.md`, `AGENTS.md`, `tests/test_ui.py`, `tests/test_ui_prompt.py`.
- Use full terminal width by default for inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `STEP ALREADY EXISTS`, `SESSION COMPLETED`, `CLEAN SESSIONS`, `NOT RUN`, `SYNTAX ERROR`) while allowing a quick in-code fixed-width cap via `MAX_CARD_COLS`:
  - Change `MAX_CARD_COLS: int | None = None` in `src/ui.py` (default `None` for full terminal width; setting a positive integer such as `70` restores a fixed column cap) without adding new CLI flags, environment variables, or user config keys, and leave fullscreen TUI `card_min_cols` untouched.
  - Update `card_cols(term_cols)` in `src/ui.py` to return `max(1, cols)` when `MAX_CARD_COLS is None` and `max(1, min(cols, MAX_CARD_COLS))` when `MAX_CARD_COLS` is an integer.
  - Keep `RULE_COLS = 48` and `rule_cols()` unchanged for top and bottom horizontal rules, and pass raw `term_cols` (rather than `card_cols(term_cols)`) from `format_safety_box()` into `_render_block()` (matching `format_clipboard_box()`) so `rule_cols()` stays independent of `MAX_CARD_COLS`.
  - Replace the `cols = MAX_CARD_COLS` fallback on `StopIteration` in `_format_closing_status()` (`src/ui_prompt.py`) with `80` (matching `_term_size()`) so `MAX_CARD_COLS = None` never passes `None` into `card_cols()`.
  - Sync `docs/adr/0004-two-card-tui-layout.md` (`Inline cards`) and `AGENTS.md` to document `MAX_CARD_COLS: int | None = None` alongside unchanged `RULE_COLS = 48`, open-right borders, and non-`SIGWINCH` inline prompt behavior.
- Acceptance criteria:
  - With default `MAX_CARD_COLS = None`, inline cards wrap body, prompt, and closing status rows to `term_cols - 2` content columns across wide terminals instead of capping at `70` columns, while top and bottom rules remain `min(term_cols, RULE_COLS)` (`48`) and open-right borders draw no right wall or right corners.
  - When `MAX_CARD_COLS` is set to a positive integer `N` (e.g. `70`) in `src/ui.py`, `card_cols(term_cols)` caps inline card width at `min(term_cols, N)` while `rule_cols(term_cols)` continues using `min(term_cols, RULE_COLS)`.
  - `_format_closing_status()` handles `term_cols=None` fallback cleanly when `MAX_CARD_COLS` is `None`.
  - Covered by unit tests in `tests/test_ui.py` and `tests/test_ui_prompt.py` (testing both `MAX_CARD_COLS = None` and integer `MAX_CARD_COLS` override), `AGENTS.md` and `docs/adr/0004-two-card-tui-layout.md` are updated, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F141`, `F139 -> F140`, `F142`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`, `src/shell_lex.py`), OS sandbox executor (`bwrap` / `sandbox-exec` in `src/sandbox.py`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools (including the `external frontend` + `tmux` `select-window` + Unix-socket host broker tracked in `~/external/TODO.md`) over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/sandbox.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - Headless and interactive broker step execution (`<session>/<step>`, `--fix`, `--retry`): support `run --headless -y [--json] <session>/<step>` for non-interactive drivers (running `Bundle-Pre-Run`, `scrub_child_env()`, and `Bundle-Post-Run`, persisting `<step>/out` and `<step>/out.ansi`, and emitting structured JSON with `step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload), AND define how an external host broker invokes an interactive `START STEP` / `END STEP` card (preserving `src/safety.py` warnings, `e(dit)`, `i(nfo)`, and terminal scrollback) while capturing a structured `tool_result` payload (`[<session>/<step>] START ... END` or explicit `NOT RUN` on reject/abort) without screen-scraping.
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers/brokers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, and model profile/compaction settings in `src/config.py`), explicitly decide whether to retain `agents/run-api.md` / `EMBEDDED_RULE_API` (or a standalone tool-protocol template) and expose it via `split_bundle_by_scope()` / `run --show [<session>[/0]] --system` so external tool-calling clients such as `external frontend` do not duplicate the protocol text, decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` (`src/sandbox.py`) stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.
- Reuse `split_bundle_by_scope()` in `src/bundle_plan.py` and `run --show [<session>[/0]] --system|--user` from `F142` after removing `src/agent.py`; keep the `external frontend` extension, Unix-socket host broker, and `tmux` two-window `select-window` switching (`0:pi` <-> `1:run` with persistent inline card scrollback) in `~/external`, leaving `F143` separate.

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

---

### ⏸️ [HOLD] F143: Compress _scan_shell() and summarize_script_actions() heuristics

> - **Depends on:** `F141`
> - **Note:** Defer deep shell_lex.py / summarize_script_actions() compression until after F141 (outside D9 critical path)

- Bump: `PATCH`
- Affected files/symbols: `src/shell_lex.py` (`_scan_shell()`, `_iter_logical_lines()`, `instrument_script_for_progress()`, variable/array/`for`/`cd` helpers), `src/safety.py` (`summarize_script_actions()`, `_split_leading_env_prefix_details()`, `_split_leading_env_prefix()`), `tests/test_shell_lex.py`, `tests/test_safety.py`.
- Audit and shrink the largest remaining heuristic functions after `F141` (`src/shell_lex.py` ~1,670L led by `_scan_shell()` at ~660L; `src/safety.py` ~1,387L led by `summarize_script_actions()` at ~605L) while keeping `run` strictly zero-dependency (no third-party Bash parser libraries) and preserving the `AGENTS.md` anti-complexity constraint (advisory triage only; OS isolation stays in `src/sandbox.py`):
  - Simplify redundant state flags, unused branches, and helper layers inside `_scan_shell()` and surrounding token/variable helpers in `src/shell_lex.py` without re-introducing global mutable caches or speculative Bash grammar emulation.
  - Deduplicate repetitive branches inside `summarize_script_actions()` and `_split_leading_env_prefix_details()` in `src/safety.py`, and remove or consolidate `_split_leading_env_prefix()` (currently only called by `tests/test_safety.py:827`) if redundant.
  - Preserve `B39` / `B45` summary contracts, `F141` fail-closed risk triage, `< 50 ms` deep-nesting scaling, and Bash 3.2+ compatibility.
- Acceptance criteria:
  - Meaningful net line reduction across `src/shell_lex.py` + `src/safety.py` (set a concrete target when promoting from `HOLD` after profiling hotspots) with zero new external dependencies.
  - Zero regressions to `summarize_script_actions()`, `_split_leading_env_prefix_details()`, `scan_script_risks()`, or `instrument_script_for_progress()`, with `_split_leading_env_prefix()` either removed or justified.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass on Bash 3.2+.
