### 🔎 [REVIEW] F152: Remove model profile settings, deprecate -P/--profile, and finalize secret scrubbing

> - **Depends on:** `F151`
> - **Note:** Restored dropped --help rows with help test; scrub test now uses SCRUBBED_ENV_VARS

- Bump: `PATCH`
- Affected files/symbols: `src/config.py` (`RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, profile and role settings), `src/session_meta.py` (`persist_session_profile()`), `src/cli.py`, `src/sandbox.py` (`scrub_child_env()`), `src/header.py`.
- Remove model profile, role-routing, cache, and compaction settings and the `"profile"` meta key; make `-P` / `--profile` exit `2` with a deprecation message naming the removal and the external alternative; ignore legacy `profiles`, `default_profile`, and `roles` keys in `config.json` with a warning in `--config`.
- Keep `scrub_child_env()` stripping `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_SESSION_TOKEN` in `off`, `nonet`, and `strict` modes.
- Acceptance criteria:
  - Tests cover the `-P` error, the legacy config warning, and scrubbing of every listed variable in all sandbox modes.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (69d8758 — changes requested):
  - Delivered & verified: profile/role/cache/compaction settings removed, `-P`/`--profile` exits 2 with message, legacy keys warned in `--config`, `SCRUBBED_ENV_VARS` covers all nine variables in all modes; build, build --check and 407 tests pass.
  - To fix:
    1. `src/header.py` `HELP_OPTIONS`: the commit also deleted the rows for `--sandbox [MODE]`, `--json-out PATH` and `--expect-sha256 H`. These options are still implemented (`src/cli.py`) and documented in `README.md`, so `--help` no longer lists them. Restore the three rows and add a `test_cli.py` help assertion for them.
    2. `tests/test_sandbox.py`: `fake_providers` is now a hand-copied subset; assert against `SCRUBBED_ENV_VARS` instead.

---

### 🎯 [NEXT] F153: Update README, AGENTS.md, and embedded rules for the JSON runner contract

> - **Depends on:** `F152`

- Bump: `PATCH`
- Affected files/symbols: `README.md`, `AGENTS.md`, `agents/run.md`, `agents/run-api.md`, `src/header.py` (help tables), `docs/adr/0001-built-in-api-agent-mode.md`.
- Document the `--json` contract, `--propose` / `--reject` / `--json-out` / `--expect-sha256`, `ext/`, and migration notes in `README.md` (Commands, Options, Environment tables matching `--help`); remove API-agent sections from `README.md` and `AGENTS.md`; keep both embedded rules aligned on step numbering, `--fix`, and the `[<session>] DONE` marker.
- Acceptance criteria:
  - `--help` and `README.md` list the same commands, flags, and environment variables; no stale `-P`, `RUN_BLOCK_MODEL*`, `--continue`, or `--step` references remain.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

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

### ⚪ [NEW] F154: Drop the deprecated -P/--profile error handling and legacy profile config warning

> - **Depends on:** `F153`

- Bump: `MAJOR`
- Affected files/symbols: `src/cli.py`, `src/config.py`, `src/header.py`, `README.md`, tests.
- Remove the one-release deprecation shims added by the profile cleanup task so `-P` / `--profile` become unknown options and legacy profile keys no longer produce warnings. Schedule for the release after the extraction major.
- Acceptance criteria:
  - Unknown-option behavior for `-P` / `--profile` is covered; build check and unit tests pass.

---

### ⚪ [NEW] B51: Document the proposed step outcome in AGENTS.md

AGENTS.md "Step outcomes & artifacts" lists outcomes ("ok", "failed", "syntax-error", "not-run", "aborted", "saved") and omits "proposed" and `proposed_sha256`, which F148 added to `STEP_OUTCOMES` and `<step>/meta.json`. Impact: the invariant list drifts from `src/session_meta.py`.

---

### ⚪ [NEW] F155: Document the proposed step outcome in AGENTS.md and show it in step cards

Problem: F148 added the `proposed` outcome to `STEP_OUTCOMES` (`src/session_meta.py`), but the AGENTS.md "Step outcomes & artifacts" invariant still lists only ok/failed/syntax-error/not-run/aborted/saved, and `format_step_status()` returns a bare `proposed` with no hint in `--show` block rows (empty summary column). Impact: invariant drift for agents and an unclear status for humans inspecting proposed steps. Also add a test that `--reasoning` renders in the START STEP card.

---

### ⚪ [NEW] F156: Execute proposed fix steps and write --json-out for --fix

Problem: `--propose --fix-target` materializes `fix.py` with outcome `proposed`, but `run --fix` still takes the patch from stdin, and `--json` / `--json-out` / `--expect-sha256` apply only to `<session>/<step>` blocks. Impact: a driver cannot approve and execute a proposed fix step through the JSON contract.

---

### ⚪ [NEW] F157: Remove stale chat.json fixtures from archive tests

tests/test_inspect_cmd.py (around lines 505-569) and tests/test_cli.py (around lines 1279-1341) still create and assert chat.json as a session archive member, although chat.json is no longer produced or read. Also src/ui_ribbon.py and src/ui_sections.py pass a hardcoded limit of 0 to the context meter, a placeholder left after the compaction threshold was removed. Impact: tests describe a removed artifact; low severity.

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
