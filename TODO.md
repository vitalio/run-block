# 🔵 [WIP] F109: Redesign START/END STEP cards, multi-section fullscreen info, editor prompts, and in-TUI history navigation

- Depends on: F93
- Bump: `MINOR`
- Redesign `START STEP` / `END STEP` TUI cards, step conflict resolution, fullscreen `i(nfo)` section layout, `$EDITOR`-backed step prompts, and in-TUI session history navigation in `src/ui.py`, `src/ui_info.py`, `src/ui_prompt.py`, and `src/runner.py` per `D11`:
  - Cap normal-mode TUI cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `CLEAN SESSIONS`, `SESSION COMPLETED`) at `min(term_cols, 100)` display columns (`MAX_CARD_COLS = 100`) with minimal unspaced headers (`Step`, `Workdir`, non-`off` `Sandbox`, plus `Exit`/`Error`/`Fix` on failure), a phase-level `Stats:` line (`Reasoning + Script` on `START STEP`; `Output + Prompt` plus duration on `END STEP`), and per-section `<Section> (<stats>):` previews (`Reasoning` preview lines + single-line `…`-truncated `Script` operation rows on `START STEP`; `Output` preview lines + optional user `Prompt` preview lines on `END STEP`).
  - Simplify the `START STEP` prompt to `-> Execute this block? [Y/n] · i(nfo) h(eaders) r(easoning) s(cript):` (dropping top-level `e(dit)` so `e` opens `$EDITOR` inside fullscreen view) and fold step-number conflicts directly into `START STEP` using `a(ppend)` (renumber to the latest free step at the end of the session) and `o(verwrite)` (replace the existing step in place) instead of separate `STEP ALREADY EXISTS` / `MISSING PREVIOUS STEP` cards.
  - Replace single-line `readline()` prompt appending on `END STEP` with `$EDITOR`-backed editing of `<session>/<step>/prompt.md` via `p(rompt)`: pressing `p` when no prompt exists opens `$EDITOR` and renders the saved `Prompt (<stats>):` section on the card; pressing `p` again reopens `$EDITOR` to edit the existing prompt and refreshes the card (and copies `<step>/out` + `<step>/prompt.md` together).
  - Structure fullscreen `i(nfo)` (using full `term_cols`) into horizontal-rule-separated sections (`Headers`, `Reasoning`, `Script`, `Output`, `Prompt`): render `Headers` as a two-column vertical split (`Session Headers │ Step Headers`), cap each section in overview mode to ~1/3 terminal height with single-line operation rows, bind `Tab` to cycle sections, and bind `Enter` or direct hotkeys (`h`, `r`, `s`, `o`, `p`) to expand a section to fullscreen (`e(dit)` opens `$EDITOR`).
  - Add in-TUI session history navigation across cards and `i(nfo)`: `b(undle)` to inspect `<session>/0`, `[`/`]` (`Left`/`Right`) to step backward/forward through `<session>/0 .. <session>/<latest>`, and `{`/`}` (`Home`/`End`) to jump to the start (`<session>/0`) or latest step of the session.
- Add unit tests in `tests/test_ui.py` and `tests/test_runner.py` covering the 100-column card cap, symmetric `START STEP` / `END STEP` `Stats:` and section previews, inline `a(ppend)` / `o(verwrite)` conflict handling, `$EDITOR` prompt creation/re-editing, two-column `Headers` split, multi-section `i(nfo)` overview/fullscreen transitions, and `[`/`]`/`{`/`}`/`b` history navigation.

- Update the `src/ui.py`, `src/ui_info.py`, and `src/ui_prompt.py` entries in `AGENTS.md` concisely (1-3 lines per module) to match the implemented TUI card, `i(nfo)`, and history navigation boundaries.

- Progress (2026-12-01): stages 1-5 are implemented and committed without a version bump:
  - 100-column card cap, unspaced step headers, phase `Stats:` lines, and `Reasoning`/`Script`/`Output`/`Prompt` card previews.
  - `START STEP` prompt with `i h r s` view keys and inline `Conflict:` handling via `a(ppend)` / `o(verwrite)` for `cmd_normal` and `cmd_fix` (old conflict cards removed).
  - `END STEP` `p(rompt)` edits `<step>/prompt.md` in `$EDITOR`; clipboard copies join `out` and `prompt.md`.
  - Step `i(nfo)` sections in `src/ui_sections.py` (overview caps, `Session Headers │ Step Headers`, `Tab`/`Shift-Tab`, `Enter`/`h r s o p`, `e` per section, `y` copies, operation cursor inside `Script`).
  - Session history in `src/ui_history.py` (`[ ] { } b`, arrows, `Home`/`End`) from cards and `i(nfo)`.
  - `RunBlockTestCase` makes `open_tty` fail and subprocess tests start a new session so no test reaches the real terminal.
