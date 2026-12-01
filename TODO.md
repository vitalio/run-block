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

# 🔎 [REVIEW] F109: Fix START/END STEP card symmetry, non-dimmed Stats, conflict C(opy) default, and session/step timestamps — *Symmetric START/END STEP cards with per-operation Output, non-dimmed Stats, conflict C(opy) default with existing Output in i(nfo), session/step ISO-8601 timestamps in meta.json and Headers, bold-underlined Parts header*

- Depends on: F93
Bump: `MINOR`
Refine `START STEP` / `END STEP` TUI cards, conflict prompt defaults, `Stats:` styling, and session/step timestamps in `src/ui.py`, `src/ui_prompt.py`, `src/ui_sections.py`, `src/session_meta.py`, and `src/runner.py` per `D11`:
  - **100-column cards, non-dimmed `Stats:`, and symmetric `START STEP` / `END STEP` previews (`src/ui.py`)**:
    - Keep normal-mode TUI cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `CLEAN SESSIONS`, `SESSION COMPLETED`) capped at `min(term_cols, 100)` display columns (`MAX_CARD_COLS = 100`).
    - Remove `"Stats:"` from the dimmed value list in `_colorize_kv_line()` so only the `Stats:` key label is dimmed while the stats value renders in normal foreground color.
    - Omit redundant per-section `(<stats>)` suffixes on card section headings whenever the card has only one content section whose stats equal the top-level `Stats:` (`Script:` when `START STEP` has no `Reasoning`; `Output:` when `END STEP` has no `Prompt`), showing per-section `(<stats>)` only when multiple sections contribute (`Reasoning (<stats>):` + `Script (<stats>):`, or `Output (<stats>):` + `Prompt (<stats>):`).
    - Make `END STEP` card structure symmetric with `START STEP`: instead of dumping the raw trailing lines of `<step>/out` (already visible in the terminal above the card in normal mode), render `Output` as the per-operation (`Part`) execution breakdown matching `Script` operations (`1. [<tag>] <lines> · <chars> · ~<tok> · <duration>`, flagging `(failed)` on the failing operation, and falling back to a concise summary line when no operation steps exist), followed by optional `Prompt` preview lines.
  - **Conflict prompt with default `C(opy)` and existing step `Output` visibility (`src/ui.py`, `src/ui_prompt.py`, `src/runner.py`)**:
    - On step-number conflicts (`already exists`), make copying the existing step result (`<step>/out` + optional `<step>/prompt.md`) the default `Enter` / `c` action and drop `h(eaders) r(easoning) s(cript)` from the conflict prompt: `-> Execute this block? [C(opy)/a(ppend)/o(verwrite)/n] · i(nfo):` (or `[a(ppend)/n] · i(nfo):` when a previous step is missing and no output exists to copy).
    - Pass the existing step `<step>/out` and metadata into `confirm_execution()` / `_show_info_fullscreen()` when a step already exists so opening `i(nfo)` on an already-executed step displays its existing `Output` alongside the candidate `Script`.
  - **Session & step timestamps, fullscreen `Stats:`, and `Parts` table header styling (`src/session_meta.py`, `src/ui_sections.py`, `src/ui.py`)**:
    - Persist exact ISO-8601 UTC creation/execution timestamps (`created_at` in `<session>/meta.json`; `started_at` / `completed_at` in `<session>/<step>/meta.json`).
    - In fullscreen `Headers` (`Session Headers │ Step Headers`), surface the session start timestamp in `Session Headers` and the step timestamp plus total step `Stats:` in `Step Headers`.
    - Remove inverse video (`\x1b[7m`) from the `Parts` table header row (`# % CHARS LINES ~TOK TIME KIND SOURCE`) in `_colorize_bundle_lines()`, styling the header with bold/underline or accent color so `\x1b[7m` background highlight belongs exclusively to the active cursor row.
Add and update unit tests in `tests/test_ui.py`, `tests/test_ui_sections.py`, `tests/test_ui_history.py`, and `tests/test_runner.py`.
Progress note: commits `803bcdb..3667967` are on `main` (without a version bump) plus an uncommitted 2-line `README.md` edit in the work tree.

# 🎯 [NEXT] F114: Support Bundle-Workdir and Bundle-Mount file/directory sandbox mounts in bwrap, Seatbelt, and safety checks

