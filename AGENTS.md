# `run-block` (`run`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Product & Architectural Philosophy

- Human-in-the-loop execution: `run` is the execution stage of the
  `todo | context | run` pipeline. Every step is parsed and risk-classified
  before running, shown in a preview card, and confirmed explicitly when
  safety warnings or conflicts exist.
- Scope boundary (`docs/adr/0005-json-runner-contract-and-api-client-extraction.md`):
  `run` is a session ledger, static risk scanner, OS sandbox executor,
  clipboard handler, and artifact inspector
  (`docs/adr/0004-two-card-tui-layout.md`). Do not add LLM transport, model
  routing, or autopilot loops; external frontends integrate through the
  `--json` CLI and filesystem contract.
- Embedded execution rules (`agents/run.md` and `agents/run-api.md`): keep both
  strictly scoped to the in-session block/tool execution protocol (step
  numbering, `--fix` / `fix_target`, the completion marker, sandbox
  boundaries, the untrusted output boundary), without host operator flags or
  general workflow rules. Keep the step-numbering scheme, `--fix`
  constraints, and the `[<session>] DONE` marker aligned in both; only
  transport mechanics may differ: the invocation syntax, how the model learns
  the step ref, the `--done` wording, and the declined-step item of the tool
  rule.
- Version line: the project stays on `0.x` during active development.
  Breaking changes ship as `MINOR` releases; never plan or cut a `MAJOR`
  release unless the owner explicitly requests it.

## Cross-File Invariants

- Single-header stdlib imports: declare all standard library imports,
  version/repository markers, `--help` tables, and embedded rule placeholders
  in the header module so the build can verify module order.
- Config precedence and secret isolation: `env > project .run-block.json >
  user config.json > default`. The project file is filtered through an
  allowlist and never sets hooks, commands, safety switches, sandbox, paths,
  or the update URL. Provider and cloud credentials are scrubbed from every
  child environment in every sandbox mode. Never reintroduce model profiles.
- Nested-run guard: inside a running step, nested step execution, session
  initialization, `--clean`, and config or sandbox mutations exit `2`. Models
  never call `--done`; a session completes through the standalone
  `[<session>] DONE` marker in a reply with no runnable block
  (`docs/adr/0006-risk-triage-session-lifecycle-and-bundle-transport.md`).
- Cancelled session start: `--start --confirm` abandoned by the operator keeps
  the session, exits `130`, and never reports success; steps on a cancelled
  session exit `2`. Without `--confirm` behavior is unchanged, and the
  embedded rules do not mention it (same ADR).
- Step artifacts: every step persists a structured outcome in its
  `meta.json`. `[<session>/<step>] END (...)` is only the stream marker inside
  `<step>/out`; human and CLI status labels are rendered separately.
- Step interruption: interrupting a running step never loses the output
  captured so far, `interrupted` stays an outcome distinct from `failed` and
  `aborted`, and the result of such a step still reaches the handoff
  (`END STEP` interactively, the result document with `--json` or
  `--json-out`). Cancellation before the step starts is not covered.
- Verbatim replies: a model reply passed through `run -r` is persisted
  untouched, and any view of the copied payload shows exactly the copied
  bytes.
- Bundle transport (same ADR): `Bundle-*` headers live only in
  `<session>/meta.json` and never override session headers in
  `<session>/0`. Parts are delivered `system` first, then `Session`, then
  `user`. Bundle plan stores offsets, never fragment text. Prompt notes merge
  only into a trailing root user `Prompt` part. `Bundle-Pre-Run` failures
  fail fast; `Bundle-Post-Run` failures fail closed with output suppressed.
- Risk triage versus sandbox (same ADR): static scanning is best-effort
  advisory triage; isolation is enforced by the OS sandbox and environment
  scrubbing. Keep shell analysis zero-dependency, share one shell lexer
  between modules, and prefer coarse fail-closed risk rules (accepting rare
  false positives) over growing heuristics or emulating full Bash grammar.
- Sandbox mounts: the working directory comes from `Bundle-Workdir` (falling
  back to `Workdir`). Writable mounts never include `/`, `$HOME`, their
  ancestors, the session base dir, secret paths, `.git`, `.context.bundle`,
  or `.run-block.json`; later masks always win over earlier mounts.
- Terminal colors: `<step>/out`, clipboard copies, and `tool_result` payloads
  stay free of ANSI escapes; colored output lives only in a separate artifact
  used by the TUI.
- Editor handoff
  (`docs/adr/0002-inline-editor-and-editor-handoff.md`): a single component
  owns terminal-mode switches around every external editor launch.
- Fullscreen TUI (`docs/adr/0004-two-card-tui-layout.md`): the alternate
  screen is entered and released in one place only; the view never spawns a
  step itself and never leaves the TUI on `i`.
- Confirmation rules: `START STEP` has no skip choice. Dangerous actions
  (execute with safety findings, quit, large copies, conflict overwrite or
  append) need an explicit modal confirmation; `i` and EOF never prompt. In
  the fullscreen view `Esc` first closes the innermost open layer and, only
  when nothing is left to close, asks the same leave confirmation as `q` /
  `Ctrl+C`; elsewhere `Esc` never prompts.
- Unified prompt line: every interactive card ends in
  `-> <Question>? [Y/n] · <action>/<action>:`. Only the yes/no decision sits
  in brackets: `[Y/n]` for safe actions, `[y/n]` with no default for
  dangerous ones; `[y/N]` is never used. Never spell keys out on the prompt
  line.
- Inline cards draw no right border in the default open mode; the opt-in
  full-frame mode draws one using the terminal width at render time.
  Inline cards never watch window resize; fullscreen views handle resize.

## Verification

- `python3 build.py && python3 build.py --check`
- `python3 -m unittest discover -s tests`
