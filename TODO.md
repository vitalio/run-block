### 🔎 [REVIEW] F195: Report the card phase of a running step to the caller

> - **Note:** Phase channel on RUN_BLOCK_PHASE_FD: waiting/running/done NDJSON events for step runs, --reopen, and --start --confirm; docs and tests added

Problem: a caller that runs `run <ref>` on a terminal and waits for it cannot tell whether `run` is waiting for the operator at a card (START STEP, END STEP, reopen, START SESSION) or is executing the step. A tool bridge that marks its terminal tab as "waiting for you" or "running" therefore shows "waiting" for the whole step, and also briefly for cards that are auto-confirmed. Parsing the terminal output of `run` is fragile, since card rendering belongs to `run`.

Decision: `run` reports phase transitions as NDJSON lines on an inherited file descriptor named by `RUN_BLOCK_PHASE_FD=N`. A state file and a hook command were rejected (polling misses short phases; a hook spawns a process per transition and needs the hook allowlist).

Scope:
- Commands: `run <session>/<step>` (including `--fix` and `--json-out`), `run --reopen SESSION`, and `run --start --confirm`.
- Line format: one JSON object per transition, `{"schema": 1, "event": "phase", "phase": "<phase>", "card": "<card>", "ref": "<ref>"}`; `card` is present only for `waiting`.
- Phases: `waiting` (with `card`: `start`, `end`, `reopen`, or `session`), `running`, and `done` (explicit final event). The caller treats EOF without `done` as completion.
- `ref`: the step ref `<session>/<step>` for step runs (also at the reopen card of a step run); the session name for session-level cards (`--start --confirm`, `--reopen`).
- Waiting covers every place the card still needs operator input: modal confirmations, the prompt editor, and the `i(nfo)` view over a card stay inside the current `waiting` and emit no new event.
- Auto-confirmed cards (`auto_confirm_start`, `auto_confirm_reopen`, `auto_confirm_end_bytes`, `-y`, `--headless`) emit no `waiting`.
- Interruption: `Ctrl+C` or `SIGINT` while the step runs moves to `waiting` with `card: end`; cancellation at START STEP, the reopen card, or START SESSION emits `done`. No separate interrupted phase (the outcome stays in `--json-out`).
- Robustness: unset, invalid, closed, or broken descriptors (`EBADF`, `EPIPE`) never affect the step or the exit code; the first write error disables the channel silently. The descriptor is never inherited by the step child or hooks. The setting is read from the environment only (not `.run-block.json`, not `config.json`).
- Compatibility: no version marker; an older `run` writes nothing and the caller falls back to its current behavior.

Affected: `src/ui_prompt.py` (START STEP and END STEP decisions, modal and `i(nfo)` loops), `src/runner.py` (`decide_session_reopen()`, step spawn and interruption path), `src/cli.py` (`--start --confirm`, `--reopen`), `src/header.py` (`--help` environment table), `README.md` (environment table and `--json-out` handoff), `docs/adr/0005-json-runner-contract-and-api-client-extraction.md` (section 5 amendment), tests in `tests/test_runner.py`, `tests/test_ui_prompt.py`, `tests/test_start_confirm.py`, `tests/test_cli.py`.

Acceptance criteria:
- Tests cover the event sequence for: interactive START STEP -> running -> END STEP -> done; auto-confirmed START and END (no `waiting`); `Ctrl+C` during execution (`waiting` `end` after `running`); cancel at START STEP and at reopen (`done`); `--reopen` and `--start --confirm` with the session name as `ref`; modal confirmation and `i(nfo)` emitting no extra events.
- Tests show that an unset, invalid, or closed descriptor and a reader that closes early leave the outcome, exit code, and `<step>/out` unchanged, and that the step child does not inherit the descriptor.
- `RUN_BLOCK_PHASE_FD` is documented in `--help`, `README.md`, and ADR 0005.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

---

### 🎯 [NEXT] F188: Remove internal paths and names from the full history

> - **Depends on:** `F187`, `L9`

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

### ⚪ [NEW] B65: Stabilize the wall-clock bound in the shell lexer scaling test

Problem: `test_cmdsub_compound_quote_barriers_and_deep_nested_arith_subshell_scaling` in `tests/test_shell_lex.py` asserts that planning finishes in under 50 ms of wall-clock time. On a loaded machine it measured about 56 ms once, and the next full run passed. Impact: the suite fails at random, without any code change, and blocks the guarded commit steps.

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