- Bump: `MINOR`
- Support `Bundle-Workdir` and `Bundle-Mount` protocol headers for tool-agnostic file and directory sandbox mounts in `src/session_meta.py`, `src/bundle.py`, `src/runner.py`, `src/safety.py`, `src/ui_info.py`, and `AGENTS.md` per `todo-flow` ADR 0006:
  - **`Bundle-Workdir` & `Bundle-Mount` resolution, safety validation, and legacy header cleanup (`src/session_meta.py`, `src/bundle.py`, `src/ui_info.py`)**:
    - In `_session_bundle_workdir()` and `format_start_bundle()`, resolve the session working directory from `Bundle-Workdir` (falling back only to `Workdir` in `<session>/0`, removing the legacy `Work-Dir` / `work-dir` alias), storing `Bundle-Workdir` and `Bundle-Mount` as transport headers in `<session>/meta.json` while rendering `Workdir: <wdir>` in `<session>/0`.
    - Trim `HIDDEN_SESSION_HEADER_KEYS` in `src/session_meta.py` to the five canonical `<session>/0` envelope headers (`session`, `next-block`, `workdir`, `sandbox`, `date` — dropping legacy `block` and `work-dir`), and remove `FULLSCREEN_HIDDEN_HEADER_KEYS` (including hardcoded `chat-lang`) from `src/session_meta.py` and `src/ui_info.py` so fullscreen `i(nfo)` renders all session headers without domain-specific filtering.
    - Add `get_session_mounts(session_dir: Path | None = None, headers: list[tuple[str, str]] | None = None) -> list[Path]` in `src/session_meta.py` parsing comma-separated paths from `Bundle-Mount`, resolving them via `expanduser().resolve()`, and filtering them through strict safety guards: require `p.exists()`, and reject `/`, `$HOME`, `run-block`'s session `base_dir`, any ancestor of `wdir` or `$HOME`, secret subpaths (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.kube`, `~/.config/gh`, `~/.config/gcloud`), `.git/hooks`, `.context.bundle`, and `.run-block.json`.
    - Update `format_sandbox_header()` in `src/bundle.py` (and callers in `src/inspect_cmd.py`, `src/ui.py`, `src/ui_info.py`) to surface active mounts when present (e.g. `strict (rw: Workdir, +N mount(s), /tmp; secrets: hidden; net: on)`).
  - **Linux `bwrap` and macOS Seatbelt file/directory mounts (`src/safety.py`, `src/runner.py`)**:
    - Pass `mounts=get_session_mounts(sdir)` from `run_script()` in `src/runner.py` to `build_sandbox_exec()`.
    - In `build_sandbox_exec()` for Linux `bwrap`: for each validated path `mpath` in `mounts`, add `["--bind", str(mpath), str(mpath)]` (supporting both individual files such as `~/tickets/TODO.md` and `~/tickets/TODO_ARCHIVE.md` and directories); when `mpath.is_dir()`, re-protect `mpath / ".git" / "hooks"` and `mpath / ".context.bundle"` with `--ro-bind` if present, keeping `bdir` (`--ro-bind`) and secret subpaths (`--tmpfs`) masked afterward.
    - In `build_sandbox_exec()` for macOS Seatbelt (`sandbox-exec`): add `(allow file-write* (literal "<mpath>"))` when `mpath.is_file()` and `(allow file-write* (subpath "<mpath>"))` when `mpath.is_dir()` (followed by `(deny file-write* ...)` rules for `.git/hooks`, `.context.bundle`, `bdir`, and secret subpaths).
  - **Path boundary awareness in `src/safety.py`**:
    - Update `summarize_script_actions()` / `analyze_script()` to accept optional `mounts: list[Path] | None = None` so operations targeting explicitly mounted paths are recognized cleanly.
  - Update `AGENTS.md`, `README.md`, and add unit tests in `tests/test_safety.py`, `tests/test_bundle.py`, `tests/test_ui.py`, and `tests/test_runner.py` covering file-level and directory-level `Bundle-Mount` handling in `bwrap` and Seatbelt, rejection of unsafe mount targets (`.context.bundle`, `~/.ssh`, `$HOME`, `/`, `base_dir`), read-only parent directory preservation, removal of legacy `work-dir`/`block` and `FULLSCREEN_HIDDEN_HEADER_KEYS`, and full header display in fullscreen `i(nfo)`.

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

