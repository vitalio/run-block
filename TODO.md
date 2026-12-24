### 🔎 [REVIEW] F157: Remove stale chat.json fixtures from archive tests

> - **Note:** Removed stale chat.json fixtures and the placeholder context meter limit

tests/test_inspect_cmd.py (around lines 505-569) and tests/test_cli.py (around lines 1279-1341) still create and assert chat.json as a session archive member, although chat.json is no longer produced or read. Also src/ui_ribbon.py and src/ui_sections.py pass a hardcoded limit of 0 to the context meter, a placeholder left after the compaction threshold was removed. Impact: tests describe a removed artifact; low severity.

---

### 🎯 [NEXT] F158: Make the large-output warning threshold a byte setting

- Bump: `MINOR`
- Affected files/symbols: `src/ui.py` (`LARGE_OUTPUT_WARN_BYTES`), `src/ui_prompt.py` (`LARGE_OUTPUT_WARN_LABEL`), `src/ui_dialogue.py`, `src/ui_ribbon.py`, `src/config.py`, `src/header.py`, `README.md`, `tests/test_ui_dialogue.py`, `tests/test_ui_prompt.py`.
- Turn the hard-coded `LARGE_OUTPUT_WARN_BYTES` into the setting `large_output_bytes` (`RUN_BLOCK_LARGE_OUTPUT_BYTES`, default `100000`, allowed in `PROJECT_SETTING_ALLOWLIST`). The unit is bytes of the outbound payload (`step_payload()` / `clipboard_payload()`), so no token estimation is involved. The warning keeps requiring an explicit `y`; the label shows the configured size.
- Acceptance criteria:
  - Payloads above the setting show the same red confirmation as before, smaller ones do not; the default keeps today behavior; invalid values fall back to the default.
  - `--config` lists the new key; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F155: Document the proposed step outcome in AGENTS.md and show it in step cards

Problem: F148 added the `proposed` outcome to `STEP_OUTCOMES` (`src/session_meta.py`), but the AGENTS.md "Step outcomes & artifacts" invariant still lists only ok/failed/syntax-error/not-run/aborted/saved, and `format_step_status()` returns a bare `proposed` with no hint in `--show` block rows (empty summary column). Impact: invariant drift for agents and an unclear status for humans inspecting proposed steps. Also add a test that `--reasoning` renders in the START STEP card.

---

### 🎯 [NEXT] F143: Compress _scan_shell() and summarize_script_actions() heuristics

> - **Depends on:** `F141`
> - **Note:** Useful cleanup; concrete target set, F141 done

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

- Target (agreed when promoting): net reduction of at least 300 lines across `src/shell_lex.py` + `src/safety.py` (about 10%), measured before/after with `wc -l`. Run before the git-history risk category task so both edits to `src/safety.py` do not collide.

---

### 🎯 [NEXT] F161: Require explicit confirmation for Git history-changing commands

> - **Depends on:** `F143`

- Bump: `MINOR`
- Affected files/symbols: `src/safety.py` (`RISK_RULES`, `summarize_script_actions()`), `agents/run.md` and `agents/run-api.md` only if wording needs it, `README.md`, `tests/test_safety.py`.
- `git commit` currently matches no `RISK_RULES` entry, so START STEP is accepted with Enter. Add a category `git-history` ("Git history change") requiring explicit `y`, matching `git` (including `-C <dir>` and other leading global options) followed by any history-affecting subcommand: `commit`, `tag` (create), `merge`, `cherry-pick`, `revert`, `am`, `stash`, `notes`, `replace`, `reflog expire`, `gc --prune`, `update-ref`, `symbolic-ref`, `branch` (create/rename/delete), `switch -c`, `checkout -b`. Read-only forms (`git log`, `git status`, `git diff`, `git branch --list`, `git tag -l`) stay silent. Existing `git-destructive` and `git-push` categories keep priority. Keep matching coarse and fail-closed per the shell-analysis constraints in `AGENTS.md`; do not grow the lexer.
- Acceptance criteria:
  - Tests cover each listed command, `git -C` prefix, a chained `git add && git commit`, and read-only forms staying clean; the category is disableable via `safety_disable`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F159: Add auto-confirm settings for START STEP and END STEP cards

> - **Depends on:** `F158`

- Bump: `MINOR`
- Affected files/symbols: `src/config.py` (`_SETTING_SPECS`; keep all new keys out of `PROJECT_SETTING_ALLOWLIST`), `src/header.py`, `src/ui_prompt.py` (`confirm_execution()`, `offer_clipboard_copy()` and the END STEP flow), `src/safety.py` (risk category names), `src/runner.py`, `README.md`, `tests/test_ui_prompt.py`, `tests/test_cli.py`.
- Today only the per-invocation `-y` / `--yes` flag and `RUN_BLOCK_APPROVE_CMD` skip the prompts; no persistent setting exists. Add three independent settings (env, user config; default keeps current behavior):
  - `auto_confirm_start` (`RUN_BLOCK_AUTO_CONFIRM_START`, `off` | `clean`, default `off`): with `clean`, START STEP with no safety findings starts without the Enter press; the card is still rendered.
  - `auto_confirm_allow` (`RUN_BLOCK_AUTO_CONFIRM_ALLOW`, comma-separated risk categories such as `git-history,git-push`, default empty): findings in listed categories are still shown on the card but no longer require an explicit `y`; with `auto_confirm_start=clean` such a step also starts without Enter. Unknown names fail explicitly in `--config`. `unicode-spoof` can never be allowed. This differs from `safety_disable`, which hides the category entirely.
  - `auto_confirm_end_bytes` (`RUN_BLOCK_AUTO_CONFIRM_END_BYTES`, integer, `0` = off, default `0`): END STEP output handoff is confirmed automatically when the payload is at most this many bytes; larger payloads keep the manual prompt, and above `large_output_bytes` (`F158`) the explicit `y` stays. The effective limit is `min(auto_confirm_end_bytes, large_output_bytes)`.
- Never auto-confirm START STEP when: a finding outside `auto_confirm_allow` exists, a step conflict exists, or the script has a syntax error.
- Verify and document whether the END STEP prompt exists in `--json-out` mode (`run_step_json_out()`, `strict`) and apply the end budget there as well.
- Acceptance criteria:
  - Tests cover each setting, every exclusion above, the `min()` rule, and unchanged behavior with defaults and with `-y`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F160: Auto-append conflicting step when reopening a session

> - **Depends on:** `F159`

- Bump: `MINOR`
- Affected files/symbols: `src/runner.py` (`_detect_step_conflict()`, `_resolve_step_conflict()`), `src/ui_dialogue.py`, `src/config.py`, `src/header.py`, `README.md`, tests.
- When a step is run on a reopened session and its label already exists (conflict), resolve it automatically as `Append as <next label>` instead of asking. If the block already targets the correct next step there is no conflict and nothing is appended. New setting `auto_append` (`RUN_BLOCK_AUTO_APPEND`, default `true`); `false` restores the current Append / Overwrite choice. Overwrite stays reachable manually.
- Acceptance criteria:
  - Tests: conflict + `auto_append=true` appends without a prompt; correct next step runs unchanged; `false` keeps the dialogue; `-y` path stays consistent with it.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F156: Execute proposed fix steps and write --json-out for --fix

> - **Depends on:** `F155`

Problem: `--propose --fix-target` materializes `fix.py` with outcome `proposed`, but `run --fix` still takes the patch from stdin, and `--json` / `--json-out` / `--expect-sha256` apply only to `<session>/<step>` blocks. Impact: a driver cannot approve and execute a proposed fix step through the JSON contract.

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

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`src/ui.py`: `START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.
