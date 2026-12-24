### 🔎 [REVIEW] F171: Mark a session as cancelled: cancelled marker, --list/--clean handling, step refusal

> - **Note:** Cancelled session marker with list, JSON and step refusal handling

Affected: `src/session_meta.py` (new `mark_session_cancelled(sdir)` writing a `cancelled` marker file in the session directory, like the step-level `aborted` marker), `src/json_api.py` (`session_record` exposes the cancelled state), `src/inspect_cmd.py` / `src/session_meta.py` (`--list` shows the session as cancelled; `--clean` packs or removes it like an aborted one), `src/runner.py` (running a step on a cancelled session is refused with exit 2 and a clear message, no `SESSION COMPLETED` prompt), `tests/test_session_meta.py`, `tests/test_runner.py`, `tests/test_cli.py`.

Acceptance criteria:
- The marker is created only by `mark_session_cancelled`; the session directory is kept.
- `--list` and `--list --json` report a cancelled session; `--clean` handles it like an aborted one.
- `<session>/<step>`, `--fix` and `--retry` on a cancelled session exit 2 without creating a step.
- Sessions without the marker behave exactly as before.

---

### 🎯 [NEXT] B56: Remove internal tool and company references from the tree; keep run-block abstract

Problem: `docs/adr/0005-json-runner-contract-and-api-client-extraction.md` names an internal agent extension and host path (two occurrences, in the Context and Consequences/ownership sections). `run-block` must stay a generic tool and never name internal tools, hosts, home-directory paths, or the owning company.

Affected: `docs/adr/0005-json-runner-contract-and-api-client-extraction.md`, `AGENTS.md`, `TODO.md`, `TODO_ARCHIVE.md`, any other tracked file found by the scan.
- Replace each reference with neutral wording (for example "an external frontend extension", "an external broker") or drop the sentence; keep the contract details.
- Edit backlog text only through `todo` (`--edit`, `--append`); if an archived card cannot be edited that way, reword the offending sentence in the smallest possible change and re-run `todo --check`.
- Add a rule to `AGENTS.md`: the repository, docs, tests, task text, and commit messages stay tool-agnostic and never name internal tools, hosts, home-directory paths, or the owning company; a case-insensitive scan against a local denylist is part of verification. The rule must not list the forbidden names.

Acceptance criteria:
- `git grep -i -f <denylist>` over all tracked files finds nothing; the denylist is a local file kept outside the repository (for example under `$XDG_CONFIG_HOME`), and `AGENTS.md` describes the scan without the names.
- `todo --check` and the test suite pass.

---

### 🎯 [NEXT] F173: Publish with a history free of internal references

> - **Depends on:** `B56`

Problem: earlier commits (including one whose subject line and others whose diffs name an internal tool) contain references removed from the tree, so pushing the current history to a public remote would expose them. Rewriting or pushing is decided and approved by the user at that time.

Target: a repository history in which no commit message, diff, tag, or author field matches the local denylist described in `AGENTS.md`, for example a fresh history started from the cleaned tree or a filtered rewrite; the old history is kept as a local backup outside the repository.

Acceptance criteria:
- `git log --all -p` and `git log --all --format=%B%an%ae` piped through `grep -i -f <denylist>` print nothing.
- `todo --check` and the test suite pass on the rewritten history.
- Author identity matches the intended public owner.

---

### 🎯 [NEXT] F172: Add run --start --confirm: confirmation at START SESSION card and cancelled start result

> - **Depends on:** `F171`

Affected: `src/cli.py` (`_START_FLAGS`, argument parsing), `src/bundle.py` (`start_session_from_input` flag parsing, `cmd_start`, `render_start_session_card`, cancel signalling distinct from the pre-write `StartAbort`), `src/json_api.py` (`start_doc`, `run_start_json_out`), `src/ui_prompt.py` (`offer_clipboard_copy`), `src/header.py` (flag help and flag table), `tests/`.

Behaviour:
- Opt-in `--confirm`; without it the card, clipboard offer, exit codes and json documents are unchanged.
- With a terminal: `Enter` continues, `q`, Ctrl+C and EOF cancel. In clipboard mode `prompt` the confirmation is merged into the existing offer menu; in `auto` and `never` it is asked after the card. Without a terminal no prompt is shown and the start proceeds.
- Cancel calls `mark_session_cancelled` (keeps the session directory) and exits 130. With `--json-out PATH` the document is written atomically with `ok: false`, error code `cancelled` and the session name, then exit 130; Ctrl+C at the card never yields `ok: true`.

