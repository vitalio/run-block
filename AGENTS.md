# `run-block` (`run`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Product & Architectural Philosophy

- Human-in-the-loop terminal execution protocol: `run` (`vitalio/run-block`) is
  the execution stage of the `todo | context | run` pipeline. It ingests a
  `context-bundle-protocol` v1 bundle into `<session>/0` (or initializes a
  rule-only session on bare TTY invocation) and executes numbered agent blocks
  (`<session>/1`, `<session>/2`, ...) or full model replies (`-r` / `--run`) in
  isolated subshells with syntax checks, AST/regex safety scanning, interactive
  TUI cards, fullscreen `i(nfo)` inspection, targeted `--fix` patching, and
  clipboard handoff, and a machine-readable `--json` runner contract.
- Explicit visibility & pre-execution safety: every step is parsed and
  classified for risk before running (`--plan`), rendered in an open-right
  inline `START STEP` preview card (`MAX_CARD_COLS`, `RULE_COLS`; with
  operation breakdown, reasoning preview, and explicit `[y/n]` confirmation on
  safety warnings or
  step conflicts), and
  captured into `<session>/<step>/out` over a shared PTY/pipe descriptor
  preserving interleaved `stdout`/`stderr` order.
- Embedded execution rules (`agents/run.md` & `agents/run-api.md`): keep both
  embedded rules (`<= 80` columns, injected into `src/header.py` by `build.py`)
  strictly scoped to the in-session `{{cmd:run}}` block/tool execution protocol
  (`<session>/<step>`, `--fix` / `fix_target`, the `[<session>] DONE` completion
  marker, sandbox boundaries, and the untrusted output data boundary) without
  host operator flags (`-r`, `-c`,
  `--bundle-plan`, `--config`, `| run`) or general workflow rules from
  `agents-rules`. Update both files together whenever step numbering, `--fix`
  constraints, or session completion rules change.
- Scope boundary (`docs/adr/0005-json-runner-contract-and-api-client-extraction.md`):
  `run` is a session ledger, static risk scanner, OS sandbox executor,
  clipboard handler, and the fullscreen `i(nfo)` inspector laboratory
  (`docs/adr/0004-two-card-tui-layout.md`): it studies and edits artifacts through an external
  editor but never executes steps, pastes replies, or resolves conflicts. Do not add
  new LLM transport, model routing, or autopilot loops; external frontends
  integrate through the `--json` CLI and filesystem contract.
- Version line: the project stays on `0.x` during active development. Breaking
  changes ship as `MINOR` releases; never plan or cut a `MAJOR` release (`1.0.0`
  and above) unless the owner explicitly requests it.

## Cross-File Invariants

- Tool-agnostic tree: the repository, docs, tests, task text, and commit
  messages never name internal tools, hosts, home-directory paths, or the
  owning company; use neutral wording such as "an external frontend". The
  denylist lives in a local file outside the repository (for example under
  `$XDG_CONFIG_HOME`), and verification includes a case-insensitive
  `git grep -i -f <denylist>` over tracked files that must find nothing.

- Single-header stdlib imports & module order: declare all standard library
  imports, version/repository markers, `--help` tables, and embedded rule
  placeholders in `src/header.py` so `build.py` can strip intra-package imports
  and verify top-down `MODULE_ORDER` dependency ordering.
- Config precedence & secret isolation: resolve every setting in priority order
  `env > project .run-block.json > user config.json > default`. Filter
  repository `.run-block.json` through `PROJECT_CONFIG_ALLOWLIST` (never
  allowing hooks, commands, safety switches, sandbox, paths, or `update_url`);
  keep user `config.json` at `0600`; never reintroduce model profiles; and
  strip `SCRUBBED_ENV_VARS` (provider and AWS credentials) in
  `scrub_child_env()` across every sandbox mode.
