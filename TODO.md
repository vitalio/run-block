### 🔎 [REVIEW] F193: Interrupt a running step on SIGINT without losing the captured output

> - **Note:** SIGINT stops the step process group via SIGINT/SIGTERM/SIGKILL ladder (interrupt_grace_ms); outcome interrupted with captured output in END STEP and JSON

Problem: a tool bridge stops a hung step by sending SIGINT only to the `run`
process of the step, not to the terminal process group. The step child is
spawned by `subprocess.Popen` in `_StepExecution` (`src/runner.py`) without its
own process group, so its processes get no signal. With `--json-out` only
`KeyboardInterrupt` is caught (`src/json_api.py`), and the document records
`aborted` without the execution result.

Required behavior:
- The step runs in its own process group. While the step runs, that group is
  the terminal foreground group (`tcsetpgrp`) when the child inherits the TTY,
  so steps reading the terminal do not get `SIGTTIN`; the terminal foreground
  is handed back to `run` after the step.
- On the first SIGINT during execution `run` sends SIGINT to the step group,
  then after the grace period SIGTERM, then after the same period SIGKILL. A
  second SIGINT skips the grace period.
- Grace period setting `interrupt_grace_ms` / `RUN_BLOCK_INTERRUPT_GRACE_MS`
  in `_SETTING_SPECS` (`src/config.py`): non-negative integer, one canonical
  default of 3000; `0` means SIGKILL immediately. It is not added to
  `PROJECT_SETTING_ALLOWLIST` (a project `.run-block.json` cannot set it).
- New step outcome `interrupted` (exit code 130) in `STEP_OUTCOMES`
  (`src/session_meta.py`), distinct from `failed` and `aborted`. It is recorded
  when `run` received SIGINT during execution or the step ended by SIGINT.
  Stats, `inspect_cmd.py`, `fix.py`, `ui_layout.py`, and `ui_ribbon.py` show it.
- `END STEP` shows the output captured so far and is confirmed as usual;
  `auto_confirm_end_bytes` never auto-confirms an interrupted step.
- `--json-out` and `--json` carry `outcome: "interrupted"` and the captured
  output (`step_result_doc` in `src/json_api.py`).
- SIGINT at `START STEP` or the reopen card cancels as Ctrl+C does today
  (`not-run`). SIGINT at `END STEP` confirms the handoff like Enter.
- `--help` (`src/header.py`) and `README.md` (options and settings tables)
  document the SIGINT behavior, the grace setting, and the process-group
  limitation (processes that call `setsid` leave the group).

Acceptance criteria:
- A step `sleep 300` run interactively with `--json-out` stops within the
  grace period after `kill -INT <run pid>`; no `sleep` process survives,
  `END STEP` shows, and the JSON has `outcome: "interrupted"` and the output.
- The same holds with `--headless --json`, without the card.
- A second SIGINT skips the grace period; `interrupt_grace_ms=0` kills at once.
- A step reading the inherited terminal still works interactively.
- Unit tests cover the outcome, the JSON documents, the END STEP auto-confirm
  exclusion, and the allowlist exclusion, using a small grace value.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

---

### 🎯 [NEXT] F188: Remove internal paths and names from the full history

> - **Depends on:** `F187`

Problem: earlier commits (messages, diffs, tags, or author data) contain absolute home-directory paths and names of internal tools or hosts that must not be published.

Outcome: the full history of every ref and tag contains no absolute home-directory paths and no names of internal tools or hosts; remaining commit content is unchanged apart from neutral replacements, and release tags still point to equivalent commits. The rewritten history needs explicit owner approval before any force-push.

Acceptance criteria:
- `git log --all -p --format="%an %ae %cn %ce%n%B"` and `git for-each-ref --format="%(contents)"` show no absolute home-directory paths and no internal tool or host names.
- Tags match the rewritten commits and the build still verifies.

Agreed scope (paths): every absolute home-directory path form found in history is replaced with a neutral placeholder, including the real developer username, the generic example users, and the truncated `/Users/me` forms, across all commit messages, diffs, and tag messages. The current tree must stay clean as well, including archived task cards that quote such paths.
Author and committer identity stay unchanged.
Open: the list of internal tool and host names is not yet provided; it is kept outside the repository and the task stays unscoped until it is supplied.

Agreed scope (hosts): the personal SSH host alias used in remote URLs is replaced with a neutral host name everywhere in history; the literal alias is not quoted in this card. Old project names, public API hosts, example hosts, and loopback addresses are not part of the cleanup.

Additional acceptance criteria:
- The personal SSH host alias is replaced by the plain `github.com` host in every remote URL found in history, and the `origin` remote of the working repository uses the same neutral URL.
- The rewrite is prepared in a fresh clone; the working repository is untouched until the owner approves the result.
- For the rewritten HEAD and a sample of rewritten tags, the tree differs from the original only in lines touched by the replacements; the build check and the full test suite pass on them.
- Every rewritten release tag is annotated, points to the rewritten counterpart of its original commit, and matches `VERSION` at that commit.
- The tracked archived task cards in the current tree contain no home-directory paths or the personal host alias.
- The task changes no shipped deliverable, so it needs no version bump or release; the final summary states this.
- Recreating tags and force-pushing happen only after explicit owner approval in the working session; clearing hosting-side caches and forks is out of scope and is listed as a follow-up for the owner.

Agreed scope (names): the owner's list of internal tool names was checked against the full history, ref names, tag messages, and file names with a case-insensitive scan and produced no matches. The worker repeats that scan with the owner-supplied list kept outside the repository and confirms it stays empty after the rewrite.

---

### 🎯 [NEXT] L9: Record the step interruption invariant in AGENTS.md

> - **Depends on:** `F193`

Problem: the JSON runner contract consumed by external frontends (outcome and
output from `--json-out`) gains an interruption path that must survive
refactors and is not inferable from code or help output. Evidence: today with
`--json-out` only `KeyboardInterrupt` is caught (`src/json_api.py`), and the
document records `aborted` without the execution result.

Proposed invariant (one sentence): interrupting a running step never loses the
output captured so far, `interrupted` stays a distinct outcome (neither
`failed` nor `aborted`), and the result of such a step reaches the handoff
(`END STEP` interactively, the document with `--json`); cancellation before
the step starts is not covered by it.

Acceptance criteria:
- `AGENTS.md` states the invariant consistently with F193 as implemented.
- No other `AGENTS.md` statement contradicts it.

---

### ⚪ [NEW] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`, `F168`

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md` and `agents/run-api.md`, which stays as the tool-mode rule for wrappers that bind an external agent to `run` over the `--json` contract), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D8`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec` in `src/sandbox.py`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_sandbox.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⚪ [NEW] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.