- Remaining:
  - Sync `README.md` (history key rows on cards and in `i(nfo)`; `b` and `Home`/`End` no longer scroll the pager, `PgUp`/`Ctrl-B`/`g`/`G` remain) and `AGENTS.md` (`ui.py`, `ui_info.py`, `ui_prompt.py` entries, new `ui_sections.py` and `ui_history.py`, test list with `test_ui_sections`/`test_ui_history`, `open_tty` test guard). An uncommitted 2-line `README.md` edit from the previous session is in the work tree; review it first.
  - Review the full F109 diff since `803bcdb`, then bump `VERSION` (`MINOR`), `todo --done F109`, tag, and push.
- Notes: the `Reasoning` section is read-only (reasoning is shown from `meta.json`, so editing `plan.md` would not change it); `SYNTAX ERROR` / `NOT RUN` keep appending `p(rompt)` notes to `out`.

# 🔎 [REVIEW] F112: Remove remaining legacy step artifact, bundle plan bytes, and runner step-header fallbacks — *Removed legacy step artifact parsing, bundle_plan bytes fallback, runner _block header fallback, and config migrate parameter*

- Depends on: F110
- Bump: `PATCH`
- Remove remaining pre-`meta.json` and post-rename legacy fallbacks across `src/inspect_cmd.py`, `src/runner.py`, `src/bundle_plan.py`, `src/config.py`, `docs/adr/0001-built-in-api-agent-mode.md`, `AGENTS.md`, and `tests/`:
  - `src/inspect_cmd.py`: remove legacy pre-`meta.json` step artifact parsing (`_legacy_end_info()` and `_apply_legacy_step_artifacts()`), relying on `<step>/meta.json` outcomes written across all step exit paths; remove `test_step_outcome_legacy_artifact_fallback` in `tests/test_inspect_cmd.py` and the legacy step artifact fallback note in `AGENTS.md`.
  - `src/runner.py`: drop `(?:_block)?` from `_rewrite_script_step_header()` (`rf"^(\s*#\s*(?:run|Block|Next-Block)\s*:\s*){re.escape(old_label)}(\s*)$"`).
  - `src/bundle_plan.py`: drop the legacy `p.get("bytes", 0)` fallback in `_enrich_bundle_plan()` (`chars = int(p.get("chars", 0) or 0)`).
  - `src/config.py`: drop the unused `migrate: bool = True` keyword parameter from `_os_default_base_dir()`, `get_setting()`, and `default_base_dir()` (and callers `effective_settings()` / `usage_text()`).
  - `tests/test_config.py` & `tests/test_runner.py`: move `test_clean_out_text_linear_time_on_long_single_line_output` from `TestConfigSettings` (`tests/test_config.py`) back to `TestRunner` (`tests/test_runner.py`).
  - `docs/adr/0001-built-in-api-agent-mode.md`: update `models.json` reference to `config.json`.
- Rebuild `./run` via `python3 build.py` and verify the full test suite passes.

# 🎯 [NEXT] F114: Support Bundle-Workdir and Bundle-Mount file/directory sandbox mounts in bwrap, Seatbelt, and safety checks