Acceptance criteria:
- Tests: default `--start` unchanged; `--confirm` + Enter gives `ok: true`, exit 0; `q`, Ctrl+C, EOF give `ok: false`, code `cancelled`, exit 130, marker present, later step refused; no terminal means no prompt.
- `--json-out` document is valid JSON on every path.
- `--help` and the flag table document `--confirm`; embedded rules `agents/run.md` and `agents/run-api.md` untouched.

---

### 🎯 [NEXT] F170: Cancel a session start from the START SESSION card (--start --confirm)

> - **Depends on:** `F171`, `F172`

Terminal task: opt-in `run --start --confirm` lets a wrapping launcher learn that the operator abandoned the session at the START SESSION card.

Delivered by the prerequisites: the session `cancelled` marker with `--list`/`--clean` handling and step refusal, and the `--confirm` flag with the confirmation prompt, exit 130 and the `cancelled` json document.

Remaining here: document the flag and the `cancelled` marker in `README.md`, add the cross-file invariant to `AGENTS.md`, and run `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` green.

Acceptance criteria: both prerequisites done; `README.md` and `AGENTS.md` updated; embedded rules untouched; verification green.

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

### ⚪ [NEW] D13: Design fullscreen i(nfo) as a read-only inspector with a muted gruvbox-style green theme

Context: the fullscreen card ribbon (`docs/adr/0004-two-card-tui-layout.md`) was built as a full agent TUI. After the `--json` extraction (`docs/adr/0005-json-runner-contract-and-api-client-extraction.md`) it is used to inspect what `run` is about to execute or has executed. F134 (muted green palette) was canceled as superseded by an external client; this task revives the theme goal inside `run`.
Decisions agreed with the owner:
- Remove the `Actions` dialogue entirely (`src/ui_dialogue.py`, `Execute script`, `Copy`/`Paste from clipboard`, conflict `Append`/`Overwrite`) and in-place fullscreen execution (`docs/adr/0003-in-place-fullscreen-execution.md`); the inline `START STEP` / `END STEP` cards stay the only place to decide and run.
- Retheme to a muted, gruvbox-style green palette: calm contrast, no harsh saturated colors, consistent accents for focus, status, and findings (`src/ui_layout.py` theme, `NO_COLOR` stays plain).
Open questions to settle in the design:
- Which panels, hotkeys, and settings survive (`Step 0`, `Input`, `Output`, `Log` tabs, search, `h`, `e`/`E`/`m`, `f`/`F` zoom, `card_min_cols`, multi-card ribbon vs a simpler layout), and what can be dropped without losing inspection value.
- What to do with the held alternate screen, queued pastes, and the status pill once the dialogue is gone (`src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_sections.py`).
- Exact palette (background, foreground, accent, warning, error, dim) and how it maps to existing theme roles.
Deliverables: revised `docs/adr/0004-two-card-tui-layout.md` (and a note superseding the dialogue parts of `docs/adr/0003-in-place-fullscreen-execution.md`), an amendment to section 1 of `docs/adr/0005-json-runner-contract-and-api-client-extraction.md` replacing the "no new features" freeze with the agreed inspector scope, and a breakdown into sequential `F*` tasks (removal, layout, theme) that each leave build and tests green.
Acceptance criteria: ADRs updated; follow-up `F*` tasks created with files, symbols, and acceptance criteria and wired to depend on this task; `AGENTS.md` fullscreen invariants flagged for the follow-up tasks to update.

---

### ⏸️ [HOLD] F169: Review handoff=tool: Paste from clipboard still probes clipboard utilities

> - **Depends on:** `D13`
> - **Note:** Frozen: the Paste from clipboard choice lives in the fullscreen Actions dialogue that D13 plans to remove; cancel if removed, otherwise fix narrowly

With handoff=tool the Paste from clipboard dialogue choice (src/ui_dialogue.py PASTE_CHOICE, _paste_from_clipboard) still calls clipboard_read_command(), so a clipboard utility is looked up and spawned. Impact: tool-bridge hosts without xclip/wl-paste get an error choice; decide whether replies arrive via the bridge instead.
