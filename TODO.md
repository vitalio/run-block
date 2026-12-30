### 🔎 [REVIEW] F188: Remove internal paths and names from the full history

> - **Depends on:** `F187`, `L9`
> - **Note:** Review passed: real username and SSH host alias removed from full history; owner confirmed the generic me user is the accepted placeholder; 221 annotated tags match VERSION and remote; origin uses github.com; build check and 507 tests pass; tree parity against the original history not verifiable after rewrite; no release (no shipped deliverable changed)

Problem: earlier commits (messages, diffs, tags, or author data) contain absolute home-directory paths and names of internal tools or hosts that must not be published.

Outcome: the full history of every ref and tag contains no absolute home-directory paths and no names of internal tools or hosts; remaining commit content is unchanged apart from neutral replacements, and release tags still point to equivalent commits. The rewritten history needs explicit owner approval before any force-push.

Acceptance criteria:
- `git log --all -p --format="%an %ae %cn %ce%n%B"` and `git for-each-ref --format="%(contents)"` show no absolute home-directory paths and no internal tool or host names.
- Tags match the rewritten commits and the build still verifies.

Agreed scope (paths): every absolute home-directory path form found in history is replaced with a neutral placeholder, including the real developer username, the generic example users, and the truncated macOS home-directory forms, across all commit messages, diffs, and tag messages. The current tree must stay clean as well, including archived task cards that quote such paths.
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

Owner answer: no separate list of internal tool names exists, so the name scan is not repeated; the earlier scan of the full history found no matches.

- Review (917f7d4 — changes requested):
  - Delivered & verified:
    - The real developer username no longer appears in any commit message, diff, identity field, or tag message.
    - The personal SSH host alias is gone: the only SSH remote form in history is `git@github.com:`, and `origin` uses `git@github.com:vitalio/run-block.git`.
    - All 221 `v*` tags are annotated, match `VERSION` at their commits, and match the remote tag set. No `refs/original` or stash refs remain.
    - The current tree has no home-directory paths. `python3 build.py && python3 build.py --check` passes, and `python3 -m unittest discover -s tests` passes all 507 tests.
  - To fix:
    1. Some home-path forms were not replaced. Scanning `git log --all -p --format="%an %ae %cn %ce%n%B"` with `grep -oE '/(home|Users|root)/[A-Za-z0-9._-]+'` finds 85 hits for the generic `me` user under the Linux home root and 30 hits under the macOS home root. They are spread over 26 commits on `main` (`git log --all -G` with the same pattern), mainly in the following places:
       - `tests/test_safety.py` env-prefix fixtures (B45, F137, removed later in F187 work).
       - The kv-wrap `Workdir:` fixture in `tests/test_ui.py` (B28 and v0.22.9 era).
       - The F187 and B65 review cards in `TODO.md` and `TODO_ARCHIVE.md`.
       - The earlier scope text of this card.
       Replace every such form with a neutral placeholder across all commits, in the same way as the real username. Acceptance: the scan above prints nothing for every ref and tag.
    2. Do not quote these literal forms again in this card, in task notes, or in commit messages. Otherwise each new commit brings them back.
    3. Check the other acceptance criteria again on the new rewrite:
       - Tags are annotated, point to the rewritten commits, and match `VERSION`.
       - Tree-diff parity for HEAD and a sample of tags.
       - The build check and the full test suite pass.
       - `origin` uses the neutral URL.
       The second force-push needs explicit owner approval again.

- Owner decision (review follow-up): the generic `me` user under the Linux and macOS home roots is the accepted neutral placeholder and may remain in history; the changes-requested block above is withdrawn.

---

### 🎯 [NEXT] L10: Allow Esc to ask before leaving the fullscreen view

> - **Depends on:** `F188`

Role: law.

Problem: the owner agreed that `Esc` at the top level of the fullscreen view asks for confirmation to leave it, but `AGENTS.md` (Confirmation rules) states that `Esc`, `i`, and EOF never prompt.

Evidence: `AGENTS.md` "Confirmation rules"; `docs/adr/0004-two-card-tui-layout.md` items 2 and 6 say `Esc` never leaves the view.

Proposed invariant (one sentence): in the fullscreen view `Esc` first closes the innermost open layer and, only when nothing is left to close, asks the same leave confirmation as `q` / `Ctrl+C`, while `i` and EOF still never prompt.

Acceptance criteria:
- The `AGENTS.md` confirmation rule no longer contradicts the agreed `Esc` behavior and keeps `i` and EOF prompt-free.

---

### 🎯 [NEXT] F198: Leave the fullscreen view with Esc after a confirmation

> - **Depends on:** `L10`

Outcome: in the fullscreen view `Esc` closes one layer at a time (expanded panel, cursor or part subview, search, `g` prompt, modal confirmation) and, at the top level with nothing left to close, asks the leave confirmation; confirming leaves exactly like `q` / `Ctrl+C` (back to the live inline card of the session head).

Agreed behavior:
- The leave confirmation text becomes `Leave fullscreen view?` and is shared by `Esc`, `q`, and `Ctrl+C`; no confirmation text contains the word `TUI`.
- Inside the leave confirmation `y` / `Enter` leave and `Esc` (and any other key) stays, so a double `Esc` never exits.
- `i` and EOF behavior is unchanged.

Affected: `LEAVE_CONFIRM` in `src/ui_sections.py`, the key loop in `src/ui_ribbon.py`, `tests/test_ui_layout.py`, `tests/test_ui_ribbon.py` (or the test module covering the loop), the `Esc` rows of the key table in `README.md`, and a revision note in `docs/adr/0004-two-card-tui-layout.md` (items 2 and 6).

Acceptance criteria:
- Tests cover: `Esc` with an expanded panel or open search only closes it; `Esc` at the top level shows `Leave fullscreen view?`; `Esc` inside that confirmation stays; `y` / `Enter` leave; `q` / `Ctrl+C` show the same text.
- `grep -rn "TUI?" src` finds no confirmation text.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### 🎯 [NEXT] L11: Refine the tool-call rule for clients that allocate steps themselves

> - **Depends on:** `F198`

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