- Bump: `MINOR`
- Support `Bundle-Workdir` and `Bundle-Mount` protocol headers for tool-agnostic file and directory sandbox mounts in `src/session_meta.py`, `src/bundle.py`, `src/runner.py`, `src/safety.py`, and `AGENTS.md` per `todo-flow` ADR 0006:
  - **`Bundle-Workdir` & `Bundle-Mount` resolution and safety validation (`src/session_meta.py`, `src/bundle.py`)**:
    - In `_session_bundle_workdir()` and `format_start_bundle()`, resolve the session working directory from `Bundle-Workdir` (falling back to `Workdir` / `Work-Dir`), storing `Bundle-Workdir` and `Bundle-Mount` as transport headers in `<session>/meta.json` while rendering `Workdir: <wdir>` in `<session>/0`.
    - Add `get_session_mounts(session_dir: Path | None = None, headers: list[tuple[str, str]] | None = None) -> list[Path]` in `src/session_meta.py` parsing comma-separated paths from `Bundle-Mount`, resolving them via `expanduser().resolve()`, and filtering them through strict safety guards: require `p.exists()`, and reject `/`, `$HOME`, `run-block`'s session `base_dir`, any ancestor of `wdir` or `$HOME`, secret subpaths (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.kube`, `~/.config/gh`, `~/.config/gcloud`), `.git/hooks`, `.context.bundle`, and `.run-block.json`.
    - Update `format_sandbox_header()` in `src/bundle.py` to surface active mounts when present (e.g. `strict (rw: Workdir, +N mount(s), /tmp; secrets: hidden; net: on)`).
  - **Linux `bwrap` and macOS Seatbelt file/directory mounts (`src/safety.py`, `src/runner.py`)**:
    - Pass `mounts=get_session_mounts(sdir)` from `run_script()` in `src/runner.py` to `build_sandbox_exec()`.
    - In `build_sandbox_exec()` for Linux `bwrap`: for each validated path `mpath` in `mounts`, add `["--bind", str(mpath), str(mpath)]` (supporting both individual files such as `~/tickets/TODO.md` and `~/tickets/TODO_ARCHIVE.md` and directories); when `mpath.is_dir()`, re-protect `mpath / ".git" / "hooks"` and `mpath / ".context.bundle"` with `--ro-bind` if present, keeping `bdir` (`--ro-bind`) and secret subpaths (`--tmpfs`) masked afterward.
    - In `build_sandbox_exec()` for macOS Seatbelt (`sandbox-exec`): add `(allow file-write* (literal "<mpath>"))` when `mpath.is_file()` and `(allow file-write* (subpath "<mpath>"))` when `mpath.is_dir()` (followed by `(deny file-write* ...)` rules for `.git/hooks`, `.context.bundle`, `bdir`, and secret subpaths).
  - **Path boundary awareness in `src/safety.py`**:
    - Update `summarize_script_actions()` / `analyze_script()` to accept optional `mounts: list[Path] | None = None` so operations targeting explicitly mounted paths are recognized cleanly.
  - Update `AGENTS.md`, `README.md`, and add unit tests in `tests/test_safety.py`, `tests/test_bundle.py`, and `tests/test_runner.py` covering file-level and directory-level `Bundle-Mount` handling in `bwrap` and Seatbelt, rejection of unsafe mount targets (`.context.bundle`, `~/.ssh`, `$HOME`, `/`, `base_dir`), and read-only parent directory preservation.

# 🎯 [NEXT] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support

- Depends on: F102
- Bump: `PATCH`
- Fix `F102` review findings and cloud/enterprise AI gateway compatibility in `src/agent.py` and `src/config.py`:
  - **Incremental SSE streaming (`iter_sse_events`, `_open_sse_request`, `stream_anthropic_messages`, `stream_openai_chat`):** Yield `(event_name, data_str)` tuples incrementally as lines arrive from the HTTP response stream inside the `with` context instead of buffering the entire response into a `list` before returning from `_open_sse_request()`, so `on_text` callbacks fire live during streaming.
  - **Accurate total input context tokens across Anthropic and OpenAI-compatible providers (`normalize_usage_dict`, `_accumulate_usage`, `_reported_prompt_tokens`, `append_assistant_turn`):** Account for provider semantics where Anthropic `input_tokens` excludes `cache_read_input_tokens + cache_creation_input_tokens` whereas OpenAI-compatible `prompt_tokens` already includes `cached_tokens` (copied to `cache_read_input_tokens`), avoiding double-counting cached tokens when checking `RUN_BLOCK_COMPACT_TOKENS` and recording `last_input_tokens`.
  - **Cloud & enterprise AI gateway compatibility (`resolve_provider_endpoint`, profile `headers` / `auth_header`):** Recognize `/openapi` (e.g. GCP Vertex AI `.../endpoints/openapi`) alongside `/v1` and `/openai` in `resolve_provider_endpoint()` so it appends `/chat/completions` rather than `/v1/chat/completions`, and support optional profile `headers` (dict of custom HTTP headers) and `auth_header` (`"bearer"` or `"x-api-key"`) so Anthropic/OpenAI enterprise gateways (such as `claude-appgw`, LiteLLM, Cloudflare, Portkey, or Vertex proxies) can authenticate with either `x-api-key` or `Authorization: Bearer`.
