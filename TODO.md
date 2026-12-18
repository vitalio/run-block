### 🔎 [REVIEW] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

> - **Depends on:** `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
> - **Note:** Added tar.gz session archiving in --clean (with --purge for permanent deletion), auto-archiving on completion (auto_archive / RUN_BLOCK_AUTO_ARCHIVE), --list [--archive] inspection, and transparent archive restoration

- Bump: `MINOR`
- Scope: session archiving, `--clean` / `--purge`, and auto-archive on completion (`src/inspect_cmd.py`, `src/session_meta.py`, `src/config.py`, `src/cli.py`, `src/header.py`, `README.md`).
- **Archive-by-default in `run --clean` with explicit `--purge` for deletion**:
  - Update `run --clean [--keep N | --older-than DAYS | --max-size MB | --all] [--purge] [--yes] [session...]` so that by default it packs target session directories (including `<step>/reply.raw` and `<session>/chat.json`) into `<base_dir>/archive/<session>.tar.gz` and removes the unpacked directory from active `<base_dir>/`, while `--purge` permanently deletes target sessions (and/or matching archives).
- **Auto-archiving on session completion (`--done` and fullscreen TUI completion)**:
  - Automatically archive completed sessions upon `run --done` (or fullscreen TUI session completion), controlled by `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE`.
- **Archive listing & transparent restoration**:
  - Surface archived sessions in `run --list` (or `run --list --archive`) and transparently unpack/read archived sessions when accessed via `run -i <session>`, `run --show <session>`, or `run --retry <session>`.
- Add unit tests in `tests/test_inspect_cmd.py` and `tests/test_cli.py`.

---

### 🎯 [NEXT] B36: Normalize inline progress command width, whitespace, and multiline span suffix

> - **Depends on:** `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`

- Bump: `PATCH`
- Unify single-line operation description formatting across `_ProgressLineFilter._format_step_banner()` and `_ProgressLineFilter._format_step_done()` in `src/runner.py`:
  - **Whitespace collapsing**: normalize `info["desc"]` runs of whitespace, tabs, and indentation across newlines via `re.sub(r"\s+", " ", raw_desc).strip()` instead of `.replace("\n", " ")` so multiline commands (`node -e`, `jq`, `awk`, `curl`) do not waste terminal columns on leading indentation.
  - **Display-width single-row invariant**: size `_format_step_banner()` strictly against `_hr_width()` (accounting for the leading `▸ ` / `> ` arrow prefix) and truncate via `display_width()` / `_truncate_width()` instead of `max(40, _hr_width() - 4)` and `len(desc)`, preventing multi-row terminal wrapping on narrow terminals (`< 44` columns) or wide Unicode tokens (such as `café` or `日本語`) so `\033[1A\r\033[2K` in `_format_step_done(..., collapsed=True)` always clears the entire banner cleanly.
  - **Multiline `(<N> lines)` truncation suffix**: when a truncated operation spans multiple script lines (`end_line > line` in `step_map[step_num]`, `N = end_line - line + 1 >= 2`) and its `desc` does not already include a line-count summary (`python` / heredoc `N lines`), preserve a trailing `... (<N> lines)` suffix whenever the available column budget fits both a non-empty command prefix and the suffix (falling back to standard `...` truncation on very narrow widths) across both `_format_step_banner()` and collapsed `_format_step_done()`.
- Add unit tests in `tests/test_runner.py` (and update progress expectations in `tests/test_ui.py` if needed) covering multiline indentation collapsing, `... (<N> lines)` suffix preservation and narrow-width fallback, wide Unicode `display_width()` truncation, and strict `<= _hr_width()` single-row bounds.
- Acceptance criteria:
  - Both `_format_step_banner()` and collapsed `_format_step_done()` collapse internal whitespace runs and never exceed `_hr_width()` display columns across narrow terminals and wide Unicode characters.
  - Truncated multiline non-`python`/non-heredoc operations append `... (<N> lines)` when width permits and omit the suffix when the command fits without truncation or when `desc` already reports line count.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

---

### 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

> - **Depends on:** `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`

- Bump: `MINOR`
- Move the dynamic session preamble below the static `[system]` prefix in `<session>/0` and add an explicit model-delivery order view mode alongside the source-chain tree in `src/bundle.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Cache-friendly `<session>/0` prefix ordering (`src/bundle.py`, `src/bundle_plan.py`, `src/agent.py`)**:
    - Move the dynamic session preamble (`Session`, `Next-Block`, `Workdir`, `Sandbox`, `Date`, `Role`, `Task`, `Title`) in `<session>/0` (`format_start_bundle()` and `reconcile_bundle_plan()`) below the static `===== Rules =====` (and root `AGENTS.md`) prefix and immediately above dynamic `cmd` / `file` sections and `===== Prompt =====`, so flat text/clipboard chat sessions share the exact same byte-identical `[system]` -> `[user]` cache-friendly prefix order from token 0 as built-in API mode (`split_bundle_for_api()`) and `--bundle-plan --order`.
    - Keep `_update_bundle_text_header()` and preamble header parsing working cleanly when the session header block sits after the static `[system]` prefix.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` (and `--tree`, default `--tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`.
    - In `order` mode, render bundle parts strictly in their stitched prompt delivery order grouped under the two API message containers defined in `docs/adr/0001-built-in-api-agent-mode.md`: `[system]` (all `kind == "rule"` parts in exact `===== Rules =====` order plus root `AGENTS.md` `kind == "file"`) and `[user]` (`kind == "header"` session preamble followed by `cmd`, remaining `file`, and `prompt` parts in exact `line_start..line_end` order), displaying each part's canonical part index (without `lines` column per `F126`).
    - In the `Step 0` card's `b(undle)` panel in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the collapsible source-chain tree and the model-delivery order table while keeping part selection (`#1..#N`) synchronized with the `l(og)` panel (`Bundle` / `Part` tabs).
- Add unit tests in `tests/test_bundle.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_agent.py`, `tests/test_ui_ribbon.py`, `tests/test_ui_info.py`, and `tests/test_ui.py` covering cache-first `<session>/0` preamble placement, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling in `Step 0`.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`), OS sandbox executor (`bwrap` / `sandbox-exec`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/fix.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - `run --plan --json` and candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax validation, and `src/safety.py` findings) for two-phase `plan -> approve -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - `run --done --json`, `run --list --json`, and `run --show --json` for external session inspection and lifecycle closure.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing, and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile settings in `src/config.py`), while retaining pure `Bundle-Protocol: 1` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`) and keeping `scrub_child_env()` stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

---

### 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D4`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`, `src/ui_ribbon.py`, `src/ui_dialogue.py`):
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with one-key revert in `END STEP` / `Step #: Output` `a(ctions)` (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation in `START STEP` / `Step #: Input`: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from `todo-md` file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), detect when a step requires network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py`, and let the user grant one-step network or extra-folder access interactively in `START STEP` (`s(andbox)` in inline cards, or an `a(ctions)` choice / non-conflicting hotkey in the fullscreen `Step #: Input` card where `s` focuses `s(cript)`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission prompts, domain proxy filtering, and rollback semantics in `tests/test_runner.py`, `tests/test_safety.py`, and `tests/test_ui.py`.

---

### 🎯 [NEXT] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in `START STEP` (`src/ui.py`, `src/safety.py`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### 🎯 [NEXT] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint) linked via `prev_hash` in `src/runner.py`.
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`), a `run --verify <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### 🎯 [NEXT] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `src/runner.py` so session history forms an unambiguous DAG rather than relying solely on lexical step names.
- Align the parent-step DAG and time-travel model with the multi-card state ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) from `F126`:
  - Support two distinct branching points on the card ribbon: pre-execution branching from `Step #: Input` (`parent_step = k - 1`: re-generating, editing, or patching a proposed `Reasoning` + `Script` reply against the post-`k-1` workspace state) and post-execution branching from `Step #: Output` (`parent_step = k`: forking from a completed step `k`'s `Result`/`Output` by editing or adding a user `Prompt` in `p(rompt)` or reverting the workspace snapshot).
  - Define how branch lineage is inspected in `--list` / `--show` and navigated via `[`/`]` and `{`/`}` across the card ribbon in the TUI, and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.
