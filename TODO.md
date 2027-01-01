### 🔎 [REVIEW] F202: Add RUN_BLOCK_STEP_EDITOR and RUN_BLOCK_STEP_PROMPTS settings

> - **Note:** Settings step_editor and step_prompts added; consumption is F203

Add the two settings from `docs/adr/0007-non-interactive-step-execution.md` (points 2-4): values `on` (default) and `off`/`inherit`, normal `env > user config > default` precedence, not in the project allowlist.

Acceptance criteria:
- Both settings are resolved through the settings table, listed in the `--help` tables and in the `README.md` Environment reference.
- Project `.run-block.json` cannot set either one (test).
- Verification commands from `AGENTS.md` pass.

- Bump: MINOR

---

### 🔎 [REVIEW] F201: Give every step /dev/null as stdin in all modes

> - **Note:** Steps always get /dev/null as stdin; executor no longer opens /dev/tty for the child

Implement point 1 of `docs/adr/0007-non-interactive-step-execution.md`: the child always gets `subprocess.DEVNULL` as `stdin`; the PTY stays for output only and the runner stops opening `/dev/tty` for the child.

Acceptance criteria:
- A step on a TTY, with `--headless`, and with `--json` reads EOF from `stdin` (tests cover each path).
- No `/dev/tty` handle is opened or leaked by the step executor.
- Interrupt handling and terminal foreground behavior are unchanged.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

---

### 🔎 [REVIEW] F203: Export non-interactive editor and prompt defaults to step environments

> - **Depends on:** `F202`
> - **Note:** Defaults injected before scrub_child_env for all modes; tests added

Inject the child environment defaults from `docs/adr/0007-non-interactive-step-execution.md` before `scrub_child_env`: `GIT_EDITOR`/`GIT_SEQUENCE_EDITOR=true`, `EDITOR`/`VISUAL=false` (setting `RUN_BLOCK_STEP_EDITOR`), and `GIT_TERMINAL_PROMPT=0`, `DEBIAN_FRONTEND=noninteractive`, `PIP_NO_INPUT=1`, `GIT_SSH_COMMAND="ssh -o BatchMode=yes"` (setting `RUN_BLOCK_STEP_PROMPTS`; operator-exported values win; SSH default only when `GIT_SSH_COMMAND` and `GIT_SSH` are unset).

Acceptance criteria:
- A step sees the defaults in every sandbox mode, including `off`, and in TUI, `--headless`, and `--json` runs (tests).
- `inherit`/`off` leaves the parent environment untouched (tests).
- An operator-exported value is not overwritten for the prompt variables (tests).
- Verification commands from `AGENTS.md` pass.

- Bump: MINOR

---

### 🎯 [NEXT] L14: Document non-interactive steps in embedded run rules

> - **Depends on:** `F201`, `F203`

Add one short item to `agents/run.md` and `agents/run-api.md` matching `docs/adr/0007-non-interactive-step-execution.md`: a step has no input (`stdin` is empty), interactive programs get EOF and usually exit silently with status `0`, so call them in a non-interactive form (`sqlite3 db "SQL"`, `python3 -c`, `python3 file.py`); editors and credential prompts fail or are skipped. Keep both files aligned per `AGENTS.md`.

- Bump: PATCH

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
