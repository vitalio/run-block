# 🔎 [REVIEW] F122: Add multi-mode Log panel (part view, raw input/output, model request/response with reply.raw) and Script+Log split fullscreen — *Log panel gains Input/Output/Request/Response/Thinking views (1-5, Left/Right), Enter shows Script parts in Log, fullscreen Script keeps Log below with l/Esc round-trip; model replies persisted verbatim to <step>/reply.raw*

- Depends on: F121
- Bump: `MINOR`
- Scope: `Log` panel display modes, `<step>/reply.raw` persistence, and `Script` fullscreen bottom `Log` split (`src/ui_sections.py`, `src/ui_viewers.py`, `src/reply.py`, `src/runner.py`).
- **Persist exact model replies (`<session>/<step>/reply.raw` in `src/reply.py`, `src/runner.py`)**:
  - Save the raw incoming model reply text verbatim to `<session>/<step>/reply.raw` whenever a step is created via `run -r`, `run -rc`, or an API assistant turn.
- **Multi-mode `Log` panel & part inspection (`src/ui_sections.py`, `src/ui_viewers.py`)**:
  - Pressing `Enter` on a selected part in `Script` (`Input` or `Output`) opens that part's content directly inside the `Log` panel.
  - When `Script` is expanded to panel-fullscreen mode (`s`), keep the `Log` panel visible at the bottom of the screen so part contents can be read immediately while browsing parts; pressing `l` expands `Log` itself to full screen, and pressing `Esc` from fullscreen `Log` restores the previous mode (fullscreen `Script` or step overview).
  - Support 7 display views in `Log`:
    1. selected `script input part` content
    2. selected `script output part` content
    3. raw `Script input log` (`block.sh` / `fix.py`) — default in `START STEP`
    4. raw `Script output log` (cleaned `<step>/out`) — default in `END STEP`
    5. `Model request` — exact payload to be sent / sent to the model (`<session>/0` or `<step>/out` + `prompt.md` including protocol/security reminders, or API request messages)
    6. `Model response` — exact raw reply received from the model (`<step>/reply.raw`)
    7. `Model thinking / reasoning` — full model reasoning (`plan.md` / thinking stream).
  - Allow explicit switching between raw `Log` views (`Input` / `Output` / `Request` / `Response` / `Thinking`) via `Left`/`Right` arrows when `Log` is focused as well as dedicated hotkeys, exiting part-view mode when switching to a raw view.
- Add unit tests in `tests/test_reply.py`, `tests/test_ui_sections.py`, and `tests/test_ui_viewers.py`.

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

# 🎯 [NEXT] F124: Add quest-dialogue Actions menu, compact START STEP prompt cleanup, in-TUI clipboard copy/paste with session check, and run -i

- Depends on: F122
- Bump: `MINOR`
- Scope: interactive quest-dialogue `Actions` panel, compact `START STEP` prompt cleanup, in-TUI clipboard copy -> paste flow with strict session validation, fullscreen session completion, and `run -i` entrypoint (`src/ui.py`, `src/ui_sections.py`, `src/ui_info.py`, `src/ui_prompt.py`, `src/reply.py`, `src/inspect_cmd.py`, `src/cli.py`, `src/header.py`).
- **Compact `START STEP` card prompt cleanup (`src/ui.py`, `src/ui_prompt.py`)**:
  - Remove `h(eaders) r(easoning) s(cript)` (`START_STEP_VIEW_KEYS` in `src/ui.py` and `START_STEP_SECTION_KEYS` in `src/ui_prompt.py`) from the compact `START STEP` card prompt, keeping only `i(nfo)` and the primary answer options (`-> Execute this block? [Y/n] · i(nfo):` / `[y/n] · i(nfo):` or `[C(opy)/a(ppend)/o(verwrite)/n] · i(nfo):` on conflict).
  - Drop dead `v`/`view` and `e`/`edit` mappings from `read_clipboard_key()`, `_parse_confirm_line()`, and `read_confirm_key()` in `src/ui_prompt.py`.
  - Keep compact card behavior unchanged in normal inline mode.
- **Quest-dialogue `Actions` panel (default active panel, hotkey `a`) & step diagnostics (`src/ui_sections.py`, `src/ui_info.py`, `src/ui_prompt.py`)**:
  - Place the `Actions` panel at the bottom of the fullscreen view and focus it by default when opening a step (`PanelState.focus = "Actions"`).
  - Render step warnings, diagnostics, and status messages (pre-execution safety warnings, step conflicts, analyzer notes, post-execution exit/error summary, fix attempt status, protocol violation warnings, renumbered notes, prompt-injection warnings, and clipboard copy/paste feedback) concisely inside `Actions` above the interactive dialogue menu.
  - Present the current step question and a selectable list of dialogue choices in `Actions` (`_action_items()`, `actions_section()`, `_run_sections()`) navigated with `Up`/`Down` arrows (`j`/`k`) and activated with `Enter` (in addition to direct hotkeys), while keeping auxiliary panel/artifact actions (`p(rompt)`, `e(dit)`/`E`, `m(eta)`, `[ ] { } b: history`, `+/-`):
    - In `START STEP` (`script review`): mirror the card question (`Execute this block?`) and choices without `i(nfo)` (`Execute block` selected by default when no safety warnings exist, `Skip / abort`, or conflict choices `Copy existing result` / `Append as <step>` / `Overwrite step` / `Cancel`, plus `Write / edit prompt`), returning the chosen decision from fullscreen TUI to `confirm_execution()`.
    - In `END STEP` (`step overview`): present dialogue choices:
      1. `Copy to clipboard` (selected by default)
      2. `Paste from clipboard`
      3. `Write / edit prompt`
      4. `Complete session (--done)`