# 🎯 [NEXT] F115: Split src/ui_info.py pager, viewers, and step section loop into focused modules

- Depends on: F109
Bump: `PATCH`
Perform a pure structural split of `src/ui_info.py` (~1743 lines) into focused modules under the ~1000-line guideline without changing runtime behavior:
  - Extract low-level pager key parsing, raw TTY key reading, scroll math, and frame composition (`_parse_pager_line`, `_read_pager_key`, `_apply_pager_scroll`, `_compose_pager_frame`) into a dedicated pager module or clean boundary.
  - Separate the `PART` / `BUNDLE` / operation viewer screens (`_build_part_screen`, `_build_operation_screen`, `_open_part_viewer`, `_open_operation_viewer`) from the step section loop (`_run_sections` / `src/ui_sections.py`) and artifact editor helpers (`_edit_artifact`, `_prompt_artifact`, `_open_meta`).
  - Update `MODULE_ORDER` in `build.py`, rebuild `./run` (`python3 build.py && python3 build.py --check`), and verify the full unit test suite passes without regressions.

# 🎯 [NEXT] F116: Separate fullscreen Script/Output/Log sections, side-by-side split, default Parts cursor, and Prompt deletion

- Depends on: F115
Bump: `MINOR`
Redesign the fullscreen step `i(nfo)` sections and navigation across `src/ui_sections.py`, `src/ui_info.py`, and `README.md`:
  - **Five distinct fullscreen sections (`Headers`, `Reasoning`, `Script │ Output`, `Log`, `Prompt`) with visual spacing**:
    - Add a blank separator line between sections in `render_sections_overview()` so the fullscreen overview is clean and uncramped.
    - Separate `Script`, `Output`, and `Log`:
      - `Script` (`s`) always displays the script operations breakdown (`_format_script_breakdown`) and opens the selected operation slice from `block.sh` (never `<step>/out`).
      - `Output` (`o`) always displays the per-operation execution output breakdown (`_format_output_breakdown` from `op_timings`) and opens the selected operation output slice.
      - `Log` (`l`) displays the raw terminal output stream (`<step>/out`, showing the trailing lines in overview mode and the full scrollable log when expanded via `l`).
    - When both `Script` and `Output` are present and terminal width permits (`>= 80` cols), render `Script │ Output` side-by-side in overview mode (Norton Commander two-panel style).
  - **Direct section hotkeys (`h`/`r`/`s`/`o`/`l`/`p`), default `Parts` cursor, and `Parts <-> Full` toggle**:
    - Remove `Tab` / `Shift-Tab` cycling between sections and remove the legacy `v(iew)` temporary-file report dump; navigate sections directly via `h`, `r`, `s`, `o`, `l`, `p` (plus `Enter` and `Esc`).
    - When expanding `Script` (`s`) or `Output` (`o`), activate `Parts` cursor navigation (`Up`/`Down` or `j`/`k`, `Enter` to inspect part) by default on entry, and provide a hotkey toggle between the `Parts` breakdown table and the full raw script/output text.
  - **Fullscreen `Prompt` deletion with confirmation**:
    - Inside the expanded fullscreen `Prompt` (`p`) section, bind `d` to delete `<step>/prompt.md` after an inline confirmation prompt (`Delete prompt? [y/N]`), refreshing the step view and removing the `Prompt` section when confirmed.
  - Add unit tests in `tests/test_ui_sections.py` and `tests/test_ui.py` covering the 5-section layout, side-by-side `Script │ Output` rendering, separate `Script` vs `Output` operation viewers, default `Parts` cursor activation, `Tab`/`v` removal, and `Prompt` deletion confirmation, and sync fullscreen keybindings in `README.md`.

# 🎯 [NEXT] F113: Render terminal Markdown in Reasoning section on START STEP cards and fullscreen info

- Depends on: F116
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

# 🎯 [NEXT] F117: Add in-TUI pager search, minimalist inline text editor with $EDITOR handoff, and SGR mouse/pane resize

