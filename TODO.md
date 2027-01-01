### 🔵 [WIP] F204: Default auto_append to false so existing steps show conflict card

> - **Note:** Implemented default auto_append=false across src/config.py, src/header.py, README.md, tests/helpers.py, tests/test_config.py, and tests/test_runner.py; rebuilt and checked run. Awaiting decision on unrelated TestStepInterrupt failures (reproduced with RUN_BLOCK_AUTO_APPEND=0) before install/commit/REVIEW handoff.

- Bump: MINOR

Change the default value of the `auto_append` (`RUN_BLOCK_AUTO_APPEND`) setting in `src/config.py` from `"true"` to `"false"`. When a submitted block targets a step label that already exists, `src/runner.py` should show the interactive conflict card (`Copy existing output? [Y/n] · a(ppend)/o(verwrite)/...`) by default so users can copy existing output without re-running the step, while keeping opt-in auto-append available via `RUN_BLOCK_AUTO_APPEND=1` or `"auto_append": true`.

Affected files/symbols:
- `src/config.py` (`auto_append` setting default in the settings table)
- `src/runner.py` (uses `auto_append_enabled()` at the conflict check)
- `README.md` (`RUN_BLOCK_AUTO_APPEND` default documentation)
- `tests/test_runner.py` (update/verify auto-append default and opt-in/opt-out tests)

Acceptance criteria:
- `auto_append` defaults to `"false"` (`auto_append_enabled()` returns `False` when unset).
- Re-running an existing step label with an interactive TTY opens the conflict card instead of silently appending as the next free step.
- Explicitly setting `RUN_BLOCK_AUTO_APPEND=1` / `true` or `"auto_append": true` in config preserves automatic appending without prompting.
- `README.md` documents `false` as the default for `RUN_BLOCK_AUTO_APPEND`.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🔎 [REVIEW] B68: TestStepInterrupt SIGINT tests exceed 5s elapsed limit

> - **Note:** Keep full grace on SIGINT/SIGTERM, retry SIGKILL every 0.1s until EOF without early wait, and stabilize TestStepInterrupt SIGINT tests with regression test

- Bump: PATCH

Problem:
- In `tests/test_runner.py` (`TestStepInterrupt`), `test_sigint_to_run_stops_the_step_group_and_keeps_output` fails consistently (~5.02-5.06s vs `< 5.0s` with `RUN_BLOCK_INTERRUPT_GRACE_MS=5000`) and `test_signal_ladder_escalates_past_ignored_signals` (`grace 0 kills at once`) fails intermittently waiting out `sleep` (~30.03s on `sleep 30`, reproduced at ~2.04-2.06s on `sleep 2`) because `kill -INT "$PPID"` runs immediately before `sleep 30`.
- Under `GNU bash 3.2.57` on macOS, the shell leader exits on `SIGINT` or `SIGKILL` (`Z` / `<defunct>`), while the concurrently forked `sleep` child can survive in the same process group (`PPID=1`, state `S`/`S+`) and keep the stdout/stderr pipe open.
- In `src/runner.py` (`_StepExecution._escalate` and `_StepExecution._wait_child`), once the final `SIGKILL` stage runs, `_kill_deadline` is set to `None` and `select.select` waits indefinitely for pipe EOF before calling `self.proc.wait(...)`. A surviving descendant therefore keeps `run` waiting until that child exits on its own.
- Unrelated to `F204` (`auto_append`): `TestStepInterrupt` calls `run_script` directly, and both behaviors reproduce in a standalone `bash` script outside `run-block`.

Affected files/symbols:
- `src/runner.py` (`_StepExecution._escalate`, `_StepExecution._signal_group`, `_StepExecution._wait_child`)
- `tests/test_runner.py` (`TestStepInterrupt`: `test_sigint_to_run_stops_the_step_group_and_keeps_output`, `test_signal_ladder_escalates_past_ignored_signals`, plus a regression test for a descendant surviving the initial `SIGKILL`)

