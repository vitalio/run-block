### 🔎 [REVIEW] B62: Make p edit the existing prompt on START SESSION and step cards instead of appending

> - **Note:** p on START SESSION edits the root user Prompt part in place (prefilled, empty save removes it, unchanged save writes nothing); NOT RUN / SYNTAX ERROR / END STEP edit and copy prompt.md without touching out

- Problem: on `START SESSION`, `NOT RUN`, and `SYNTAX ERROR` (inline cards and the fullscreen view) `p` opens an empty temporary file and appends the saved text — into the root `Prompt` part of `<session>/0` for `START SESSION`, into `<step>/out` for step cards — so the current prompt can never be edited and each press stacks more text.
- `START SESSION` (inline card and fullscreen `Step 0`): `p` opens the editor prefilled with the current text of the trailing root user `Prompt` part; the saved text replaces that part's content in `<session>/0` and `0.raw`; an empty save removes the part; an unchanged save writes nothing; the `0.orig` backup is still written once. Upstream (non-user) `Prompt` parts are neither edited nor shown in the editor.
- `END STEP`, `NOT RUN`, `SYNTAX ERROR` (inline, fullscreen, and the head card reopened after `run -i`): `p` always edits `<step>/prompt.md` (create, edit, remove on empty save); `<step>/out` is never modified; clipboard copy and model handoff on all these cards send `out` plus `prompt.md`.
- Keep the create/edit/remove-on-empty `prompt.md` logic in one function (currently duplicated in `edit_step_prompt` and `_edit_step_prompt_file`).
- Affected: `src/ui_prompt.py` (`_prompt_append_text`, `append_note_to_file`, `edit_step_prompt`, `offer_clipboard_copy`, `is_end_box` checks), `src/ui_artifacts.py` (`_prompt_artifact`), `src/ui_sections.py` (`_edit_step_prompt_file`), `src/bundle_parse.py` (read/replace of the root user `Prompt` part next to `inject_embedded_prompt`), `README.md` (`p` rows in Prompt Action Keys and the card table).
- Bump: PATCH

Acceptance criteria:
- After saving a prompt on `START SESSION`, pressing `p` again shows the same text; the edited text replaces the previous one instead of being appended (tests for boundary-framed and plain bundles).
- An empty save removes the user `Prompt` part; upstream parts stay unchanged.
- On `NOT RUN` and `SYNTAX ERROR`, `p` edits `prompt.md`, `out` stays byte-identical, and the copied payload includes `prompt.md`.
- `README.md` describes the new behavior.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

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

---

### ⚪ [NEW] B63: Render prompt.md on NOT RUN and SYNTAX ERROR inline cards

Problem: only the END STEP inline card body (_build_end_step_lines in src/ui.py) renders the step Prompt section and counts prompt.md in its stats; NOT RUN and SYNTAX ERROR cards now let p edit <step>/prompt.md and send it with the copied output, but the card shows neither the prompt text nor its size. Impact: the operator cannot see what will be sent with the output without opening the editor or the fullscreen view.
