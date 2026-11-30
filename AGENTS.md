# `run-block` (`run`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Architecture & Module Boundaries

- `src/header.py` — `--help` row tables (`HELP_*`), standard library imports,
  version/repo markers, and embedded rule placeholders (`EMBEDDED_RULE_BASH`,
  `EMBEDDED_RULE_API`) populated by `build.py`.
- `src/config.py` — layered settings resolution (`_SETTING_SPECS`,
  `get_setting()` with precedence `env > project .run-block.json > user
  config.json > default`), `0600` config writes, model profile/role and
  parent-only API key resolution, child pager env defaults, and `usage_text()`.
- `src/session_meta.py` — session/step `meta.json` persistence, lifecycle state
  (`done`, `active`, `bundle-only`, `empty`), bundle header parsing,
  `Workdir`/`Sandbox` resolution, and `IN_RUN_BLOCK=1` deferred `end_session`
  card state.
- `src/safety.py` — Bash/Python AST and regex operation classifier, safety risk
  scanner, `run --plan` JSON output, sandbox wrappers, `scrub_child_env()`, and
  `RUN_BLOCK_APPROVE_CMD` validator hook.
- `src/ui.py` — ANSI/UTF-8 display-width primitives, token counting and stats
  formatting, and open-right box-drawing TUI cards (`START SESSION`,
  `START STEP`, `END STEP`, `END SESSION`, `NOT RUN`, `SYNTAX ERROR`).
- `src/ui_info.py` — alternate-screen fullscreen `i(nfo)` inspector, bundle/step
  breakdown tables, cursor navigation (`Tab` / `Enter` / `n` / `N`), and `PART`
  / `BUNDLE` subviews.
- `src/ui_prompt.py` — `/dev/tty` lifecycle, `SIGWINCH` resize redraw watcher,
  `$VISUAL`/`$EDITOR` launches with `.orig` backups, `p(rompt)` note appending,
  system clipboard read/write helpers, and interactive confirmation prompts.
- `src/bundle_parse.py`, `src/bundle_plan.py`, `src/bundle_view.py` — Bundle
  Input Protocol parsing, rule/prompt injection, fragment dedup/overlap and
  size/secret diagnostics (`bundle_parse.py`); `bundle_plan` model, 1-based
  `<session>/0` line ranges, `--part N` slicing, and `meta.json` persistence
  (`bundle_plan.py`); hierarchical `Parts` tree and `--bundle-plan` rendering
  (`bundle_view.py`).
- `src/runner.py`, `src/reply.py`, `src/fix.py`, `src/inspect_cmd.py` — step
  execution (`<session>/<step>`, `--retry`, `-y`/`--yes`, `--headless`) sharing
  one PTY/pipe descriptor for interleaved child `stdout`/`stderr` in `<step>/out`
  (`runner.py`); `-r`/`--run [-c]` pre-allocation reply validation, fence/heredoc
  recovery, protocol reminders, and output prompt-injection warnings
  (`reply.py`); `--fix` Python AST anchor diagnosis and fuzzy-anchor repair
  (`fix.py`); and `--list`, `--show`, `--clean`, `--sandbox`, and `--done`
  (`inspect_cmd.py`).
- `src/agent.py` — Bundle-Protocol v1 cache-prefix splitter, single `run` tool
  schema and multi-call guard, stdlib `urllib.request` streaming SSE clients for
  Anthropic Messages and OpenAI-compatible Chat Completions, and
  `<session>/chat.json` transcript, compaction, and usage persistence.
- `src/bundle.py` & `src/cli.py` — TTY rule-only and piped bundle session
  initialization (`bundle.py`); CLI routing, `--config`, `-P`/`--profile`,
  `--update [--check | --force]`, and `--uninstall [--purge]` (`cli.py`).
- `agents/run.md` & `agents/run-api.md` — embedded execution rules injected into
  `src/header.py` by `build.py` (`<= 80` cols); strictly scoped to the
  in-session `{cmd:run}` block/tool protocol (`<session>/<step>`, `--fix` /
  `fix_target`, `--done`, and sandbox execution boundaries) without host
  operator flags (`-r`, `-c`, `--bundle-plan`, `--config`, `| run`) or general
  cognitive/workflow rules from `agents-rules`. Update both files in the same
  commit whenever step numbering, `--fix` constraints, or session rules change.
- `tests/helpers.py` & `tests/test_*.py` — shared `RunBlockTestCase` and
  modular offline unit test suites (`test_cli`, `test_config`, `test_safety`,
  `test_ui`, `test_bundle`, `test_runner`, `test_reply`, `test_fix`,
  `test_inspect_cmd`, `test_agent`).

## Cross-File Invariants

- Config & secret isolation: register every setting in `_SETTING_SPECS`; filter
  repository `.run-block.json` through `PROJECT_CONFIG_ALLOWLIST` (never
  allowing hooks, commands, safety switches, sandbox, paths, `update_url`, or
  `profiles`); load `profiles` only from user `config.json`; persist the
  resolved profile name as `"profile"` in `<session>/meta.json`; and strip all
  `provider_secret_env_names()` in `scrub_child_env()` across every sandbox
  mode.
- Nested `IN_RUN_BLOCK=1` guard: inside a running step, nested step execution
  (`<session>/<step>`, `--fix`, `--retry`), session initialization (`--start` or
  piped bundle), `--config` mutations, and `--sandbox` mutations exit `2`.
  `--done` marks `<session>/meta.json` completed (`completed`, `completed_at`,
  `completed_note`) and queues a deferred `end_session` card in
  `<parent_sdir>/<parent_step>/deferred.json` so `END STEP` renders before
  `END SESSION`. Running a block on a completed session prompts for confirmation
  (`SESSION COMPLETED`, default `No`, or `-y`/`--yes`) before clearing
  completion.
- Step outcomes & artifacts: persist structured `"outcome"` (`"ok"`, `"failed"`,
  `"syntax-error"`, `"not-run"`, `"aborted"`, `"saved"`), `"exit_code"`,
  `"duration_ms"`, optional `"reason"`, `"fix_target"`, and `"reasoning"` (also
  saved to `<step>/plan.md`) in `<session>/<step>/meta.json`. Keep
  `[<session>/<step>] END (...)` exclusively as the stream marker inside
  `<step>/out`, while human/CLI status labels render `ok (<duration>)`,
  `exit <rc> (<duration>)`, `syntax-error (exit <rc>)`, `not-run`, `aborted`, or
  `saved`.
- Bundle Input Protocol: keep `Bundle-*` headers (`Bundle-Name`,
  `Bundle-Command`, `Bundle-Protocol`, `Bundle-Boundary`) in
  `<session>/meta.json` only, forwarding non-transport preamble headers into
  `<session>/0` without overriding `Session`, `Next-Block`, `Workdir`,
  `Sandbox`, or `Date`. When `Bundle-Boundary: <nonce>` is present, deduplicate
  identical/contained non-root fragments (`_dedupe_fragments()`), strip markers
  from `<session>/0` (keeping raw markers in `0.raw`), and store 1-based
  `line_start`/`line_end` offsets (never fragment text) in `bundle_plan`. Merge
  `-p`/`--prompt` and interactive `p(rompt)` notes only into a trailing root
  user `prompt` fragment (`chain: []`, `name: "Prompt"`), otherwise appending a
  new root `Prompt` part.