Changes:
- In `src/runner.py`, keep the full `interrupt_grace_ms` delay between `SIGINT`, `SIGTERM`, and `SIGKILL` even if the process-group leader (`self.proc`) has already exited (preserving the documented contract and descendant cleanup window).
- In `src/runner.py`, after reaching the final `SIGKILL` stage, keep re-sending `SIGKILL` to the step process group on a short fixed interval (~50-100 ms, matching the existing `0.1` wait timeout in `_wait_child`, rather than `_grace_s`) until the output pipe reaches EOF, so neither `grace=0` nor large `grace` values block indefinitely.
- In `src/runner.py`, keep calling `self.proc.wait()` / `poll()` only after output EOF (do not reap the zombie leader before the `killpg` loop ends), so its PID cannot be reused while `os.killpg(self.proc.pid, signal.SIGKILL)` may still run.
- In `tests/test_runner.py`, send `SIGINT` from a background subshell after a short pause (matching `test_stopped_step_is_continued_and_stops_within_grace`) so the existing tests verify stopping an already-running `sleep 30` rather than racing `fork()` against `killpg()`, and add a targeted test confirming that a descendant surviving the initial `SIGKILL` is still stopped promptly.

Acceptance criteria:
- On `SIGINT` and `SIGTERM` stages, the full `interrupt_grace_ms` delay is preserved even after the step leader exits while descendants still hold the output pipe open.
- Reaching the final `SIGKILL` stage in `_StepExecution` keeps re-sending `SIGKILL` to the step process group at a short fixed interval (independent of `_grace_s`) until output EOF instead of clearing `_kill_deadline` to `None` and blocking indefinitely in `select.select`.
- `self.proc` is not reaped (`wait()` / `poll()`) while `killpg` retries may still be sent for `self.proc.pid`.
- `test_sigint_to_run_stops_the_step_group_and_keeps_output` and `test_signal_ladder_escalates_past_ignored_signals` trigger `SIGINT` after the target child is running and pass consistently within their elapsed bounds.
- A unit test covers a descendant surviving the initial `SIGKILL` (or simulated re-signal path) and confirms the step finishes as `interrupted` with exit code `130` promptly.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ⚪ [NEW] D18: Design handling of deletions under /tmp in the fs-destructive risk rule

Goal: decide whether the `fs-destructive` risk rule should stop asking for confirmation on deletions whose target is a temporary directory, and record the decision in `docs/adr/`.

Context: the rule in `src/safety.py` matches `rm -r`/`rm -f`, `shutil.rmtree(`, `os.remove(`, `os.unlink(`, `os.rmdir(`, `dd of=`, `mkfs`, `shred`, and `fdisk` regardless of the target path, so cleaning up a temporary file created by the same step still requires explicit confirmation. `docs/adr/0006-risk-triage-session-lifecycle-and-bundle-transport.md` prefers coarse fail-closed rules over path-aware heuristics; real isolation comes from the OS sandbox.

Questions to settle, one at a time:
- Keep the rule as is (the cost of a coarse rule).
- Narrow exemption: literal targets under `/tmp/` only, with no variables, substitutions, or `..` components, and how it stays consistent with ADR 0006.
- Rely on the existing `safety_disable` / `safety_rules` operator settings instead.
- Guidance in `agents/run.md` and `agents/run-api.md` asking models to clean up only their own temporary files and only when needed.
- Confirm from a concrete session which deletions trigger the prompt most often before choosing.

Acceptance criteria:
- An ADR `docs/adr/NNNN-<slug>.md` records context, decision, rejected alternatives, and consequences (or the decision is appended to ADR 0006 when it only refines the scanner rule).
- The decision is broken down into `F` tasks for code changes and a dependent `L` task for any rule text change, or recorded as no change.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`, `F168`
> - **Note:** Design tasks parked by owner decision

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⏸️ [HOLD] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`
> - **Note:** Design tasks parked by owner decision

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md` and `agents/run-api.md`, which stays as the tool-mode rule for wrappers that bind an external agent to `run` over the `--json` contract), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⏸️ [HOLD] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`
> - **Note:** Design tasks parked by owner decision

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⏸️ [HOLD] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D8`, `F114`
> - **Note:** Design tasks parked by owner decision

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec` in `src/sandbox.py`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_sandbox.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⏸️ [HOLD] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`
> - **Note:** Design tasks parked by owner decision

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.