- Nested `IN_RUN_BLOCK=1` guard: inside a running step, nested step execution
  (`<session>/<step>`, `--fix`, `--retry`), session initialization (`--start` or
  piped bundle), `--clean`, `--config` mutations, and `--sandbox` mutations
  exit `2`.
  `--done` marks `<session>/meta.json` completed (`completed`, `completed_at`,
  `completed_note`, `completed_report`) and queues a deferred `end_session`
  card in `<parent_sdir>/<parent_step>/deferred.json` so `END STEP` renders
  before `END SESSION`. Running a block on a completed session prompts for
  confirmation (`SESSION COMPLETED`, default `No`, or `-y`/`--yes`) before
  clearing completion. Models never call `--done`: a reply ending with a
  standalone `[<session>] DONE` line and no runnable block
  (`extract_done_marker()`)
  completes the session via `run -r` or `Paste from clipboard`, storing the
  preceding prose as `completed_report` for the `END SESSION` card and the
  `DONE` ribbon mark. When `auto_archive` (`RUN_BLOCK_AUTO_ARCHIVE`, default
  `true`) is enabled, completed sessions are packed (with `reply.raw`)
  into `<base_dir>/archive/<session>.tar.gz` after `END SESSION`
  or leaving fullscreen TUI; `--list [--archive]` and read-only `--sandbox`
  read archives in memory, while `-i`, `--show`, `--retry`, `--sandbox <mode>`,
  and step execution unpack them on access.
- Cancelled session start (`--start --confirm`): `q`, Ctrl+C, or EOF at the
  `START SESSION` card call `mark_session_cancelled()` (the only writer of the
  session `cancelled` marker; the session directory is kept) and exit `130`;
  with `--json-out` the document is `ok: false`, error code `cancelled`, and
  never `ok: true`. Step execution, `--fix`, and `--retry` on a cancelled
  session exit `2` without a `SESSION COMPLETED` prompt, and `--list` / `--clean`
  treat it like an aborted session. Without `--confirm` the card, exit codes,
  and json documents stay unchanged; the embedded rules do not mention it.
- Step outcomes & artifacts: persist structured `"outcome"` (`"ok"`, `"failed"`,
  `"syntax-error"`, `"not-run"`, `"aborted"`, `"saved"`, `"proposed"` —
  written by `--propose`, moved to `not-run` by `--reject`, run by
  `--headless`), `"exit_code"`, `"duration_ms"`, ISO-8601 UTC `"started_at"` /
  `"completed_at"`, optional `"reason"`, `"fix_target"`, and `"reasoning"`
  (also saved to `<step>/plan.md`) in `<session>/<step>/meta.json` (plus
  `"created_at"` in `<session>/meta.json`, set once on session
  initialization). Keep `[<session>/<step>] END (...)` exclusively as the
  stream marker inside `<step>/out`, while human/CLI status labels render
  `ok (<duration>)`, `exit <rc> (<duration>)`, `syntax-error (exit <rc>)`,
  `proposed (awaiting run)`, `not-run`, `aborted`, or `saved`.
- Verbatim model replies & `Log` views: `cmd_run_reply()` passes the untouched
  `run -r` / `-rc` reply to `cmd_normal()` / `cmd_fix()`, which persist it
  as `<step>/reply.raw` (reset with the step artifacts, never written for manual
  blocks). The `Output Log` `Raw` tab reuses `step_payload()` /
  `clipboard_payload()` (`src/ui_prompt.py`) for the current step so it matches
  the copied bytes exactly; `Term` and `Part` tabs come from the single
  `term_log_parts()` split, and each Log panel keeps its own tab in
  `PanelState.log_view` (`PART_LOG_MODES`).
- Bundle Input Protocol: keep `Bundle-*` transport headers (`Bundle-Name`,
  `Bundle-Command`, `Bundle-Protocol`, `Bundle-Boundary`, `Bundle-Workdir`,
  `Bundle-Mount`, `Bundle-Pre-Run`, `Bundle-Post-Run`) in
  `<session>/meta.json` only, forwarding non-transport preamble headers into
  `<session>/0` without overriding `Session`, `Next-Block`, `Workdir`,
  `Sandbox`, or `Date`. Persist `"scope": "system" | "user"` on every `bundle_plan["parts"]` entry
  (`classify_bundle_parts_for_api()` in `src/bundle_plan.py`), and assemble
  `<session>/0` (and `0.raw`) in `[system] -> ===== Session ===== -> [user]`
  delivery order while keeping header readers compatible with legacy
  top-of-file preambles. When `Bundle-Boundary: <nonce>` is present,
  deduplicate identical or contained non-root fragments, strip markers from
  `<session>/0` (keeping raw markers in `0.raw`), and store 1-based
  `line_start`/`line_end` offsets (never fragment text) in `bundle_plan`. Merge `-p`/`--prompt` and
  interactive `p(rompt)` notes only into a trailing root user `prompt` fragment
  (`chain: []`, `name: "Prompt"`), otherwise appending a new root `Prompt` part.
  Execute `Bundle-Pre-Run` (`get_session_pre_run()`) inside each step's shell
  process with `stdout` redirected to `/dev/null` and fail fast with
  `[<session>/<step>] PRE-RUN ERROR (exit <rc>)` on non-zero exit; run
  `Bundle-Post-Run` (`get_session_post_run()`) with `scrub_child_env()` on
  `<session>/0` and step output (`<step>/out`, `<step>/out.ansi`), failing
  closed with `[<label>] POST-RUN ERROR (exit <rc>): output suppressed by
  Bundle-Post-Run (<stderr_summary>)`.