- Add unit tests in `tests/test_agent.py` verifying incremental `on_text` emission before stream completion, OpenAI vs Anthropic compaction threshold token accounting, `/endpoints/openapi` URL resolution, and custom gateway headers.

# 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

- Depends on: F102, F108
- Bump: `MINOR`
- Move the dynamic session preamble below the static `[system]` prefix in `<session>/0` and add an explicit model-delivery order view mode alongside the source-chain tree in `src/bundle.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/ui_info.py`, `src/header.py`, and `README.md`:
  - **Cache-friendly `<session>/0` prefix ordering (`src/bundle.py`, `src/bundle_plan.py`, `src/agent.py`)**:
    - Move the dynamic session preamble (`Session`, `Next-Block`, `Workdir`, `Sandbox`, `Date`, `Role`, `Task`, `Title`) in `<session>/0` (`format_start_bundle()` and `reconcile_bundle_plan()`) below the static `===== Rules =====` (and root `AGENTS.md`) prefix and immediately above dynamic `cmd` / `file` sections and `===== Prompt =====`, so flat text/clipboard chat sessions share the exact same byte-identical `[system]` -> `[user]` cache-friendly prefix order from token 0 as built-in API mode (`split_bundle_for_api()`) and `--bundle-plan --order`.
    - Keep `_update_bundle_text_header()` and preamble header parsing working cleanly when the session header block sits after the static `[system]` prefix.
  - **Model-delivery order view (`--bundle-plan --order` and `START SESSION` `i(nfo)` toggle in `src/bundle_view.py`, `src/ui_info.py`, `src/header.py`)**:
    - Support `--order` (and `--tree`, default `--tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`.
    - In `order` mode, render bundle parts strictly in their stitched prompt delivery order grouped under the two API message containers defined in `docs/adr/0001-built-in-api-agent-mode.md`: `[system]` (all `kind == "rule"` parts in exact `===== Rules =====` order plus root `AGENTS.md` `kind == "file"`) and `[user]` (`kind == "header"` session preamble followed by `cmd`, remaining `file`, and `prompt` parts in exact `line_start..line_end` order), displaying each part's canonical part index.
    - In the interactive `START SESSION` `i(nfo)` fullscreen viewer (`src/ui_info.py`), bind hotkey `o` (`o(rder): model/tree` in the footer bar) to toggle live between the source-chain tree and the model-delivery order table while keeping `Tab: parts` and `Enter: open part` navigation working seamlessly in both modes.
- Add unit tests in `tests/test_bundle.py`, `tests/test_agent.py`, and `tests/test_ui.py` covering cache-first `<session>/0` preamble placement, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling in `START SESSION` info.

# 🎯 [NEXT] D4: Design workspace state fingerprinting and drift detection across steps

- Depends on: F92, F93
- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] F113: Render terminal Markdown in Reasoning section on START STEP cards and fullscreen info

- Depends on: F109
- Bump: `MINOR`
- Render Markdown formatting in the `Reasoning` section across `START STEP` cards and fullscreen `i(nfo)` views (`src/ui.py`, `src/ui_sections.py`, `src/ui_info.py`) while keeping raw Markdown untouched on disk in `<step>/plan.md` and `<step>/meta.json`:
  - **Block-level Markdown & hanging indents (`_format_reasoning_lines`, `build_step_sections`):** Preserve leading indentation for nested lists instead of stripping all leading spaces (`ln.strip()`), and wrap lines via ANSI-aware `_wrap_box_line()` with hanging indents so continuation lines align cleanly under list item text and blockquotes:
    - Headings (`#`..`######`): render with bold/accent ANSI styling.
    - Unordered (`- `, `* `, `+ `) and ordered (`1. `) lists: render bullet markers (`•` in UTF-8 mode, `-` in ASCII fallback) and highlighted ordered markers with nested indentation and hanging-indent wrapping.
    - Blockquotes (`> `): render with a dimmed vertical bar prefix (`│ ` in UTF-8, `| ` in ASCII) preserved across wrapped continuation lines.
    - Horizontal rules (`---`, `***`): render a dimmed horizontal divider line fitted to the available column width.
    - Fenced code blocks: if present in model reasoning, strip fence delimiter lines and render code lines indented and styled without breaking card or section layout.
  - **Inline Markdown spans:** Style inline code spans (backtick-delimited identifiers, paths, and commands), `**bold**` / `__bold__`, `*italic*` / `_italic_` (without matching intraword `snake_case` underscores), and `[label](url)` links when color is enabled (`_use_color()`), degrading cleanly to readable plain text when `NO_COLOR` / `dumb` terminal mode is active.
  - **Consistent card preview & `i(nfo)` rendering:** Use the Markdown formatter for `Reasoning (<stats>):` previews on `START STEP` cards (`src/ui.py`), in the multi-section `i(nfo)` overview, and in the expanded fullscreen `Reasoning` section (`src/ui_sections.py` / `src/ui_info.py`).
