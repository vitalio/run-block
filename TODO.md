### 🔎 [REVIEW] F199: Mark operator-declined steps with a fixed reason prefix

> - **Note:** Operator-declined reasons now carry a fixed rejected prefix; custom notes follow as rejected: <note>

Problem: custom operator notes (`--reject -m`, a `RUN_BLOCK_APPROVE_CMD`
reject note, and an interactive `reject_msg`) reach the model verbatim in the
`[<session>/<step>] NOT RUN: <reason>` tool result, so the tool-call rule
cannot tell an operator-declined step from a system `NOT RUN` reason.

Acceptance criteria:
- The reason of every operator-declined step starts with `rejected` or
  `aborted by user`; a custom note follows the prefix as `rejected: <note>`.
- Default reasons (`rejected`, `aborted by user...`,
  `rejected by RUN_BLOCK_APPROVE_CMD`) stay unchanged.
- System `NOT RUN` reasons (parse errors, conflicts, empty script, session
  state, every `--fix` failure including `STOP --fix`) stay unchanged.
- Tests cover `--reject -m`, an approve-command reject note, and an
  interactive reject; `test_reject_proposed_then_not_proposed` is updated.
- `README.md` is synced where it describes these reasons.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### 🎯 [NEXT] L11: Refine the tool-call rule for clients that allocate steps themselves

> - **Depends on:** `F198`, `F199`
> - **Note:** changes requested: declined-step item misses operator-supplied reject reasons; completion item still tells the model to count steps; no test guards the new API rule wording

Observations from a tool-call client that delivers `agents/run-api.md` through `run --show --system --transport api_tool` and proposes steps via `run --propose --json`.

- Step numbering: in the tool transport the client never passes a step number (`--propose` allocates it), yet the rule teaches the model to track and increment numbers from `Next-Block`; possibly only the result ref and its use in `fix_target` matter.
- Leftovers from the manual mode, such as the mention of calling `--done`, may not fit the tool transport.
- The rule does not say what the tool result looks like when the operator rejects or cancels a step, so the model may not know how to proceed after it.

- Bump: PATCH

Agreed (step numbering): in `agents/run-api.md` the model no longer counts steps from `Next-Block`; it takes the step ref from the `[<session>/<step>]` header of each tool result and uses it only in `fix_target` (targeting the latest fix slot when chaining), normal steps leave `fix_target` unset because `--propose` allocates the number, and the fix-slot rules and the 2-attempt limit stay. `agents/run.md` keeps its numbering text because manual mode writes the ref into the block header; this is an accepted exception to updating both files together, since only how the model learns the number changes, not the numbering scheme.

Agreed (completion): in the "Session completion" item of `agents/run-api.md` the words "or call `--done`" are removed; the item keeps only "do not invoke the tool and end the final reply with the standalone `[<session>] DONE` line". `agents/run.md` is unchanged.

Agreed (declined steps): `agents/run-api.md` gains one item: a `[<session>/<step>] NOT RUN: <reason>` tool result means the operator did not run the step (default reasons `rejected` or `aborted by user`); it is neither an execution failure nor a reason for `fix_target`; the model never resends the declined script unchanged, takes a clear reason into account in the next step, and when the reason is unclear replies without a tool call and asks why the step was declined. `agents/run.md` is unchanged.

Acceptance criteria:
- `agents/run-api.md` reflects the three agreed items above; `git diff -- agents/run.md` is empty.
- The "Embedded execution rules" statement in `AGENTS.md` no longer contradicts the transport-specific differences above: the shared numbering scheme, `--fix` constraints, and the `[<session>] DONE` marker stay aligned in both files, while how the model learns the step ref, the `--done` wording, and the declined-step item may differ per transport.
- Tests that assert the embedded rule text are updated to the new wording.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

Refined (declined steps, agreed): the item covers only `NOT RUN` results whose reason starts with `rejected` or `aborted by user`; other `NOT RUN` results (such as a failed patch or `STOP --fix`) keep following the `fix_target` rules.

