### 🔎 [REVIEW] B54: Strip shell redirections from the cd target in BLOCK PLAN and START STEP Workdir line

> - **Note:** Strip redirections from cd target

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`_split_cd_tail()`, `_classify_shell_stmt()` cd branch), `tests/test_safety.py`, `tests/test_ui.py`.
- Bug: for `cd /path 2>/dev/null && pwd` the cd target becomes `/path 2>/dev/null`, so it never equals Workdir and `START STEP` renders `Workdir: /path  (cd -> /path 2>/dev/null)`. B50 split only at `&&`, `||`, `;`, `|` and left redirections in the target.
- Cut unquoted redirection words (`2>/dev/null`, `>f`, `>>f`, `&>f`, `2>&1`, `<f`) off the cd argument; keep the redirection text out of `cd_dirs`, and keep classifying the real tail as before.
- Acceptance criteria:
  - `cd <Workdir> 2>/dev/null && pwd` yields no `cd_dirs`, so the Workdir line has no `(cd -> ...)` suffix; `cd /other 2>/dev/null` yields `cd_dirs == ["/other"]`; quoted `cd "a 2>b"` is unchanged.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F165: Add run --start --json-out PATH: render START SESSION card and write the start document

> - **Depends on:** `B54`

- Bump: `MINOR`
- Affected files/symbols: `src/cli.py`, `src/bundle.py` (`cmd_start()`, `render_start_session_card()`), `src/json_api.py` (`start_doc()`), `README.md`, tests.
- Today `run --start` renders the card but returns nothing machine-readable, and `run --start --json` returns the document without the card. Add `--json-out PATH` for `--start`: render the interactive card as usual, then atomically write the same `start_doc()` document to PATH (also when the user declines the card handoff; start errors write the error envelope, exit codes `0` / `1` / `2`). External brokers use it to bind a session after the human confirmed `START SESSION`.
- Acceptance criteria:
  - Default `run --start` and `--start --json` output is unchanged; `--json-out` without `--start` keeps its current usage error.
  - Tests cover success, start error, and declined card; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F164: Add handoff=tool setting: model-oriented card labels without clipboard use

> - **Depends on:** `F165`

- Bump: `MINOR`
- Affected files/symbols: `src/ui.py` (`_clipboard_prompt_line()`, `format_clipboard_box()`), `src/ui_prompt.py` (`offer_clipboard_copy()`), `src/ui_dialogue.py`, `src/ui_ribbon.py`, `src/bundle.py` (`render_start_session_card()`), `src/config.py` (`_SETTING_SPECS`), `src/header.py`, `README.md`, tests.
- Add setting `handoff` (`RUN_BLOCK_HANDOFF`, `clipboard` | `tool`, default `clipboard`, not in `PROJECT_SETTING_ALLOWLIST`). With `tool`, END STEP and START SESSION cards replace `Copy to clipboard?` with a model-oriented prompt (for example `Send output to model?`), TUI buttons are renamed the same way, and no clipboard command is looked up or run (no `xclip` requirement); `n`, `p(rompt)`, `e(dit)`, `i(nfo)`, `r(epair)`, the large-output confirmation, and the `auto_confirm_end_bytes` budget keep working; `clipboard=never` semantics are unchanged.
- Acceptance criteria:
  - Default output is unchanged; with `tool` no clipboard process is spawned (tests stub the clipboard command and assert no call).
  - `--config` lists the key; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F166: Add auto_confirm_reopen setting to skip the Reopen session question

> - **Depends on:** `F164`

- Bump: `MINOR`
- Affected files/symbols: `src/runner.py` (completed-session reopen check before `prompt_yes_no_box("SESSION COMPLETED", ...)`), `src/config.py` (`_SETTING_SPECS`; not in `PROJECT_SETTING_ALLOWLIST`), `src/header.py`, `README.md`, tests.
- Today the `Reopen session?` question (default No) is skipped only by `-y` / `--yes`, which also auto-confirms START STEP. Add `auto_confirm_reopen` (`RUN_BLOCK_AUTO_CONFIRM_REOPEN`, `off` | `on`, default `off`): with `on`, a step run on a completed session clears the completed flag without asking; the card for the step is still rendered and START STEP is unaffected.
- Acceptance criteria:
  - Default and `-y` behavior unchanged; with `on` no prompt is shown, the session is reopened, and START STEP still asks.
  - `--config` lists the key; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F167: Add auto_confirm_hold_file: a file that suspends every auto-confirm

> - **Depends on:** `F166`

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
