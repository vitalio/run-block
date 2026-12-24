### 🔎 [REVIEW] F167: Add auto_confirm_hold_file: a file that suspends every auto-confirm

> - **Depends on:** `F166`
> - **Note:** Added auto_confirm_hold_file suspending all auto_confirm_* decisions

- Bump: `MINOR`
- Affected files/symbols: `src/config.py` (`_SETTING_SPECS`; env and user config only, not in `PROJECT_SETTING_ALLOWLIST`), `src/ui_prompt.py` (`confirm_execution()`, `_end_auto_confirmed()`), `src/runner.py` (reopen check), `src/header.py`, `README.md`, tests.
- Add `auto_confirm_hold_file` (`RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE`, path, default empty). While the file exists at the moment an auto-confirm decision is taken, all `auto_confirm_*` decisions (`start`, `allow`, `end_bytes`, `reopen`) are ignored and the normal prompts are shown; `-y` and `RUN_BLOCK_APPROVE_CMD` are unchanged. The file is checked at each decision (not once at start), and `run` never creates or deletes it.
- Acceptance criteria:
  - Tests cover each of the four decisions with and without the file, creating the file between START STEP and END STEP, and unchanged behavior with an empty setting.
  - `--config` lists the key; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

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

### ⚪ [NEW] B55: Handle leading and attached redirections in the cd target

Problem: `_split_cd_tail()` truncates `cd 2>/dev/null /path` to an empty target (the path is lost) and leaves `cd /path>f` unstripped. Impact: rare wrong `cd_dirs` in the Workdir line and the BLOCK PLAN; advisory only.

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
