# 🔎 [REVIEW] F125: Redesign fullscreen TUI into fixed Input/Output split columns with Top Bar, Context/Step stats, 100KB output guard, and exit confirmation — *Two-card fullscreen TUI with Top Bar, context/step token meter, fixed section geometry, terminal colors in Log (out.ansi), inline Prompt editing, 100 KB output guard with Copy prompt only, explicit Execute/Interrupt/exit confirmations, and cached O(viewport) rendering*

- Depends on: F118
- Bump: `MINOR`
- Scope: opencode-style fullscreen TUI redesign with TrueColor/256-color theme, 2-line pill Top Bar + Context Meter, side-by-side rounded `From Model` / `To Model` cards (`╭─ ... ─╮`), fixed section geometry, terminal ANSI color rendering in `Log`, 100 KB output warning & prompt-only copy, inline `Prompt` editing everywhere, O(viewport) windowed rendering on multi-MB outputs, and explicit TUI exit/interrupt confirmation (`src/ui_sections.py`, `src/ui_info.py`, `src/ui_pager.py`, `src/ui_artifacts.py`, `src/ui_prompt.py`, `src/ui_viewers.py`, `src/ui.py`, `src/runner.py`).
- **Opencode-style 2-line Top Bar (`Session & Preamble Pills` + `Context & Step Token Meter`)**:
  - Replace the old single-line artifact-path title and bulky `Headers` table with a compact 2-line top header bar (keeping full `Headers` inspectable via hotkey `h`):
    - **Line 1 (Identity, Workdir, Sandbox & dynamic Preamble Pills):** render pill badges (`\033[38;2;...;48;2;...m TEXT \033[0m` with 256/16-color and `NO_COLOR` fallback) for `<session>`, `<step>`, `<workdir>` (dropping internal `~/.local/state/run-block/...` paths), `sandbox:<mode>`, and any dynamic non-transport preamble headers from `parse_bundle_header_items(sdir, include_transport=False)` (such as `Role`, `Task`, `Title`, etc., without hardcoding specific header names), right-aligned with the phase/status badge (`● START STEP`, `● RUNNING 1.2s`, `● END STEP · ok 0.6s`).
    - **Line 2 (Context & Step Token Meter):** display a visual context usage bar (`Context ▰▰▰▱▱▱▱▱▱▱ ~<used> / <compact_limit> (<pct>%)`), incoming vs outgoing tokens for the viewed step (`Step <k>: ↓~<in> tok (in)  ↑~<out> tok (out)`), and session totals (`Steps: <n> · Total: <dur>`).
- **Side-by-side rounded cards (`╭─ From Model ─╮` left │ `╭─ To Model ─╮` right) with fixed section heights**:
  - Render the workspace as two independent rounded box-drawing cards (`╭───╮`, `│`, `├─ ... ─┤`, `╰───╯` with a 1-column gap between them, eliminating vertical-over-horizontal line collisions) and a cohesive opencode TrueColor/256-color palette (muted inactive borders, accented active card/section border, soft row highlight instead of harsh white `\033[7m` inversion, and remove `\033[4m` underline from `# LINES CHARS ~TOKENS TIME KIND SOURCE` table headers):
    - **Left card (`From Model · Input`):** `Reasoning`, `Script` operations table, and `Input Log` (`1:Script`, `2:Thinking`, `3:Raw Response`).
    - **Right card (`To Model · Output`):** `Output` operations table, `Output Log` (`4:Output`, `5:Request Payload`), always-visible `Prompt` composer (with left accent bar `┃`), and `Actions`.
    - Phase visibility: in `START STEP`, the left card is populated while the right card awaits execution (`Output` empty, `Prompt` + `Actions` active); in `END STEP`, both cards are populated; in `START SESSION` (`<session>/0`) and `END SESSION`, render a single full-width rounded card (`To Model · Initial Bundle` for `START SESSION`, `Session Summary` for `END SESSION`).
  - Allocate fixed row heights to every section from the terminal viewport so sections never jump, shrink, or shift vertically as `Log` or `Prompt` content appears (eliminating whole-page `ov_scroll`), keeping `Prompt` always visible and giving `Log` the largest vertical share while keeping `Actions` compact.