- Review (a5ba917 — changes requested):
  - Delivered & verified:
    - `agents/run-api.md` "Step refs" item replaces Next-Block counting; fix-slot chaining and the 2-attempt limit are kept.
    - "Session completion" no longer mentions `--done`; `git diff -- agents/run.md` is empty.
    - The `AGENTS.md` "Embedded execution rules" statement lists the allowed per-transport differences.
    - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass (509 tests).
  - To fix:
    1. `agents/run-api.md` "Declined steps": operator reasons passed through `--reject -m` reach the model as-is (`src/json_api.py` sets `note = reason or "rejected"`; `tests/test_json_api.py` `test_reject_proposed_then_not_proposed` expects `[s1/1] NOT RUN: too risky`), and `RUN_BLOCK_APPROVE_CMD` / `confirm_execution` notes in `src/ui_prompt.py` / `src/runner.py` can be custom too. These declined steps do not start with `rejected` or `aborted by user`, so the rule sends them to the `fix_target` rules, and the agreed "take a clear reason into account" case never applies. Acceptance: every operator-declined `NOT RUN` result the tool transport can produce (default reasons and custom reject notes) is identified as declined, and the failed-patch / `STOP --fix` exclusion still holds.
    2. `agents/run-api.md` "Session completion" still says "continuing sequentially from `<session>/<last_step + 1>`", which contradicts "never count steps yourself" in "Step refs". Acceptance: the API rule nowhere tells the model to compute a step number (`agents/run.md` stays unchanged).
    3. Tests: no test checks `EMBEDDED_RULE_API` wording (`tests/test_bundle_parse.py` checks only `EMBEDDED_RULE_BASH`). Acceptance: a domain test checks that the API rule has the step-refs and declined-steps items, does not mention `--done` or `last_step + 1`, and keeps lines within 80 columns.

- Decided (review item 1): an operator-declined step is identified by the
  `rejected` / `aborted by user` reason prefix, which F199 guarantees.
- Moved (review item 3): the `EMBEDDED_RULE_API` wording test is F200.

Agreed (cleanup, from a tool-call client review):
- Leftovers: in `agents/run-api.md` the numbering section heading becomes
  "Step refs & `fix_target`", the raw-script item forbids Markdown fences
  and heredoc wrappers without naming `RUN_BLOCK` / `RUN_FIX`, and the
  sentence about invoking `run <session>/<step>` or passing `-y` / `--yes`
  is dropped.
- `text` contents: in both rule files the `--fix` / `fix_target` item states
  that `text` holds the script of the targeted step or fix slot.
- Attempt counting: in both rule files the 2-attempt limit counts
  consecutive failed fix slots of the same base step; a successful slot
  resets the count, and aborted or interrupted slots do not count.
- The "Embedded execution rules" statement in `AGENTS.md` also lists the
  invocation syntax as a transport mechanic that may differ.
- Acceptance (replaces "`git diff -- agents/run.md` is empty"): in
  `agents/run.md` only the `text` and attempt-counting clarifications
  change; its numbering and session completion items stay unchanged.

---

### 🎯 [NEXT] F200: Guard the tool-call rule wording with a test

> - **Depends on:** `L11`

Problem: no test checks the `EMBEDDED_RULE_API` wording; only
`EMBEDDED_RULE_BASH` is guarded in `tests/test_bundle_parse.py`.

Acceptance criteria:
- A domain test checks that `EMBEDDED_RULE_API` has the "Step refs" and
  "Declined steps" items, does not mention `--done` or `last_step + 1`, and
  keeps every line within 80 columns.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

---

### ⚪ [NEW] L12: Simplify the wording of the embedded execution rules

Problem: `agents/run.md` and `agents/run-api.md` use all-caps headings and
emphasis and long sentences with nested parentheses (for example, the
batching item mixes the script line limit, output tokens, step splitting,
and the parallel-call ban in one sentence); a tool-call client reported the
rules as hard to read.

Draft scope: short separate items without all-caps emphasis, keeping every
requirement; tests that assert the rule wording need a matching update.

- Bump: PATCH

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