- Depends on: F113
Bump: `MINOR`
Add interactive search, a minimalist built-in text editor (`src/ui_editor.py`), and SGR mouse/pane resizing to the fullscreen TUI (`src/ui_info.py`, `src/ui_sections.py`, `src/ui_editor.py`, `build.py`):
  - **In-TUI search (`/`, `n`, `N`)**:
    - Support `/` in fullscreen overview and expanded section/part/log views to enter a search query in the footer bar, highlight matching spans with ANSI styling, and jump forward/backward between matches with `n` / `N`.
  - **Minimalist built-in text editor with seamless `$EDITOR` handoff (`src/ui_editor.py`)**:
    - Provide a lightweight stdlib in-TUI multiline editor (`e`) for `Prompt`, `Script`, and `Output` supporting cursor movement, UTF-8 text insertion/deletion, line editing, save (`Ctrl-S`), and cancel (`Esc`) without leaving the alternate screen.
    - Bind a dedicated hotkey (`E` / `Ctrl-E`) inside the built-in editor to open the external `$EDITOR`: flush any in-memory buffer edits before spawning `$EDITOR`, reload the file back into the in-TUI editor upon `$EDITOR` exit, and detect concurrent external disk changes via `mtime`/`sha256` (auto-reloading when clean, or prompting `[o(verwrite)/r(eload)/Esc]` when dirty).
  - **SGR mouse tracking & resizable panes**:
    - Enable SGR mouse tracking (`\033[?1000h\033[?1002h\033[?1006h`) while preserving full keyboard-only operation: click section headers or `Part` rows to focus/open, scroll panes with the mouse wheel, and resize section heights or the `Script │ Output` split via mouse drag or keyboard resize hotkeys (`+`/`-`).
  - Add unit tests in `tests/test_ui_sections.py` and `tests/test_ui.py` covering search highlighting/navigation, in-TUI editor buffer operations and external `$EDITOR` reload/conflict handling, and SGR mouse event parsing.

# 🎯 [NEXT] F118: Unify fullscreen STEP lifecycle (review -> live executing -> overview) and in-TUI clipboard paste (run -rc)

- Depends on: F117
Bump: `MINOR`
Merge fullscreen `START STEP` and `END STEP` into a single continuous fullscreen `STEP <session>/<step>` control center with live execution streaming and in-TUI clipboard paste (`src/ui_sections.py`, `src/ui_info.py`, `src/ui_prompt.py`, `src/runner.py`, `src/reply.py`):
  - **Unified fullscreen `STEP` state machine (`script review` -> `script executing` -> `step overview`)**:
    - `script review`: inspect `Headers`, `Reasoning`, and `Script` parts (no `Output` yet), add/edit/delete `Prompt`, and approve (`Enter`/`y`/`a`/`o`) or reject (`n`) execution directly inside fullscreen mode.
    - `script executing`: on approval, transition in place without exiting fullscreen; populate `Output` parts live in the right pane (`Script │ Output`) as each operation completes while streaming raw child PTY output into the `Log` section below (expandable to fullscreen live terminal view via `l`).
    - `step overview`: once execution finishes, transition in place to completed step overview with `Headers`, `Reasoning`, side-by-side `Script │ Output` parts, `Log`, and `Prompt`.
  - **Continuous in-TUI clipboard copy & paste workflow (manual chat mode without exiting fullscreen)**:
    - Copy step output (`+ prompt.md`) to clipboard from fullscreen mode (`c` / `y`) with an inline footer confirmation while remaining in fullscreen `step overview`.
    - Add an in-TUI clipboard paste hotkey (`v` / `P`, equivalent to `run -rc`) that reads a model reply from the system clipboard (`read_clipboard_text()` / `extract_reply_block()`): when valid for the active session, materialize the new step and transition the fullscreen TUI directly into `script review` on that new step (with `[`/`]` history navigation available to inspect previous steps). If the pasted reply has a step-number conflict or was already executed in another terminal, open the new step in `script review` with the inline `Conflict:` warning banner (`[C(opy)/a(ppend)/o(verwrite)/n]`).
  - Add unit tests in `tests/test_ui_sections.py`, `tests/test_runner.py`, and `tests/test_reply.py` covering in-TUI `review -> executing -> overview` state transitions, live `Output`/`Log` updates, and in-TUI clipboard paste with normal and conflicting step numbers.

# 🎯 [NEXT] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support