- **Native terminal ANSI colors & syntax highlighting in `Log` (`src/runner.py`, `src/ui_sections.py`)**:
  - Preserve safe SGR color/style escape sequences (`\033[[0-9;]*m`) from the child PTY stream for TUI `Log` rendering (both live during `_StepExecution` and persisted alongside `<step>/out` so completed steps keep their terminal colors in TUI), while stripping non-SGR control sequences and keeping `<step>/out` (used for clipboard copy and LLM `tool_result` payloads) clean of ANSI escapes.
  - Apply terminal syntax/diff/status highlighting to `Input` script (`block.sh` / `fix.py`) and `Thinking` / `Response` views in `Log` when `_use_color()` is active.
- **Compact `Actions` pill buttons, single-line opencode footer, inline `Prompt` editor everywhere, and wheel scroll routing**:
  - Remove the question line (`Execute this block?` / `What next?`) and the multi-line hotkey legend from `Actions`; render horizontal pill buttons in `Actions` below 1–2 diagnostic/status lines, and move concise single-line key hints into the bottom footer bar.
  - Keep native terminal text selection without `Shift` (`?1007h`), disable wheel scrolling inside `Actions`, and route wheel scroll events while `Actions` is focused to scroll the active `Log` panel (`Output Log` on `RUNNING`/`END STEP`, `Input Log` on `START STEP`).
  - Always route `Prompt` creation and editing (`Write prompt` in `Actions`, hotkey `p`, and `e` on `Prompt`) to the built-in inline editor (`run_inline_editor()`), using external `$EDITOR` only on `E` / `Ctrl-E`.
- **No accidental TUI exit or interrupt (`Skip` removal, `Execute` safety confirmation, `Interrupt` confirmation, and explicit exit confirmation)**:
  - Remove `Skip / abort` from the fullscreen `START STEP` `Actions` menu: keep the default cursor on `Execute block` (asking an in-place confirmation `Safety warning detected. Execute anyway? [y/N]` inside `Actions` when `src/safety.py` findings exist). When the user wants to reply without running the script, they write a prompt (`Write prompt`) and use `Copy prompt only` (recording the step as `not-run` with `[<session>/<step>] NOT RUN: skipped by user; see prompt below.` plus `<step>/prompt.md` and advancing to `Paste reply` inside the TUI).
  - Protect `Interrupt (SIGINT)` during in-place execution (`dialogue == "running"`) against accidental `Enter` / keypresses by requiring an explicit confirmation (`Interrupt running block (SIGINT)? [y/N]`, defaulting to `No`) before sending `SIGINT` to the running child process group.
  - Rename `Complete session (--done)` to `End session`.
  - In `END STEP`, present `Copy output`, `Copy prompt only`, `Paste reply`, `Write prompt`, and `End session`.
  - Never exit the fullscreen TUI on `Esc` (use `Esc` strictly to return from panel fullscreen, search, or inline confirmation prompts to the main overview), and require an explicit confirmation prompt (`Leave fullscreen TUI? [y/N]`) on `Ctrl+C` or `q`.
- **100 KB large-output warning, confirmation, and `Copy prompt only`**:
  - When the outbound payload (`<step>/out` + `prompt.md`) exceeds `100 KB` (`LARGE_OUTPUT_WARN_BYTES = 100_000`), show a prominent warning in `Actions` (`⚠ Large output: <size> (~<tokens> tokens) exceeds 100 KB`), prompt `Large output (<size>). Copy full output anyway? [y/N]` when `Copy output` is triggered, and allow `Copy prompt only` to copy `[<session>/<step>] Output omitted (<size>); see user prompt below.` followed by `<step>/prompt.md` (opening the inline `Prompt` editor first if `prompt.md` is empty).
- **O(viewport) windowed rendering & step section caching for multi-MB outputs**:
  - Cache parsed step sections, operation tables, and token counts across keypresses in `_run_sections()` (invalidating only on file `mtime`/`size` change, live output growth, step switch, or terminal resize) and slice visible rows `col[top : top + height]` before width-formatting in `render_panel(..., wrap=False)` so cursor movement in `Actions` and scrolling stay instantaneous (`< 1 ms`) without flicker even on 2+ MB step outputs.
