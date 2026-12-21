### 🔎 [REVIEW] B38: Skip shell function bodies and compound blocks in progress instrumentation

> - **Note:** Skipped shell function bodies and compound blocks in progress instrumentation, excluded function headers/declarations and function-body internals from operation_steps, and hardened _ProgressLineFilter for repeated step markers.

- Fix shell progress instrumentation and step counting for function definitions, brace groups, and subshells across `src/safety.py` and `src/runner.py`:
  - **Problem**: `_bash_compound_delta()` in `src/safety.py` tracks nesting `depth` only for `if`/`for`/`while`/`until`/`case` keywords and ignores `{`, `}`, `(`, and `)`. As a result, `instrument_script_for_progress()` keeps `depth == 0` inside shell function bodies (`name() { ... }`, `function name { ... }`), brace groups (`{ ...; }`), and multiline subshells (`( ... )`), injecting `printf '%s\n' '__RB_STEP__:<k>'` markers directly inside function bodies. Calling a helper function multiple times re-emits its internal `[k/N]` progress indices on every call (closing the outer call step in `0ms`), pollutes captured stdout when a function is invoked inside `out=$(helper)`, and overwrites `step_durations` / misaligns `out_line_start..out_line_end` in `_ProgressLineFilter.operation_timings()`.
  - **Compound & function depth tracking (`src/safety.py`)**: extend `_bash_compound_delta()` and `instrument_script_for_progress()` to track shell function definitions (`name() { ... }`, `function name { ... }`, `function name() { ... }`), brace groups (`{ ... }`), and multiline subshell groups (`( ... )`) in compound nesting `depth` alongside `if`/`for`/`while`/`until`/`case`, while ignoring braces and parentheses inside quotes, comments, heredocs, parameter expansions, single-line command or arithmetic substitutions, and `case` pattern `)` delimiters so `__RB_STEP__` markers are emitted strictly before top-level statements (`depth == 0`).
  - **Action summary & top-level step numbering (`src/safety.py`)**: skip shell function declaration headers (`name() {`, `function name {`, `function name() {`) and bare `local` / `declare` / `typeset` / `export` / `readonly` identifier declarations without `=` in `summarize_script_actions()` (`CONTROL_FLOW_SKIP_RE` / `_parse_var_assignment()`) so they are not classified as `[exec]` commands or `operation_steps`. Keep commands inside shell function bodies in static `START STEP` preview summaries (`rows`, `operations`, `operation_groups`) so nested reads, writes, git commands, and exec calls remain visible before execution, while excluding function-body internals from `operation_steps` so `[k/N]` totals count top-level execution steps rather than both a helper's internal lines and every call site.
  - **Repeated-marker resilience (`src/runner.py`)**: harden `_ProgressLineFilter` (`_start_step()`, `_note_out()`, `flush()`, `operation_timings()`) when a `step_num` marker arrives more than once by accumulating `step_durations[step]` across invocations instead of overwriting previous durations and keeping `operation_timings()` `out_line_start..out_line_end` ranges monotonic, non-overlapping, and aligned with cleaned `<step>/out` lines.
  - **Tests (`tests/test_safety.py`, `tests/test_runner.py`)**: add unit and execution tests covering `name() { ... }` and `function name { ... }` called multiple times and via `res=$(helper)` stdout capture (verifying zero `__RB_STEP__` leakage into captured stdout and non-repeating `[k/N]` progress), brace groups `{ ...; }`, multiline subshells `( ... )`, `case` patterns with `)`, parameter-expansion braces, and repeated-marker `operation_timings()` duration accumulation and line-range alignment.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`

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

### ⚪ [NEW] B39: Disambiguate unnumbered function-body operations in START STEP preview numbering

- **Problem**: `_match_operation_step_numbers()`, `_wrap_labeled_items()`, and `_group_operations_for_display()` in `src/ui.py` assume every entry in `summary["operations"]` / `summary["operation_groups"]` without an `operation_steps` number is a Python AST sub-item of the preceding numbered step, matching `operation_steps` greedily by `(tag, desc)` alone.
- **Context**: When `summarize_script_actions()` keeps shell function-body commands in static `START STEP` preview summaries (`operations`, `operation_groups`) while excluding them from `operation_steps`, an unnumbered function-body command renders with `├─` / `└─` tree connectors (even before step `1.` or under an unrelated preceding step) and can steal the step number of a matching `(tag, desc)` command invoked later at top level.
- **Impact**: `START STEP` and `i(nfo)` plan previews misnumber or visually nest shell function-body operations under unrelated steps when scripts define helper functions.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`src/ui.py`: `START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.