- Shell lexing & static risk triage vs OS sandbox (`src/shell_lex.py`,
  `src/safety.py`, `src/sandbox.py`): `src/shell_lex.py` owns the single
  stack-based Bash quote/expansion/compound state machine (shared across
  top-level scripts, `$(...)`, `"$(...)"`, `${...}`, and `$((...))` /
  `((...))` without `_DP_CACHE` or speculative bare-`((` subshell
  disambiguation, with barrier-scoped double-quote inheritance and closer
  recovery), logical-line/heredoc folding, pure variable/array assignment
  parsing, and top-level (`depth == 0`) progress marker instrumentation
  (stopping `__RB_STEP__` markers on ambiguous nested `((` or unclosed
  constructs). `src/safety.py` consumes `src/shell_lex.py` primitives without
  duplicating quote or compound tokenizers, running `_analyze_python_ast()` on
  Python heredocs and standalone bare `python`/`python3 -c` literals without
  shell substitutions (masking only the decoded literal span so trailing tails
  still pass through `RISK_RULES`), while routing wrapped, chained, subshell,
  interpolated, attached-flag (`-Bc`, `-Ic`, `-Rc`), and opaque (`env -S`)
  `python -c` invocations through `_SHELL_EXEC_CMD_RE` and fail-closed
  `RISK_RULES` regex triage. Treat static risk scanning strictly as
  best-effort advisory triage; `scan_script_risks()` does not guarantee
  detection of backslash-escaped Python code outside quotes (such as
  `python3 -cimport\ os\;os.remove\('/tmp/x'\)` or `python3 -ceval\('1+1'\)`)
  or quoted executable names (such as `'python3' -c '...'`), because runtime
  isolation is enforced by `src/sandbox.py` (`bwrap` / `sandbox-exec` and
  `scrub_child_env()`). Keep shell analysis zero-dependency (no third-party
  Bash parser dependencies) and do not expand `_SHELL_EXEC_CMD_RE` or
  `_scan_shell()` to emulate full Bash option, redirection, or
  command-position grammar; prefer coarse fail-closed `RISK_RULES` matching
  (accepting rare false positives on inert mentions or non-`-c` script flags)
  and early `stop_markers` degradation over growing heuristics.
- Sandbox mounts: resolve the session working directory from `Bundle-Workdir`
  (falling back only to `Workdir` in `<session>/0`) and writable mounts only via
  `get_session_mounts()`, which drops `/`, `$HOME`, ancestors of `Workdir` or
  `$HOME`, the session base dir, secret subpaths, `.git` paths,
  `.context.bundle`, and `.run-block.json`. `build_sandbox_exec()` binds mounts
  after `Workdir` and before re-masking `.git/hooks`, `.context.bundle`, the
  base dir (read-only), and secret subpaths (hidden), so later masks win.
- External editor handoff: every external editor launch from the fullscreen
  TUI (`E`, built-in editor `Ctrl-E`, `p(rompt)`, `m(eta)`, non-`Prompt`
  `e(dit)`) runs inside `_ExternalEditorScreen` (`src/ui_editor.py`), the
  single owner of terminal-mode switches around the child editor (cursor,
  alternate screen, and the Alternate Scroll Mode `?1007h` that
  `_show_info_view()` enables, with no mouse tracking); `e` opens the built-in
  editor only for `Prompt` (`prompt.md`); built-in editor writes create the
  `*.orig` backup via `_artifact_backup_path()` before the first disk write and
  drop it when the artifact ends unchanged
  (`docs/adr/0002-inline-editor-and-editor-handoff.md`).
- Fullscreen step dialogue: `Actions` dialogue choices come only from an
  explicit `dialogue` argument (`session` from the `START SESSION` card,
  `start` from `confirm_execution()`, `end` from the `END STEP` card and
  `run -i`), never from history views. `START STEP` choices return
  `{"action": "decision"}` to `confirm_execution()`; validated pastes
  (`clipboard_reply_error()` in `src/reply.py`) are queued with
  `queue_pasted_reply()` and run by the `main()` loop after the current step
  (never recursively from the finished step), opening the next `START STEP`
  directly in the dialogue.