- Add unit tests in `tests/test_ui.py` and `tests/test_ui_sections.py` covering headings, nested unordered/ordered lists with hanging-indent wrapping, blockquotes, inline code/bold/italic spans, `snake_case` preservation, and `NO_COLOR` plain-text fallback.

# 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

- Depends on: D4, F114
- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`, `todo-flow` ADR 0006) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`):
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with one-key `r(evert)` in `END STEP` (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation in `START STEP`: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from `todo-md` file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), detect when a step requires network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py`, and let the user grant one-step network or extra-folder access interactively in `START STEP` via `s(andbox)` without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission prompts, domain proxy filtering, and rollback semantics in `tests/test_runner.py`, `tests/test_safety.py`, and `tests/test_ui.py`.

# 🎯 [NEXT] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

- Depends on: D6
- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in `START STEP` (`src/ui.py`, `src/safety.py`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] D5: Design tamper-evident hash chain and parent-step verification for session history

- Depends on: D4
- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint) linked via `prev_hash` in `src/runner.py`.
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`), a `run --verify <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

# 🎯 [NEXT] D8: Design explicit parent-step DAG lineage for session branches and retries

- Depends on: D5, F109
- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `src/runner.py` so session history forms an unambiguous DAG rather than relying solely on lexical step names.
- Align the parent-step DAG and time-travel model with the unified step node and five-section TUI structure (`Headers`, `Reasoning`, `Script`, `Output`, `Prompt`) from `D11`:
  - Treat each step `sN/k` as a single navigation node for `[`/`]` (`Left`/`Right`) and `{`/`}` (`Home`/`End`), while supporting two distinct branching points: pre-execution branching from `parent_step = k - 1` (re-generating, editing, or patching a proposed `Reasoning` + `Script` reply against the post-`k-1` workspace state) and post-execution branching from `parent_step = k` (forking from a completed step `k`'s `Output` by editing/adding a user `Prompt` via `p(rompt)` in `$EDITOR` or reverting the workspace snapshot).
  - Define how branch lineage is inspected in `--list` / `--show` and navigated via `[`/`]` in the TUI, and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

# 🎯 [NEXT] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step)

- Depends on: F93
- Depends on: F101 -> F102 -> B20
- Depends on: L1 -> F104
- Depends on: B17
- Bump: `MINOR`
- Implement the step proposal state machine (`outcome: "proposed"`), strict `awaiting_reply` handling, session continuation (`--continue`), safe autopilot, and supervisor-session CLI in `src/agent.py`, `src/runner.py`, and `src/cli.py` per `docs/adr/0001-built-in-api-agent-mode.md`:
  - Normalize tool-call `run(script, fix_target?)` (`reply_transport="api_tool"`) and plain-text fallback replies (`reply_transport="text"`) via `extract_reply_block()` (stripping accidental fence/heredoc wrappers, passing the transport mode to step execution so `api_tool` steps only emit the API wrapper reminder if `script` was wrapped in fences/heredocs while plain-text fallback uses the text-block reminder from `F104`, and converting misplaced shell scripts in `fix_target` to sequential steps). When the model returns plain prose without a `run` tool call or runnable block, record `outcome: "awaiting_reply"` rather than auto-closing the session via heuristics.
  - Persist all valid candidate steps under `<session>/<step>/` (`block.sh` or `fix.py`, `plan.md` reasoning, and `meta.json` with `"outcome": "proposed"`, keeping declined `aborted` / `not-run` steps materialized on disk so filesystem artifacts stay 1:1 synchronized with `tool_use` / `tool_result` turns in `<session>/chat.json`).
  - Add `run --continue [session]` (keeping `-c` exclusively for `--clipboard`) to resume an open API session directly from `<session>/chat.json` (opening `START STEP` if a step is `proposed`, sending pending `<step>/out` `tool_result` if completed but unsent, or prompting on `awaiting_reply`).
  - Add `run --step <target_session> --propose | --approve [--propose] | --reject "<reason>" [--propose] | --reply "<message>" [--propose] | --autopilot` (and `--profile <name>` / `-P`, `--autopilot` CLI flags) allowing a supervisor session (`IN_RUN_BLOCK=1`, when `<target_session>` is a distinct worker session initialized outside `IN_RUN_BLOCK=1`) or external orchestrator to inspect, approve, reject, reply to, or autopilot a worker session (surfacing `awaiting_reply` distinctly from `completed`).
  - Implement safe autopilot pausing automatically whenever `src/safety.py` reports risk findings, `RUN_BLOCK_APPROVE_CMD` prompts/rejects, the model enters `awaiting_reply`, or `max_steps` / consecutive failure limits are reached.
  - Add unit tests in `tests/test_agent.py` and `tests/test_runner.py` covering `proposed` and `awaiting_reply` lifecycle, 1:1 `chat.json` step materialization, `--continue`, supervisor `--step` commands, active-session guards, and safe autopilot pause triggers.

# 🎯 [NEXT] F88: Integrate interactive TUI agent loop, model reply prompts, and provider cache stats in cards

- Depends on: F103
- Depends on: F109 -> F113
- Bump: `MINOR`
- Integrate the built-in API agent loop and token/cache telemetry into the interactive TUI (`src/ui.py`, `src/ui_info.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md` and `D11`:
  - When a model profile is active, set the default `Enter`/`y` action in `START SESSION` and `END STEP` to `Send to model (<profile>)? [Y/n/a(uto)/c(opy)] · i(nfo) ...` while preserving `c(opy)` for clipboard mode, `p(rompt)` for `$EDITOR` prompt editing, and `run -r` full-reply mode.
  - Stream model reasoning and tool-call progress cleanly in the terminal, transition into `START STEP` (showing `Stats:`, `Reasoning (<stats>):`, single-line `Script (<stats>):`, and safety warnings), and when the model replies with prose only (`outcome: "awaiting_reply"`), present `[r(eply)/d(one)/q(uit)/i(nfo)]` so the user can answer (`r`), manually confirm completion (`d`, promoting the model's summary to `completed_note`), or exit to shell (`q`/`n`).
  - Display provider token usage, cache hit percentage, and remaining Anthropic cache TTL in `Stats:` across `END STEP` and `END SESSION` while keeping fast offline `count_tokens()` estimation for pre-flight cards.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, `config.json` / `.run-block.json`, and `RUN_BLOCK_MODEL*` / `RUN_BLOCK_CACHE` in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui.py` and `tests/test_cli.py`.