- Depends on: F102
- Depends on: F118
- Bump: `PATCH`
- Fix `F102` review findings and cloud/enterprise AI gateway compatibility in `src/agent.py` and `src/config.py`:
  - **Incremental SSE streaming (`iter_sse_events`, `_open_sse_request`, `stream_anthropic_messages`, `stream_openai_chat`):** Yield `(event_name, data_str)` tuples incrementally as lines arrive from the HTTP response stream inside the `with` context instead of buffering the entire response into a `list` before returning from `_open_sse_request()`, so `on_text` callbacks fire live during streaming.
  - **Accurate total input context tokens across Anthropic and OpenAI-compatible providers (`normalize_usage_dict`, `_accumulate_usage`, `_reported_prompt_tokens`, `append_assistant_turn`):** Account for provider semantics where Anthropic `input_tokens` excludes `cache_read_input_tokens + cache_creation_input_tokens` whereas OpenAI-compatible `prompt_tokens` already includes `cached_tokens` (copied to `cache_read_input_tokens`), avoiding double-counting cached tokens when checking `RUN_BLOCK_COMPACT_TOKENS` and recording `last_input_tokens`.
  - **Cloud & enterprise AI gateway compatibility (`resolve_provider_endpoint`, profile `headers` / `auth_header`):** Recognize `/openapi` (e.g. GCP Vertex AI `.../endpoints/openapi`) alongside `/v1` and `/openai` in `resolve_provider_endpoint()` so it appends `/chat/completions` rather than `/v1/chat/completions`, and support optional profile `headers` (dict of custom HTTP headers) and `auth_header` (`"bearer"` or `"x-api-key"`) so Anthropic/OpenAI enterprise gateways (such as `claude-appgw`, LiteLLM, Cloudflare, Portkey, or Vertex proxies) can authenticate with either `x-api-key` or `Authorization: Bearer`.
- Add unit tests in `tests/test_agent.py` verifying incremental `on_text` emission before stream completion, OpenAI vs Anthropic compaction threshold token accounting, `/endpoints/openapi` URL resolution, and custom gateway headers.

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

- Depends on: D5
- Depends on: F116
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

# 🎯 [NEXT] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats

- Depends on: F103
Bump: `MINOR`
Connect the built-in API agent loop (`F103`) and token/cache telemetry to the unified fullscreen TUI control center (`F118`) and normal-mode cards (`src/ui.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **API send & live `awaiting reply` streaming in fullscreen TUI and cards**:
    - When a model profile is active, bind the primary send action (`Enter`/`y`) in `START SESSION` and `step overview` / `END STEP` to send the bundle or `[<session>/<step>]` result (`+ prompt.md`) to the model profile (`Send to model (<profile>)? [Y/n/a(uto)/c(opy)]`), while preserving `c(opy)` for clipboard mode.
    - Automatically transition the step to `awaiting reply` upon sending to the API, streaming incremental SSE model reasoning and tool-call progress (`B20`) live into the `Reasoning` section in fullscreen TUI (or terminal in card mode) until the next proposed block transitions the view into `script review` on step `<k+1>`.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), present `[r(eply)/d(one)/q(uit)/i(nfo)]` so the user can answer via `Prompt` (`r`), confirm session completion (`d`, promoting the model summary to `completed_note`), or exit (`q`).
  - **Provider token & cache telemetry**:
    - Display provider token usage, cache hit percentage, and remaining Anthropic cache TTL in `Stats:` across `END STEP`, `END SESSION`, and fullscreen `Step Headers` while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui.py` and `tests/test_cli.py`.

# ⏸️ [HOLD] D9: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Defer external machine-readable runner contract until an external client is needed; built-in API agent mode (D10) runs in-process*

- Depends on: F79, F83, F88
- Design contract to let an external API/TUI/IDE client drive `run` cleanly without parsing TUI frames or overloading `-y`/`--yes`.
- Align with `F83` step outcome metadata in `<session>/<step>/meta.json` (`outcome`: `ok`/`failed`/`syntax-error`/`not-run`/`aborted`/`saved`, `exit_code`, `duration_ms`, `reason`, `fix_target`) and `D10`/`F88` in-process step structures to evaluate structured `--json` execution output for `<session>/<step>` (including safety findings, auto-repair/renumber notes, and clean `[sN/k]` LLM payload) and a two-phase `plan -> approve -> execute` CLI handshake for external clients.
- Coordinate with `F42` (`--done` completion state) and `F46` (`bundle_plan` metadata).