- Held alternate screen (`src/ui_pager.py`): only `alt_screen_enter()` /
  `alt_screen_release()` switch `?1049h`. `fullscreen_handoff()` results (a
  paste, a conflict `Append` / `Overwrite`) keep it held across the main
  loop; inline cards write through `main_screen_write()`, which keeps only
  the first write (the line closing the card under the TUI) and makes
  `confirm_execution()` / `offer_clipboard_copy()` open the TUI directly.
  Leaving (`q` -> `y`) prints that line and redraws the head's inline card,
  `cli.main()` releases the screen in `finally`, and `i` never leaves the TUI
  (`docs/adr/0004-two-card-tui-layout.md`).
- In-place fullscreen execution: `confirm_execution()` hands the
  `run_script()` executor to the `START STEP` view; `Execute script` starts a
  `_StepExecution(live=True)` (detached session, `stdin` from `/dev/null`, no
  stdout echo) that `_run_sections()` pumps through
  `_read_pager_key(wake_fd=..., timeout=...)` and turns into `END STEP` via
  `_finish_live()`, whose `reopen` kwargs keep history navigation and the inline
  card from re-offering the executed step. Inline and in-place runs share
  `_StepExecution` as the single spawn/persist path; a script edited in the view
  is re-validated for syntax and also runs in place
  (`docs/adr/0003-in-place-fullscreen-execution.md`).
  A conflict decided in the view runs via `run_script(auto_start=True)`, and an
  in-place run left with `q` -> `y` continues in the inline `END STEP` card.
- Dialogue confirmations & skips (`src/ui_dialogue.py`): `START STEP` has no
  skip choice; `Copy prompt only` records `not-run` via
  `record_prompt_only_skip()` and `confirm_execution()` returns
  `PROMPT_ONLY_SKIP`, so `run_script()` neither runs nor re-records the step.
  `Execute` with safety findings, `Stop execution (SIGINT)`, `q` / `Ctrl+C`
  (`quit_key="quit"`), copies above `large_output_bytes()`, and conflict
  `Overwrite step` / `Append as` require a modal Bottom Bar confirmation
  (`view.confirm`, `footer_line(modal=...)`; `y`/`Enter` confirm, other keys
  cancel), kept apart from expiring toasts (`TOAST_TTL_S`, monotonic deadline)
  and background `RUNNING` progress; `Esc`, `i`, and EOF never prompt, so
  line-mode input and card flows keep returning immediately.
- Terminal colors: `<step>/out`, clipboard copies, and `tool_result` payloads
  stay free of ANSI escapes (`clean_terminal_text()`); `_StepExecution.finish()`
  writes the SGR-only, line-aligned `<step>/out.ansi` only when the child
  emitted SGR (deleting a stale copy otherwise), and the TUI uses it only while
  it is not older than `out`.
- Fullscreen layout & caching: `src/ui_layout.py` is pure rendering (theme,
  Session Panel, cards, pills, footer, ribbon geometry); `src/ui_ribbon.py`
  models the card ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) and
  runs `_run_sections()`, which rebuilds head sections only when
  `_sections_key()` changes (step files, live `revision`, log views, width)
  and caches Step 0 / history card panels per label in `RibbonState.cache`
  keyed on the files, `PanelState.bundle_mode` (`o` model/tree toggle on
  `Step 0`), log tabs, and part cursor they read, with per-card
  focus state in `RibbonState.states` keyed by `(label, role)`
  (`docs/adr/0004-two-card-tui-layout.md`).
- Inline cards: `MAX_CARD_COLS: int | None = None` defaults to full terminal
  width, wrapping body, prompt, and status rows to `term_cols - 2` content
  columns (setting a positive integer `N` caps rows at
  `min(term_cols, N) - 2`), while `RULE_COLS = 48` sizes the top and bottom
  rules (`rule_cols()`). Inline cards never draw a right border, right corner,
  or right padding, and inline prompts (`prompt_yes_no_box()`,
  `confirm_execution()`, `offer_clipboard_copy()`) never watch `SIGWINCH`:
  they redraw only after an in-place artifact edit. Fullscreen TUI views keep
  handling resize (`docs/adr/0004-two-card-tui-layout.md`).

## Verification

- `python3 build.py && python3 build.py --check`
- `git grep -i -f <local denylist>` finds nothing (see Tool-agnostic tree)
- `python3 -m unittest discover -s tests`