- Add and update unit tests in `tests/test_ui_sections.py`, `tests/test_ui.py`, `tests/test_ui_pager.py`, `tests/test_ui_artifacts.py`, `tests/test_ui_viewers.py`, and `tests/test_runner.py`.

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

# 🎯 [NEXT] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support

- Depends on: F102
- Depends on: F118 -> F125
- Bump: `PATCH`
- Fix `F102` review findings, add incremental `on_thinking` streaming callbacks, and add cloud/enterprise AI gateway compatibility in `src/agent.py` and `src/config.py`:
  - **Incremental SSE streaming & `on_thinking` callback (`iter_sse_events`, `_open_sse_request`, `stream_anthropic_messages`, `stream_openai_chat`, `request_model_turn`):** Yield `(event_name, data_str)` tuples incrementally as lines arrive from the HTTP response stream inside the `with` context instead of buffering the entire response into a `list` before returning from `_open_sse_request()`, so `on_text` and `on_thinking` (for Anthropic `thinking_delta` / initial `thinking` and OpenAI `reasoning_content` / `reasoning` deltas) callbacks fire live during streaming.
  - **Accurate total input context tokens across Anthropic and OpenAI-compatible providers (`normalize_usage_dict`, `_accumulate_usage`, `_reported_prompt_tokens`, `append_assistant_turn`):** Account for provider semantics where Anthropic `input_tokens` excludes `cache_read_input_tokens + cache_creation_input_tokens` whereas OpenAI-compatible `prompt_tokens` already includes `cached_tokens` (copied to `cache_read_input_tokens`), avoiding double-counting cached tokens when checking `RUN_BLOCK_COMPACT_TOKENS` and recording `last_input_tokens`.
  - **Cloud & enterprise AI gateway compatibility (`resolve_provider_endpoint`, profile `headers` / `auth_header`):** Recognize `/openapi` (e.g. GCP Vertex AI `.../endpoints/openapi`) alongside `/v1` and `/openai` in `resolve_provider_endpoint()` so it appends `/chat/completions` rather than `/v1/chat/completions`, and support optional profile `headers` (dict of custom HTTP headers) and `auth_header` (`"bearer"` or `"x-api-key"`) so Anthropic/OpenAI enterprise gateways (such as `claude-appgw`, LiteLLM, Cloudflare, Portkey, or Vertex proxies) can authenticate with either `x-api-key` or `Authorization: Bearer`.
- Add unit tests in `tests/test_agent.py` verifying incremental `on_text` and `on_thinking` emission before stream completion, OpenAI vs Anthropic compaction threshold token accounting, `/endpoints/openapi` URL resolution, and custom gateway headers.

# 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