# ⚪ [NEW] F115: Split src/ui_info.py pager, viewers, and step section loop into focused modules

Problem: src/ui_info.py grew to ~1740 lines (pager key parsing, report collection, PART/BUNDLE/operation viewers, and the step section loop as closures inside _show_info_view). Context: F109 added the section loop and history hooks there. Impact: the module exceeds the ~1000-line guideline and mixes rendering, key handling, and artifact editing, which makes further TUI changes harder to review.

# ⏸️ [HOLD] D9: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Defer external machine-readable runner contract until an external client is needed; built-in API agent mode (D10) runs in-process*

- Depends on: F79, F83, F88
- Design contract to let an external API/TUI/IDE client drive `run` cleanly without parsing TUI frames or overloading `-y`/`--yes`.
- Align with `F83` step outcome metadata in `<session>/<step>/meta.json` (`outcome`: `ok`/`failed`/`syntax-error`/`not-run`/`aborted`/`saved`, `exit_code`, `duration_ms`, `reason`, `fix_target`) and `D10`/`F88` in-process step structures to evaluate structured `--json` execution output for `<session>/<step>` (including safety findings, auto-repair/renumber notes, and clean `[sN/k]` LLM payload) and a two-phase `plan -> approve -> execute` CLI handshake for external clients.
- Coordinate with `F42` (`--done` completion state) and `F46` (`bundle_plan` metadata).
