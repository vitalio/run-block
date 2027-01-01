### 🔎 [REVIEW] B67: Align the renumbered-step note with the continue-from rule

> - **Note:** Note tail changed to 'continue sequentially after <new>' in both places; tests updated

Problem: `src/runner.py` (lines 848 and 1026) prints `Note: renumbered from <old> to <new>; continue from <new>.` while `agents/run.md` tells the model to continue sequentially from `<new+1>`. Impact: a model reading both gets contradictory guidance on the next step number after a renumbering.

Decision: the note is wrong, the rule is right (`<new>` is already consumed by the executed block). Embedded rules stay unchanged.

Scope:
- Change the note tail in both places in `src/runner.py` to `continue sequentially after <new>.` (no step arithmetic, so fix labels such as `s1/1_2` and gaps such as `s154/14` -> `s154/10` stay unambiguous).
- Update the expected note text in `tests/test_runner.py` and `tests/test_fix.py`.

Acceptance criteria:
- No `continue from <new>` wording remains in `src/` or `tests/`.
- `python3 build.py && python3 build.py --check` passes.
- `python3 -m unittest discover -s tests` passes.

- Bump: PATCH

---

### 🎯 [NEXT] D17: Design non-interactive step execution (F201)

Goal: decide which measures of F201 to adopt so that a step never waits for user input, and record the decision in `docs/adr/`.

Questions to settle, one at a time:
- `/dev/null` as `stdin` for every step in all modes, and its effect on commands that read from the terminal.
- Non-interactive `EDITOR`, `VISUAL`, `GIT_EDITOR`, `GIT_SEQUENCE_EDITOR`, following the `RUN_BLOCK_PAGER` pattern, including an opt-out.
- `GIT_TERMINAL_PROMPT=0`, SSH batch mode for Git, `DEBIAN_FRONTEND=noninteractive`, `PIP_NO_INPUT=1`.
- Interaction with the nested-run guard, the sandbox environment scrubbing, and `--headless` / `--json` behavior.

Acceptance criteria:
- An ADR `docs/adr/NNNN-<slug>.md` records context, decision, rejected alternatives, and consequences.
- F201 is broken down into `F` tasks for the code changes and a dependent `L` task for the `agents/run.md` and `agents/run-api.md` item.

---

### ⚪ [NEW] F201: Make step execution non-interactive so steps never wait for user input

> - **Depends on:** `D17`

Problem: on a TTY a step inherits the operator terminal as `stdin`, while
`--headless` and `--json` steps get `/dev/null`. Interactive commands (an
observed case: a model started `sqlite3` as an interactive REPL; also
editors and credential or confirmation prompts) hang on a TTY until the
operator interrupts them, and exit silently on EOF without a TTY. Steps
have no timeout, and the model never sees the prompt it is waiting on.

Principle: a step never receives user input and always runs autonomously.

Candidate measures (the planner confirms or rejects each one):
- Give every step `/dev/null` as `stdin` in all modes.
- Export non-interactive `EDITOR`, `VISUAL`, `GIT_EDITOR`, and
  `GIT_SEQUENCE_EDITOR` to child steps, following the `RUN_BLOCK_PAGER`
  pattern (including an opt-out).
- Export `GIT_TERMINAL_PROMPT=0`, an SSH batch mode for Git, and
  `DEBIAN_FRONTEND=noninteractive` and `PIP_NO_INPUT=1` to child steps.

Rejected alternatives: a safety scanner finding for bare REPL invocations
(a growing heuristic list), a step timeout or idle watchdog (cannot tell
waiting for input from long computation on a PTY), and `CI=1` (changes
tool and test behavior beyond input handling).

Outcome: a breakdown into `F` tasks for the code changes and a dependent
`L` task for a short item in `agents/run.md` and `agents/run-api.md` that
matches the implemented behavior.

- Bump: MINOR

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