- **In-TUI clipboard copy -> paste dialogue flow & strict session validation (`src/ui_sections.py`, `src/reply.py`)**:
  - Selecting `Copy to clipboard` (`Enter` when highlighted, or `y`/`c`) copies the step output (`+ prompt.md`) to the system clipboard in place without exiting fullscreen mode, displays the copy confirmation status inside `Actions`, and automatically advances the `Actions` dialogue cursor to `Paste from clipboard` so the next `Enter` press triggers clipboard paste.
  - Selecting `Paste from clipboard` (`Enter` when highlighted, or hotkey `v`) reads and validates the clipboard reply without leaving fullscreen:
    - If the clipboard block explicitly targets another session (`extracted_sess` != current `<session>` and not `None`), is empty, contains a non-reply artifact, or lacks a valid runnable `run` / `--fix` block, remain on the current step, redraw `Actions` with the error message (for example, `✗ Clipboard block belongs to session s810 (expected s811)` or the extraction error), and re-present the `Copy to clipboard` / `Paste from clipboard` dialogue choices.
    - If the clipboard contains a valid block for the current session, materialize the new step (and `<step>/reply.raw`) and transition the fullscreen TUI into `START STEP` on the new step (or show the conflict choices in `Actions` if the step number conflicts).
  - Selecting `Complete session (--done)` marks the active session completed directly from the TUI (with optional inline completion note prompt).
- **Direct CLI fullscreen entrypoint (`run -i` / `run --info` in `src/inspect_cmd.py`, `src/cli.py`, `src/header.py`)**:
  - Add `run -i [session[/step]]` / `run --info [session[/step]]` to open the fullscreen TUI for any existing session or step (defaulting to the latest step of the latest session) while preserving `i(nfo)` entry from inline cards.
- Add unit tests in `tests/test_ui_sections.py`, `tests/test_ui.py`, `tests/test_reply.py`, and `tests/test_cli.py`.

# 🎯 [NEXT] F118: Add in-place fullscreen script execution with live Script Output parts and Log streaming

- Depends on: F124
- Bump: `MINOR`
- Scope: in-place fullscreen `script executing` lifecycle without leaving the alternate screen (`src/runner.py`, `src/ui_sections.py`, `src/ui_info.py`, `src/ui_prompt.py`).
- **Stay in fullscreen across `script review` -> `script executing` -> `step overview`**:
  - When a step is approved from the fullscreen `Actions` dialogue in `START STEP` (or launched via `run -i` / fullscreen mode), execute the step inside the fullscreen TUI instead of dropping back to the normal terminal screen.
  - Transition in place to `script executing`: show live execution status in `Actions`, populate `Script Output` operation parts live as `_StepStreamFilter` events complete, and stream child `stdout`/`stderr` output live into the `Log` panel below while keeping TUI resize and scroll responsive.
  - Transition in place to `END STEP` (`step overview`) as soon as child execution finishes: refresh `Step Headers` (exit code and total duration), finalize `Script Output` operation timings, set `Log` to raw output view, and focus `Actions` with the `Copy to clipboard` / `Paste from clipboard` dialogue cursor ready on `Copy to clipboard`.
- Add unit tests in `tests/test_runner.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py`.

# 🎯 [NEXT] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support

- Depends on: F102
- Depends on: F118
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
- Connect the built-in API agent loop (`F103`) and token/cache telemetry to the unified fullscreen TUI control center (`F118`) and normal-mode cards (`src/ui.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **Global `Clipboard` / `API` mode & model profile switcher in TUI**:
    - Provide an in-TUI global mode switcher to toggle between `Clipboard` mode and `API` mode and select the active model profile for the session.
  - **API send & live `awaiting reply` streaming in fullscreen `Actions` dialogue and cards**:
    - When `API` mode (or a model profile) is active, present `Send to API (<profile>)` as the primary dialogue choice (`Enter`/`y`) in the fullscreen `Actions` menu (and `Send to model (<profile>)? [Y/n/a(uto)/c(opy)]` in inline cards) across `START SESSION` and `step overview` / `END STEP`, while keeping `Copy to clipboard` available in the dialogue list.
    - Upon selecting `Send to API`, display the live request/streaming progress inside `Actions`; as soon as the model response stream begins, open the new step view in fullscreen TUI and stream incoming reasoning live into the `Reasoning` panel while streaming model `thinking` (when present) into the `Log` panel (`Model thinking / reasoning` view from `F122`), transitioning `Actions` to the `Execute this block?` dialogue once the tool call / runnable block arrives.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), present dialogue choices in `Actions` (`Reply via prompt`, `Complete session (--done)`, `Copy to clipboard`, `Quit`) and `[r(eply)/d(one)/q(uit)/i(nfo)]` in inline cards.
  - **Provider token & cache telemetry**:
    - Display provider token usage, cache hit percentage, and remaining Anthropic cache TTL in `Stats:` across `END STEP`, `END SESSION`, and fullscreen `Step Headers` while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui.py` and `tests/test_cli.py`.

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