- Depends on: D4, F114
- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`):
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

- Depends on: D5
- Depends on: F116
- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `src/runner.py` so session history forms an unambiguous DAG rather than relying solely on lexical step names.
- Align the parent-step DAG and time-travel model with the unified step node and six-panel TUI structure (`Headers`, `Reasoning`, `Script`, `Log`, `Prompt`, `Actions`) from `D11` and `F119`:
  - Treat each step `sN/k` as a single navigation node for `[`/`]` and `{`/`}`, while supporting two distinct branching points: pre-execution branching from `parent_step = k - 1` (re-generating, editing, or patching a proposed `Reasoning` + `Script` reply against the post-`k-1` workspace state) and post-execution branching from `parent_step = k` (forking from a completed step `k`'s `Output` by editing/adding a user `Prompt` via `p(rompt)` or reverting the workspace snapshot).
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

# 🎯 [NEXT] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats

- Depends on: F103
- Bump: `MINOR`
- Connect the built-in API agent loop (`F103`) and token/cache telemetry to the two-column fullscreen TUI control center (`F125`) and normal-mode cards (`src/ui.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **Global `Clipboard` / `API` mode & model profile switcher in TUI**:
    - Provide an in-TUI global mode switcher to toggle between `Clipboard` mode and `API` mode and select the active model profile for the session (displaying the active profile in `Headers`).
  - **API send (`Send output` / `Send prompt only` alongside `Copy output` / `Copy prompt only`) & live streaming in two-column TUI**:
    - When `API` mode (or a model profile) is active, present `Send output` (with the 100 KB large-output confirmation guard from `F125`) and `Send prompt only` (sending `[<session>/<step>] Output omitted (<size>); see user prompt below.` + `<step>/prompt.md`, or `[<session>/<step>] NOT RUN: skipped by user; see prompt below.` + `<step>/prompt.md` from `START STEP`) as the primary choices in `Actions` across `START SESSION`, `START STEP`, and `END STEP`, while keeping `Copy output`, `Copy prompt only`, `Write prompt`, and `End session` available in the menu (and `Send to model (<profile>)? [Y/n/a(uto)/c(opy)]` in inline cards).
    - Upon selecting `Send output` / `Send prompt only`, display live request/streaming progress inside `Actions`; as soon as the model response stream begins, open the new step view in fullscreen TUI and stream incoming reasoning live into the left `Input (From Model)` column (`Reasoning` and incoming `Thinking` `Log`), transitioning `Actions` to `Execute block` once the tool call / runnable block arrives.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), present `Write prompt`, `Send prompt only`, `Copy output`, and `End session` in `Actions` (and `[r(eply)/d(one)/q(uit)/i(nfo)]` in inline cards).
  - **Provider token & cache telemetry in `Headers` (`Context & Tokens`)**:
    - Display exact provider token usage (`input / output / cached` tokens for the session and current step), cache hit percentage, and remaining Anthropic cache TTL in the right `Headers` subpanel (`Context & Tokens`) and `END STEP` / `END SESSION` cards while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui.py`, `tests/test_ui_sections.py`, and `tests/test_cli.py`.

# 🎯 [NEXT] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

- Depends on: F88
- Bump: `MINOR`
- Scope: session archiving, `--clean` / `--purge`, and auto-archive on completion (`src/inspect_cmd.py`, `src/session_meta.py`, `src/config.py`, `src/cli.py`, `src/header.py`, `README.md`).
- **Archive-by-default in `run --clean` with explicit `--purge` for deletion**:
  - Update `run --clean [--keep N | --older-than DAYS | --max-size MB | --all] [--purge] [--yes] [session...]` so that by default it packs target session directories (including `<step>/reply.raw` and `<session>/chat.json`) into `<base_dir>/archive/<session>.tar.gz` and removes the unpacked directory from active `<base_dir>/`, while `--purge` permanently deletes target sessions (and/or matching archives).
- **Auto-archiving on session completion (`--done` and fullscreen TUI completion)**:
  - Automatically archive completed sessions upon `run --done` (or fullscreen TUI session completion), controlled by `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE`.
- **Archive listing & transparent restoration**:
  - Surface archived sessions in `run --list` (or `run --list --archive`) and transparently unpack/read archived sessions when accessed via `run -i <session>`, `run --show <session>`, or `run --retry <session>`.
- Add unit tests in `tests/test_inspect_cmd.py` and `tests/test_cli.py`.

# ⏸️ [HOLD] D9: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Defer external machine-readable runner contract until an external client is needed; built-in API agent mode (D10) runs in-process*

- Depends on: F79, F83, F88
- Design contract to let an external API/TUI/IDE client drive `run` cleanly without parsing TUI frames or overloading `-y`/`--yes`.
- Align with `F83` step outcome metadata in `<session>/<step>/meta.json` (`outcome`: `ok`/`failed`/`syntax-error`/`not-run`/`aborted`/`saved`, `exit_code`, `duration_ms`, `reason`, `fix_target`) and `D10`/`F88` in-process step structures to evaluate structured `--json` execution output for `<session>/<step>` (including safety findings, auto-repair/renumber notes, and clean `[sN/k]` LLM payload) and a two-phase `plan -> approve -> execute` CLI handshake for external clients.
- Coordinate with `F42` (`--done` completion state) and `F46` (`bundle_plan` metadata).
