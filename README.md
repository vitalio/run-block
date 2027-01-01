# run-block (`run`)

**Safe, sequential terminal block execution protocol for AI coding agents.**

`run` (`vitalio/run-block`) is a zero-dependency Python 3 CLI that connects any
chat LLM to your local terminal without API keys or background daemons. It
initializes a rule-only session on bare TTY invocation (`run`) or ingests a
context bundle on `stdin` (`<command> | run` ->
`~/.local/state/run-block/<session>/0`), then executes numbered Bash blocks
(`<session>/1`, `<session>/2`, ...) with syntax validation, an AST/regex safety
scanner, PTY streaming, interactive TUI cards with a fullscreen `i(nfo)`
inspector, targeted `--fix` patching, and one-keystroke clipboard handoff with
Claude/GPT/Gemini token counts.

## Quick Installation

Install on Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/vitalio/run-block/main/install.sh | sh
```

Check for updates, self-update in place, or uninstall:

```bash
run --update --check
run --update
run --uninstall
```

## Quick Start

Start a rule-only session on a TTY or pipe a context bundle into `<session>/0`:

```bash
run
run -p "Investigate failing test"
todo F1 -B | context | run
run --start --session s1 -p "Implement feature" < context.txt
```

Run a numbered block (`<session>/<step>`) or ingest a full model reply from the clipboard (`-rc`), `$EDITOR`, or `stdin`:

```bash
run s1/1 <<'RUN_BLOCK'
git status -sb
python3 -m unittest
RUN_BLOCK

run -rc
wl-paste | run -r s1
```

Apply small, targeted patches to a failed step (`--fix`) or re-run the latest block (`--retry`):

```bash
run --fix s1/1 <<'RUN_FIX'
old = 'wrong_arg'
new = 'right_arg'
assert text.count(old) == 1
text = text.replace(old, new, 1)
RUN_FIX

run --retry s1
```

Inspect sessions, bundle parts, or pre-execution safety plans, and close a completed session:

```bash
run --list
run --bundle-plan s1
run --show s1 --part 1
run --done s1 -m "Completed feature and tests"
```

Configure persistent settings (`--config`):

```bash
run --config
run --config pager=less
run --config max_fix_attempts=3
```

## CLI Reference

### Commands

| Command | Description |
| :--- | :--- |
| `run [-p TEXT]` | Start a rule-only session on TTY `stdin` (or read context bundle from piped `stdin`), embedding optional repeatable `-p`/`--prompt` text |
| `<command> \| run [-p TEXT]` | Start a new session from `stdin` context bundle into `<session>/0`, appending optional `-p`/`--prompt` text |
| `run [-y] [--headless] <session>/<step>` | Run a block from `stdin` (`-y`/`--yes` auto-confirms `START STEP` and reopens a completed session while keeping TUI cards; `--headless` disables TUI boxes and prompts) |
| `run -r`, `--run [-c] [-y] [session]` | Ingest a full model reply from the system clipboard (`-c`/`--clipboard`, e.g. `run -rc`), `$VISUAL`/`$EDITOR` (on TTY `stdin`), or piped `stdin`, validate and repair the `RUN_BLOCK` / `RUN_FIX` block (or fenced code block when `[session]` is given) before allocating `<session>/<next_step>`, and display model reasoning (rendered as terminal Markdown) in `START STEP` |
| `run --plan` | Analyze script from `stdin` and print JSON execution and safety plan |
| `run --bundle-plan [<session>] [--order \| --tree] [--json]` | Print the `Parts (<N>):` table (source-chain `--tree` by default, or `[system]`/`[user]` model-delivery `--order`) and diagnostics from `stdin` or an existing session |
| `run --fix [-y] <session>/<target>` | Patch `<target>` script via Python on `stdin` and run as `<target>_N` |
| `run --retry [-y] [session[/step]]` | Re-run a block, or the latest block of a session when only `<session>` is given (default: latest block overall; transparently restores archived sessions) |
| `run --list`, `-l [--archive] [session \| --filter TEXT]` | List active and archived (`[ARCHIVED]`) sessions with block count, size, UTC timestamp, `Workdir`/`Role`/`Task` headers, the last step outcome (`ok (<duration>)`, `exit <rc> (<duration>)`, `interrupted (<duration>)`, `syntax-error (exit <rc>)`, `not-run`, `aborted`, `saved`) and `next: <session>/<step>` for open sessions (`[DONE]` marks completed and `[CANCELLED]` marks cancelled sessions, both without `next:`; step execution on a cancelled session exits `2`); `--archive` lists only archived sessions in `<base_dir>/archive/`, and `--filter TEXT` keeps only sessions whose name or any header value contains `TEXT` (case-insensitive) |
| `run --done [-y] [session] [-m NOTE] [--report-file PATH] [--no-archive]` | Mark a session (default: latest) as completed, print the `END SESSION` summary with accumulated statistics, and archive the session into `<base_dir>/archive/<session>.tar.gz` when `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE` is enabled; models do not call it and instead end their final reply with `[<session>] DONE` (or `[<session>] DONE: <note>`), which `run -r` turns into the same completion with the reply prose shown as `Report:`; `--report-file PATH` stores the file text as the full `completed_report`, and `--no-archive` skips auto-archiving so `run --clean <session>` can pack the session later |
| `run --start\|--list\|--show\|--done ... --json` | Machine-readable mode for external brokers: print exactly one JSON document on `stdout` (`{"schema": 1, "ok": true, ...}` or `{"schema": 1, "ok": false, "error": {"code", "message"}}`) with diagnostics on `stderr` and exit `0` (ok), `1` (failed analysis), or `2` (contract error, nothing mutated); `--start` returns `session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`; `--list` returns `sessions` records (active or archived, read in memory); `--show` returns the session record, a block with `script`/`out`/`error`, or `text` for `--script`/`--out`/`--part N`/`--system`/`--user`; `--done` returns the session record including the full `completed_report`. Files written by external tools belong under `<session>/ext/<tool>/` and survive archiving and restoration |
| `run -i \| --info [session[/step]]` | Open the read-only fullscreen card view (`i(nfo)`) focused on `<session>/<step>`, the `<session>/0` bundle, or the latest step of `<session>` (latest step of the latest session when omitted; transparently unpacks archived sessions); the view has no choices (it never executes, pastes, or resolves conflicts), requires a TTY, and leaving with `q` → `y` restores the main buffer and continues in the live inline card of the session head |
| `run --show [session[/step]] [--script \| --out]` | Show session path, state, size, update time, statistics, headers (including `Bundle-*` transport headers), and all blocks for a bare `<session>`, the `<session>/0` bundle, or saved script and output of `<session>/<step>` (transparently unpacking archived sessions); `--script` / `--out` print only the script or only the captured output (a bare `<session>` selects its latest block) |
| `run --propose --json [--session S] [--fix-target REF] [--reasoning TEXT \| --reasoning-file PATH] [--transport api_tool] < script` | Materialize the next step (`block.sh` or, with `--fix-target`, `fix.py`) without running it: validates syntax (or `validate_fix_ast()`), writes `plan.md` and `meta.json` with `"outcome": "proposed"` and `proposed_sha256`, and returns `step`, `proposed_sha256`, `plan`, `findings` (syntax and AST failures exit `1` and materialize nothing; `--plan` stays stateless) |
| `run --reopen SESSION [-y] [--headless] [--json \| --json-out PATH]` | Unpack an archived session and clear its completed mark so `--propose` can continue it: asks `Reopen session?` (default No, same `SESSION COMPLETED` card as step runs) unless `-y`, `--headless`, or `RUN_BLOCK_AUTO_CONFIRM_REOPEN=on` (ignored while the hold file exists). Returns `session` and `reopened` (`false` when the session was not completed); `declined` (exit `1`, the session stays completed and an archive stays packed), `not_found`, `usage`, and `session_cancelled` are errors. Run it on the TTY with `--json-out`; `--json` on stdout never prompts. A `--propose` refused with `session_completed` also leaves an archive packed |
| `run --reject <session>/<step> [-m REASON] --json` | Move only a `proposed` step to `not-run` and return `tool_result` `[<session>/<step>] NOT RUN: rejected` (`NOT RUN: rejected: <REASON>` with `-m`); any other state returns `step_not_proposed` with the current `outcome` and changes nothing |
| `run [-y] <session>/<step> --reasoning TEXT \| --reasoning-file PATH` | Attach reasoning to a normal or `--fix` step (saved to `plan.md`, shown in `START STEP`) |
| `run [--headless -y] --json[=stream] <session>/<step> [--expect-sha256 H]` | Execute a step and print one JSON result on `stdout` (`step`, `outcome`, `exit_code`, `duration_ms`, `proposed_sha256`, `script_sha256`, `edited`, `syntax_ok`, `findings`, `output` (step output without `prompt.md`), `prompt` (`prompt.md` text or `null`), `tool_result` equal to the clipboard payload, i.e. `output` plus the prompt, `truncated` (`true` when the operator shortened the output with `t(runcate)`, which then also adds `truncation` with `original_bytes`, `kept_bytes`, `omitted_bytes`, `budget_bytes`, and `source_sha256`, and `output` / `tool_result` carry the shortened text); output and cards go to `stderr`). A `proposed` step runs its `block.sh` (non-empty `stdin` must equal it, else `script_conflict`); a missing step runs `stdin` (`empty_script` when empty); any other step returns `step_not_proposed`. Exit `0` ok, `1` failed step (`ok: false`, `error.code` is the outcome), `2` contract error (`sha256_mismatch` with `expected`/`actual` leaves `meta.json` unchanged); `RUN_BLOCK_APPROVE_CMD` still gates the run; `=stream` prints a `step_start` line before the final `step_end` document |
| `run [--headless -y] [--json \| --json-out PATH] [--expect-sha256 H] --fix <session>/<fix_step>` | Execute a `proposed` fix step (from `--propose --fix-target`) instead of reading the patch from `stdin`: `stdin` must be empty or equal `fix.py` (`script_conflict`), non-proposed steps return `step_not_proposed`, and the result document matches step runs (`proposed_sha256` then covers the patched script, `--expect-sha256` the `fix.py` text) |
| `run [-y] --json-out PATH [--expect-sha256 H] <session>/<step>` | Interactive run with the usual cards that atomically writes the same result document to `PATH` on exit, including `not-run` / `aborted` with a `NOT RUN` `tool_result` on reject, abort, and `Ctrl+C`, and `interrupted` with the output captured so far when the running step is stopped by `SIGINT` (see `RUN_BLOCK_INTERRUPT_GRACE_MS`; `--expect-sha256` checks the script loaded into `START STEP`; a later `e(dit)` is reported via `edited`; `RUN_BLOCK_PHASE_FD` tells the caller whether a card waits or the step runs) |
| `run --show [<session>[/0]] --part N` | Print only part `N` (1-based part `index` from `--bundle-plan --json`) of `<session>/0` (latest session when omitted); exits non-zero for non-zero steps or out-of-range parts |
| `run --show [<session>[/0]] --system [--transport api_tool]\|--user` | Print only the raw `[system]` or `[user]` scope text of `<session>/0` with no banner header; `--transport api_tool` (with `--system` only) swaps the `vitalio/run-block:run` Bash rule for the API tool-protocol rule (latest session when omitted; transparently unpacks archived sessions; exits non-zero for non-zero steps, missing bundles, or conflicting flags) |
| `run --sandbox [MODE] [session]` | Show or update session sandbox mode (`off`, `strict`, `nonet`) in `<session>/0` (inspecting archived sessions in memory and unpacking on update) |
| `run --clean [opts] [session...]` | Pack sessions (including `<step>/reply.raw`) into `<base_dir>/archive/<session>.tar.gz` and remove unpacked directories (`--keep N`, `--older-than DAYS`, `--max-size MB`, `--all`, `--yes`, or named sessions), or permanently delete sessions and/or matching archives with `--purge` |
| `run --start [-p TEXT] [--session NAME]` | Start session from `stdin` context bundle or rule-only on TTY into `<session>/0` |
| `run --config [KEY[=VALUE] \| --edit \| --path]` | Show effective settings with their sources (secrets redacted); print one key, set it in `config.json` (`0600`; `KEY=` unsets; rejected inside a running block), open `config.json` in the configured editor (`--edit`), or print its path (`--path`) |
| `run --update [--check \| --force]` | Self-update `run` from GitHub (`vitalio/run-block`) or check for a newer version (`--check`) |
| `run --uninstall [--purge]` | Remove installed `run` binary (`--purge` also removes the state directory) |
| `run -V`, `--version` | Print version and exit `0` |
| `run -h`, `--help` | Print usage help and exit `0` |

### Options

| Option | Description |
| :--- | :--- |
| `-r`, `--run [session]` | Full-reply mode: extract block and reasoning from clipboard (`-c`), `$VISUAL`/`$EDITOR` (on TTY `stdin`), or piped `stdin` and infer `<session>/<next_step>` |
| `-c`, `--clipboard` | Read full model reply directly from the system clipboard (combine with `-r`/`--run`, e.g. `run -rc [session]`) |
| `-y`, `--yes` | Auto-confirm `START STEP` and reopen a completed session (keeps TUI cards and clipboard prompts) |
| `--headless` | Non-interactive headless mode without TUI boxes or prompts (same as `RUN_BLOCK_HEADLESS=1`) |
| `-p`, `--prompt TEXT` | Embed repeatable prompt text into the started session bundle (`===== Prompt =====`) |
| `--sandbox [MODE]` | Set the sandbox mode for the run or started session (`off`, `strict`, `nonet`); bare flag means `strict` |
| `--confirm` | With `--start`, ask for confirmation at the `START SESSION` card (`Enter` or `y` continues; `n`, `q`, `Ctrl+C`, EOF cancel: the session directory is kept with a `cancelled` marker, exit `130`; with `--json-out` the document is `ok: false`, error code `cancelled`). With clipboard mode `prompt` the question is the offer menu, otherwise it follows the card; without a terminal nothing is asked |
| `--json-out PATH` | Write the `--json` result document of an interactive `<session>/<step>` run to `PATH` atomically on exit (a step stopped by `SIGINT` yields `outcome: "interrupted"` with the captured `output`); with `--start`, render the `START SESSION` card as usual, then write the `--start --json` document (or the error envelope, exit `1`/`2` as for `--json`) to `PATH`, also when the card handoff is declined |
| `--expect-sha256 H` | Abort with `sha256_mismatch` (exit `2`) unless the script about to run has SHA-256 `H` |
| `-V`, `--version` | Print version and exit `0` |
| `-h`, `--help` | Print usage help and exit `0` |

### Environment

`run` works out of the box without configuration files. Environment
variables override `.run-block.json` and `config.json` values:

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `RUN_BLOCK_DIR` | `~/.local/state/run-block` | Session storage directory (`$XDG_STATE_HOME/run-block` on POSIX) |
| `RUN_BLOCK_CWD` | `auto` | `auto` (existing `Bundle-Workdir` or `Workdir` preamble header or session `Workdir` from `<session>/0`, nearest `.context.bundle`/`AGENTS.md` dir up to Git root, Git root, or `$PWD`), `cwd` (always `$PWD`), or explicit path |
| `RUN_BLOCK_CLIPBOARD` | `prompt` | `prompt` (interactive `[Y/n]` prompt), `auto` (copy automatically), `never` |
| `RUN_BLOCK_NO_CLIPBOARD` | `0` | Set to `1` to disable clipboard prompts and automatic copying (same as `RUN_BLOCK_CLIPBOARD=never`) |
| `RUN_BLOCK_HEADLESS` | `0` | Set to `1` (or pass `--headless`) for raw stdout protocol without TUI boxes or prompts |
| `RUN_BLOCK_SANDBOX` | `off` | Execution sandbox mode (`off`, `strict`, `nonet`, or custom wrapper prefix; active non-`off` modes are persisted in `<session>/0` `Sandbox:` header) |
| `RUN_BLOCK_APPROVE_CMD` | *(none)* | External/LLM validator command receiving `--plan` JSON on `stdin` (`0`=approve, `2`=prompt user with stdout note, other=reject) |
| `RUN_BLOCK_TOKEN_STATS` | `true` | Show char size and Claude/GPT/Gemini token counts (`true` / `false`) |
| `RUN_BLOCK_BUNDLE_MAX_TOKENS` | `100000` | Warn in `START SESSION` / `--bundle-plan` when total tokens exceed budget (`0` disables) |
| `RUN_BLOCK_FRAGMENT_MAX_TOKENS` | `20000` | Warn in `START SESSION` / `--bundle-plan` when a single fragment exceeds limit (`0` disables) |
| `RUN_BLOCK_MOUSE` | `on` | `on` makes fullscreen views track clicks and the wheel (SGR mode `?1000h` + `?1006h`, no drag reports; `Shift`+drag still selects text); `off` keeps Alternate Scroll Mode (`?1007h`). Other values fall back to `on`, and `run --config mouse=VALUE` rejects them (also `mouse` in `config.json`) |
| `RUN_BLOCK_CARD_FRAME` | `open` | Inline card frame: `open` draws only the top and bottom rules (at most 48 columns) and the left bar; `full` encloses every card on all four sides, with the right border placed at the terminal width measured once at render time (no redraw on resize; `<step>/out`, clipboard copies, and `tool_result` payloads are unchanged). Other values fall back to `open`, and `run --config card_frame=VALUE` rejects them; not read from `.run-block.json` (also `card_frame` in `config.json`) |
| `RUN_BLOCK_PAGER` | `cat` | Non-interactive pager command exported to child steps across `PAGER`, `GIT_PAGER`, `GH_PAGER`, `MANPAGER`, `SYSTEMD_PAGER`, `BAT_PAGER`, `AWS_PAGER`, `PSQL_PAGER`, and `DELTA_PAGER` (`inherit`/`off`/`0`/`false` preserves parent pager variables) |
| `RUN_BLOCK_PROGRESS` | `1` | Show live `[N/M]` step progress markers and elapsed timings during interactive execution (`0`/`false` to disable) |
| `RUN_BLOCK_MAX_FIX_ATTEMPTS` | `2` | Max consecutive failed `--fix` attempts per base step before requiring `<session>/<step+1>` |
| `RUN_BLOCK_MAX_STATE_MB` | `100` | Warn on `stderr` when total session state size exceeds this threshold in MB (`0` disables) |
| `RUN_BLOCK_AUTO_ARCHIVE` | `true` | Automatically pack completed sessions into `<base_dir>/archive/<session>.tar.gz` upon `run --done`, `[<session>] DONE` replies, or exiting the fullscreen TUI after completion (`0`/`false` disables; also `auto_archive` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_AUTO_APPEND` | `false` | By default, when a block targets a step label that already exists, open the interactive conflict card (copy existing output, append, overwrite, or cancel) and return `NOT RUN` without a TTY; set to `1`/`true` to append as the next free step without asking (also `auto_append` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_SHELL` | `bash` | Shell binary (`bash` or POSIX `sh`) |
| `RUN_BLOCK_EDITOR` | `auto` | Override the external editor command for `e(dit)`, `p(rompt)`, and `m(eta)` inside `i(nfo)` (`auto` uses `VISUAL` / `EDITOR`); `+<line>` is passed to `vi`, `vim`, `nvim`, `view`, `nano`, and `emacs` |
| `VISUAL` / `EDITOR` | `vim`/`less`/`nano` | Terminal editor/viewer for `e(dit)`, `p(rompt)`, and `m(eta)` inside `i(nfo)` |
| `RUN_BLOCK_SAFETY_DISABLE` | *(none)* | Comma-separated built-in risk categories to disable |
| `RUN_BLOCK_SAFETY_RULES` | *(none)* | Semicolon-separated `<cat>=<regex>` rules |
| `RUN_BLOCK_UPDATE_URL` | GitHub `main/run` | Override remote script URL used by `--update [--check]` |
| `RUN_BLOCK_CONFIG` | `XDG_CONFIG_HOME/run-block/config.json` | User config file path |
| `RUN_BLOCK_HANDOFF` | `clipboard` | `tool` replaces the clipboard handoff with a model-oriented one: `END STEP` and `START SESSION` ask `Send output to model?`, TUI buttons read `Send to model` / `Send prompt only` / `Send existing`, and no clipboard command is looked up or run (no `xclip` needed); the payload is taken from the step files by the tool bridge. `clipboard=never` still disables the prompt; not read from `.run-block.json` (also `handoff` in `config.json`) |
| `RUN_BLOCK_LARGE_OUTPUT_BYTES` | `100000` | Outbound payload size in bytes above which copying asks for an explicit `y` (positive integer; invalid values use the default; also `large_output_bytes` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_START` | `off` | `clean` starts `START STEP` without the Enter press when it has no blocking safety findings (the card is still rendered); never for step conflicts or syntax errors (also `auto_confirm_start` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_REOPEN` | `off` | `on` reopens a completed session without the `Reopen session?` question when a step is run on it or `--reopen` is used (unlike `-y`, `START STEP` still asks; also `auto_confirm_reopen` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_ALLOW` | *(none)* | Comma-separated risk categories (for example `git-history,git-push`) whose findings stay visible on the card but no longer need an explicit `y`; with `auto_confirm_start=clean` such a step also starts without Enter. `unicode-spoof` is never allowed and unknown names fail in `--config`. Unlike `RUN_BLOCK_SAFETY_DISABLE`, findings are not hidden (also `auto_confirm_allow` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_END_BYTES` | `0` | Confirm the `END STEP` output handoff automatically when the payload (output plus `prompt.md`) is at most this many bytes (`0` = off). The effective limit is `min(this, RUN_BLOCK_LARGE_OUTPUT_BYTES)`, so the explicit `y` for large output stays. Also applies with `--json-out`, which shows the same `END STEP` prompt (also `auto_confirm_end_bytes` in `config.json`) |
| `RUN_BLOCK_INTERRUPT_GRACE_MS` | `3000` | Grace period for stopping a running step on `SIGINT`. Each step runs in its own process group, which is the terminal foreground group while the step runs when `run` owns the terminal foreground (handed back afterwards), so terminal `Ctrl+C` reaches only the step and steps reading the terminal keep working. When `run` itself receives `SIGINT` (for example `kill -INT <pid>` from a tool bridge), it sends `SIGINT` to the step group, then `SIGTERM` after the grace period and `SIGKILL` after the same period again; a second `SIGINT` sends `SIGKILL` at once, without `SIGTERM` and without waiting for the rest of the grace period, and `0` sends `SIGKILL` immediately (non-negative integer in ms; invalid values use the default). `SIGCONT` follows `SIGINT` and `SIGTERM`, so a step stopped with `Ctrl+Z` handles them within the grace period. The step is recorded as `interrupted` (exit `130`, also when it ended by `SIGINT` itself), `END STEP` shows the output captured so far and is never auto-confirmed by `auto_confirm_end_bytes`, and `--json` / `--json-out` carry `outcome: "interrupted"` and the output. `SIGINT` at `START STEP` or the reopen card cancels like `Ctrl+C` (outcome `aborted`, also in the `--json-out` document); at `END STEP` it confirms the handoff like `Enter`. Processes that call `setsid` leave the group and are not signalled. Not read from `.run-block.json` (also `interrupt_grace_ms` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE` | *(none)* | Path of a hold file: while it exists at the moment of a decision, all `auto_confirm_*` decisions (`start`, `allow`, `end_bytes`, `reopen`) are ignored and the normal prompts are shown. Checked at every decision; `run` never creates or deletes it. `-y` and `RUN_BLOCK_APPROVE_CMD` are unchanged. Environment and user `config.json` only (also `auto_confirm_hold_file` in `config.json`) |
| `RUN_BLOCK_STEP_EDITOR` | `on` | `on` gives child steps non-interactive editors (`GIT_EDITOR=true`, `GIT_SEQUENCE_EDITOR=true`, `EDITOR=false`, `VISUAL=false`); `off` or `inherit` keeps the parent environment. Other values are ignored, and `run --config step_editor=VALUE` rejects them. Unrelated to `RUN_BLOCK_EDITOR`; not read from `.run-block.json` (also `step_editor` in `config.json`) |
| `RUN_BLOCK_STEP_PROMPTS` | `on` | `on` gives child steps prompt-suppressing defaults (`GIT_TERMINAL_PROMPT=0`, `DEBIAN_FRONTEND=noninteractive`, `PIP_NO_INPUT=1`, and `GIT_SSH_COMMAND="ssh -o BatchMode=yes"`), keeping values the operator already exported; `off` or `inherit` disables them. Other values are ignored, and `run --config step_prompts=VALUE` rejects them; not read from `.run-block.json` (also `step_prompts` in `config.json`) |
| `RUN_BLOCK_PHASE_FD` | *(none)* | Number of an inherited descriptor (`>= 3`) that receives one JSON line per phase transition of `run <session>/<step>` (also `--fix` and `--json-out`), `run --reopen`, and `run --start --confirm`: `{"schema": 1, "event": "phase", "phase": "waiting", "card": "start", "ref": "s1/2"}`. `phase` is `waiting` (with `card` `start`, `end`, `reopen`, or `session`), `running`, or the final `done`; a reader treats EOF without `done` as completion. `ref` is the step ref for step runs (also at their reopen card) and the session name for `--reopen` and `--start --confirm`. Modal confirmations, the prompt editor, and `i(nfo)` stay inside the current `waiting`; auto-confirmed cards (`auto_confirm_*`, `-y`, `--headless`) emit no `waiting`. `SIGINT` while the step runs leads to `waiting` `end`; cancelling a card leads to `done`. An invalid, closed, or broken descriptor never changes the step, its output, or the exit code (the first write error turns the channel off). The variable is removed before any child starts and the descriptor is not inherited. Environment only (not `.run-block.json` or `config.json`) |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY` | *(none)* | Provider API keys, never exported to steps |

### Variables Exported to Step Processes

Every block runs with these variables in its environment:

| Environment Variable | Description |
| :--- | :--- |
| `IN_RUN_BLOCK` | Always `1` inside a running step |
| `RUN_BLOCK_PARENT_SESSION` / `RUN_BLOCK_PARENT_STEP` | Session name and step directory of the running block |
| `PAGER`, `GIT_PAGER`, `GH_PAGER`, `MANPAGER`, `SYSTEMD_PAGER`, `BAT_PAGER`, `AWS_PAGER`, `PSQL_PAGER`, `DELTA_PAGER` | Set to `RUN_BLOCK_PAGER` (default `cat`) unless disabled via `RUN_BLOCK_PAGER=inherit\|off\|0\|false` |

## Interactive TUI & Keyboard Shortcuts

All inline TUI cards clamp overflowing sections to the visible terminal height
(`... +N more`) and wrap long lines to the full terminal width by default
(with an optional in-code `MAX_CARD_COLS` cap in `src/ui.py`) behind an
open-right `│ ` left bar (top and bottom rules are at most 48 columns wide; no
right border is drawn unless `RUN_BLOCK_CARD_FRAME=full` encloses the card at
the terminal width). Inline cards do not redraw on terminal resize
(`SIGWINCH`); they redraw only after an in-place edit, while fullscreen views
keep reflowing.
Bracketed prompts highlight the `Enter`
default in uppercase (`[Y/n]`); dangerous confirmations (`START STEP` safety
warnings, `SESSION COMPLETED`, `CLEAN SESSIONS`, `Discard unsaved changes?`) use
lowercase `[y/n]`, ignore `Enter`, and require an explicit `y` or `n`. Extra
actions follow `·` (for example `[Y/n] · p(rompt)/i(nfo):`); EOF cancels.

### TUI Cards & Confirmation Prompts

| TUI Card / Prompt | Prompt Format | Behavior & Options |
| :--- | :--- | :--- |
| `START SESSION` | `[Y/n] · p(rompt)/e(dit)/i(nfo):` | Copy initialized `<session>/0` bundle to clipboard, append a `p(rompt)` note, edit the raw bundle (`0.raw`, with `0.orig` backup) in the external editor with `e(dit)` (bundle meta is refreshed and the card redrawn), or inspect bundle parts in `i(nfo)` |
| `END STEP`, `NOT RUN`, `SYNTAX ERROR` | `[Y/n] · p(rompt)/e(dit)/i(nfo):` | Copy the step output to the clipboard; `e(dit)` opens the backing artifact (`<step>/out`, with `out.orig` backup) in the external editor and redraws the card with stats and the copied payload updated; hidden when the artifact does not exist; `prompt.md` stays reachable only via `p(rompt)` |
| `START STEP` (clean) | `[Y/n] · e(dit)/i(nfo):` | `Enter`/`y` runs the block; `n`/`Esc` aborts (`NOT RUN`); `e` edits the script in the external editor (`block.orig.sh` backup) and redraws the card with syntax, safety findings, and summary recomputed; `i` opens the fullscreen view |
| `START STEP` (warning) | `[y/n] · e(dit)/i(nfo):` | `Enter` is ignored when safety warnings or approval prompts exist; requires explicit `y`, `n`/`Esc`, or `i` |
| `START STEP` (conflict) | `[Y/n] · a(ppend)/o(verwrite)/e(dit)/i(nfo):` | Shown when the step already exists (`Conflict: <step> already exists; a(ppend) -> <next>`) or the previous step has not run (asks `Append as <step>? [y/n]`, no `a(ppend)`/`Enter`); the default question is `Copy existing output?`: `Enter`/`y`/`c` copies the existing `<step>/out` (plus `<step>/prompt.md`) to the clipboard without running the block (offered only when `out` exists), `a` runs the block as the next free step at the session end, `o` replaces the existing step in place, `n`/`Esc` cancels (without a copy target `y` appends); `i(nfo)` shows the existing `Output` next to the candidate `Script`; without a TTY the block is `NOT RUN` |
| `END STEP` | `[Y/n] · p(rompt)/e(dit)/t(runcate)/i(nfo):` | Shows `Output` as a per-operation breakdown mirroring `START STEP` `Script` (`N. [<tag>] <stats> · <duration>`, `(failed)` on the failing operation) instead of the raw output tail; copy `<step>/out` (plus `<step>/prompt.md` when present) to the clipboard, create or re-edit the step prompt in `$EDITOR` with `p(rompt)` (shown as a `Prompt (<stats>):` section; per-section `(<stats>)` appear only when both sections are present), shorten the payload for the model with `t(runcate)`, or open `i(nfo)` |
| `SYNTAX ERROR` / `NOT RUN` | `[Y/n] · p(rompt)/i(nfo):` (or `[Y/n] · p(rompt)/r(epair)/i(nfo):`) | Copy formatted `[<session>/<step>]` result to clipboard, append a trailing `p(rompt)` note to `out`, replace an unambiguous non-backslash-collapsed `--fix` anchor with `r(epair)`, or open `i(nfo)` |
| `END SESSION` | *(summary card)* | Displays session completion note, step counts (ok/failed/`--fix`/renumbered), and total duration |
| `SESSION COMPLETED` | `[y/n] · i(nfo):` | Shown before running a block on a completed session (`Enter` is ignored); `y` (or `-y`/`--yes`) clears completion and reopens |
| `CLEAN SESSIONS` | `[y/n]:` | Confirm (`Enter` is ignored) archiving (or permanently deleting with `--purge`) target sessions during interactive `run --clean` |

### Prompt Action Keys

| Key | Action |
| :--- | :--- |
| `Enter` / `y` | Accept the uppercase default action (run clean step or copy output/bundle to clipboard) |
| `n` / `Esc` | Cancel or skip the current prompt without proceeding |
| `p` (`p(rompt)`) | `START SESSION`: open `$VISUAL`/`$EDITOR` prefilled with the trailing root user `Prompt` part of `<session>/0`; the saved text replaces that part in `<session>/0` and `0.raw` (preserving `0.orig`), an empty save removes the part, an unchanged save writes nothing, and upstream prompt parts are never shown or edited; `END STEP`, `NOT RUN`, `SYNTAX ERROR`: open `<step>/prompt.md` (created on first use, re-edited on later presses, removed when saved empty) without modifying `<step>/out`; a non-empty prompt is redrawn on the card as a `Prompt (<stats>):` preview section and counted in `Stats:`, and copies or model handoff send the output plus `prompt.md` |
| `c` (`C(opy)`) | `START STEP` conflict: copy the existing step `out` (plus `prompt.md`) to the clipboard without running the block (default on `Enter`) |
| `a` (`a(ppend)`) | `START STEP` conflict: run the block as the next free `<session>/<step>` at the session end and record a renumber notice in `out` |
| `o` (`o(verwrite)`) | `START STEP` conflict: clear the existing step artifacts and run the block in its place |
| `r` (`r(epair)`) | `--fix` `NOT RUN` (when an unambiguous non-backslash-collapsed match exists): replace the missing anchor with the closest match and re-run the patch |
| `t` (`t(runcate)`) | `END STEP` (when the step has `meta.json`): ask `-> Keep how many bytes of <size>?` below the card and keep the head and tail of the output (or its attachment) within that budget, half each, cut after newlines so no line or UTF-8 character is split, with a line between them stating that the operator truncated the output on purpose, the kept and omitted sizes, and that the gap is not a command failure, plus a closing line after the tail (after the step's `END` line) repeating that the output above was truncated and its kept size; the result goes to `<step>/out.sent` and `meta.json` records `truncated` and `truncation` sizes while `<step>/out` stays untouched; copies, model handoff, and the `--json` / `--json-out` document then send `out.sent`; it needs no confirmation, while `Esc`, `Ctrl+C`, EOF, or a non-positive entry cancels it; a size covering the output sends it whole without a marker, and a later edit or re-run of the output drops the stale truncation |
| `[` / `]`, `{` / `}`, `b` | `START STEP` / `END STEP`: open the previous, next, first, or latest step of the session, or the session bundle `<session>/0`, in `i(nfo)`; `q` → `y` returns to the card |
| `i` (`i(nfo)`) | Open the fullscreen card view (a 1-2 line Session Panel and a tab strip above one of the `Step 0`, `Step #: Input`, and `Step #: Output` cards); it enters the alternate screen and leaving with `q` → `y` restores the main buffer (nothing is held across turns, and inline card text is never swallowed) |

### Fullscreen `i(nfo)` Inspector Shortcuts

| Key | Context | Action |
| :--- | :--- | :--- |
| `Up`/`Down`, `j`/`k`, `PgUp`/`PgDn` | All `i(nfo)` views | Scroll the fullscreen report vertically (the footer shows `Lines a-b/N` and the scroll hint only when the body overflows) |
| `/`, `n` / `N` | All `i(nfo)` views | Search the current view (fullscreen panel, `PART`, or operation view; in the step overview `/` first opens the focused panel, or the active log, fullscreen): `/` opens a footer query (smart case: case-insensitive unless the query contains uppercase; `Enter` applies, an empty query repeats the last one, `Esc` cancels), matches are highlighted with the current one styled distinctly when color is enabled, and the footer shows `/<query> i/N`; while a query is active `n` / `N` jump to the next/previous match (wrapping) instead of the next/previous part or operation, and `Esc` clears the query |
| Mouse | All `i(nfo)` views | With `RUN_BLOCK_MOUSE=on` (default) fullscreen views enable SGR click and wheel tracking (`?1000h` + `?1006h`, no drag reports; disabled on exit, on job-control suspend, and around external editors, re-asserted after a resize). In the card chain the wheel scrolls the panel under the pointer (moving the cursor of a focused parts table), a click focuses a panel or selects a part row, a double click opens the part or expands the panel, and a click on the tab strip jumps to that card; other views scroll with the wheel. Hold `Shift` to drag-select text natively. Queued wheel notches and key repeats are applied before a single redraw. `RUN_BLOCK_MOUSE=off` keeps Alternate Scroll Mode (`?1007h`), so the wheel arrives as `Up`/`Down` |
| `[` / `]`, `{` / `}`, `Home` / `End`, `g` | Card chain | One card fills the view below a tab strip that lists the whole chain (`0:bundle \| 1:in 1:out \| 2:in 2:out \| 2_1:in ...`), highlights the active card, dims the rest, and collapses to a window around the active card with `<` / `>` markers on narrow terminals; `[` / `]` move to the neighbor card (nothing happens at an end), `{` / `Home` and `}` / `End` jump to the first or last card, and `g` opens a `Go to:` footer prompt accepting `0` (`Step 0`), `3` (Input of step 3), `3o` (its Output), and `2_1` (a fix step; the tab spellings `3:in` / `3:out` work too) where `Enter` jumps, `Esc` cancels, and an unknown target is reported in the footer; digits no longer select cards, and a resize keeps the active card |
| `b`, `o`, `Up`/`Down`, `Enter` | `Step 0` card | `b` focuses the bundle parts table and switches `l(og)` to its `Part` tab; `o` (`o(rder): model/tree`) toggles live between the source-chain hierarchy tree (`#1..#M`, `[bundle]` folders with a `<n> sys / <n> usr` scope summary and leaf parts with a `sys` / `usr` scope badge) and the model-delivery order table (`#1..#N`, canonical part indices) grouped `[system]` -> `[session]` -> `[user]` under `system \| <n> parts \| <size>` headers while keeping `Part` log and viewer selection synchronized (the `Part` log of a leaf part starts with `scope: <scope> · chain: <chain> · lines: <line_start>..<line_end>`; badges stay as text under `NO_COLOR`, and `--bundle-plan` output is unchanged); `Enter` opens `PART N/M` for a leaf part or `BUNDLE R/M` (with constituent part delimiters) for a folder row |
| `r` / `s` / `l` / `p`, `h`, `Tab` / `Shift-Tab`, `f` / `Enter`, `Esc` | Card chain | The Session Panel renders background-filled pills for the session, `Workdir`, and every other non-transport preamble header (`Role: <role>`, `Task: <task>`, `Title: <title>`, ...) on the left and `edited`, `sandbox:<mode>`, and `context: ~<used> / <limit> (<pct>%)` pills on the right (one row when it fits, two otherwise); the Bottom Bar right shows only transient toasts. Each card has a header row above its box (`[<slot>] Step <n>[: Input|Output] [LATEST|DONE] · <status> · <size> · ~<tokens>`) and its first panel title in the top border, and the active card's frame is accented. `Step 0`: `b(undle)`, `l(og)` (`Bundle` / `Part`), `p(rompt)` (the root user `Prompt` fragment); `Step #: Input`: `r(easoning)` (rendered Markdown), `s(cript)` (operations `#1..#N`), `l(og)` (`Script` / `Part` / `Raw`); `Step #: Output`: `r(esult)` (operation results with timings), `l(og)` (`Term` / `Part` / `Raw`), `p(rompt)`. Panel letters and `Tab` / `Shift-Tab` (cycling with wrap-around) focus panels of the card (entering with `i` focuses `b(undle)` on `Step 0`, `s(cript)` on Input, and `r(esult)` on Output, so there is no `Actions` panel; the focused panel's own letter does nothing), and `h` opens the `Session Headers │ Step Headers` table fullscreen. Panels size to their wrapped content, empty panels collapse to their divider (a prose-only reply gives `r(easoning)` the card, a card without results gives `p(rompt)` the card). `f` / `Enter` expand the focused panel to the whole screen (an expanded table keeps its `l(og)` below it, and `Enter` on a selected part opens that part instead), and `Esc` closes the expansion without changing focus. Log tabs: `Script` (`block.sh`, or `fix.py`), `Part` (the selected operation), and `Raw` (the verbatim `<step>/reply.raw` or API turn, else thinking or `plan.md`); `Term` (operation headers `▸ [k/N] [<tag>] <desc> · ✓ <time>` with the output in the child's colors from `<step>/out.ansi`), `Part`, and `Raw` (the exact payload copied for the model). `L` cycles the active card's log tabs and `Left`/`Right` the focused log's. Colors use a cool Nord-style palette on the terminal background (backgrounds only on pills, selected rows, and the footer) in TrueColor, 256, or 16 colors (16-color selection is inverse video; `NO_COLOR` renders plain), scripts (the `Script` and `Part` tabs, `PART k/N` slices, and bundle parts named `*.sh` or with a shell shebang) get per-token shell highlighting (comments, quoted strings, `$var` / `${var}` expansions, control keywords, operators and redirects) while replies and other bundle parts get line highlighting, and built panels are cached until their files, a log tab, or the width change |
| `Up`/`Down`, `j`/`k`, `Enter` (`Parts` cursor) | `s(cript)` / `r(esult)` tables | One `Parts` cursor (part 1 on entry) moves across the numbered operation rows `1..N` of the focused column, highlights the selected row there, dims the matching row in the other column, and scrolls both columns together; moving the cursor (or focusing the table again from another panel) switches that card's log to its `Part` tab (the exact `block.sh` slice followed by the part's `Operations:` and `Findings (<n>):` (or `Findings: none`) in `Input Log`, the operation's `Term` block in `Output Log`); `s(cript)` rows whose lines carry static risk findings get a margin marker, `!` when a finding still needs an explicit `y` (category outside `auto_confirm_allow`) and `*` when all are auto-confirm-allowed, theme-colored and plain text under `NO_COLOR`, and `Enter` opens `PART k/N` (`Command`, `Timing`, `Script-Range`) with the operation's `block.sh` slice from `Input`, or its captured output slice (`Range: lines a-b of <out>`) from `Output`; `n`/`N` step across operations, `e` opens the shown artifact in the external editor (`block.sh` from `Input`, `out` from `Output`), `o` edits `out` from `Output`, `s` edits the script, `m` opens `meta.json` |
| `Tab` (`Tab: full` / `Tab: parts`) | Fullscreen `Script` panel | Toggle both columns between the `Parts` breakdown tables and the full raw script and output text |
| `l`, `Esc` | Fullscreen `Script` panel | Keeps the focused column's log (`Input Log` for `Input`, `Output Log` for `Output`) visible below `Script` so selected parts read immediately while browsing; `l` switches to a log fullscreen and `Esc` there returns to fullscreen `Script` (from the overview, `Esc` returns to the overview) |
| `d` (`d(elete)`) | Focused `Prompt` panel | Delete `<step>/prompt.md` after the modal `Delete prompt?` confirmation, leaving the always-visible `Prompt` section empty |
| `n` / `N` | `PART` / `BUNDLE` viewer | Step forward or backward across sequential numbered rows `1..M` |
| `e` (`e(dit)`) | `START SESSION` / step `i(nfo)` | Open the focused artifact in the external editor (`RUN_BLOCK_EDITOR`, `VISUAL`, or `EDITOR`) without leaving the alternate screen and re-parse it in place: `<session>/0.raw` with boundary markup and `0.orig` (bundle parts and `PART` views), `block.sh` with `block.orig.sh` (`s(cript)` and operation views), `plan.md` with `plan.md.orig` (`r(easoning)`; the step `meta.json` reasoning follows the edit), `out` with `out.orig` (`r(esult)`), and `prompt.md` with `prompt.md.orig` (`p(rompt)`); the `*.orig` backup is written only when the artifact changed, an edit re-evaluates the safety findings and sets the `edited` mark, and an edited script is re-checked with `bash -n` before it runs; there is no editing inside panels |
| `s` (`s(cript)`) / `o` (`o(utput)`) | Non-step `i(nfo)` views (`SESSION COMPLETED`) | Edit the saved block script or captured step output in the external editor (preserving `*.orig` backups and updating stats) |
| `p` (`p(rompt)`), `e` | `Step 0` card | `p` focuses `p(rompt)` (the trailing root user `Prompt` fragment of `<session>/0`); `e` there edits that prompt in place via `$VISUAL`/`$EDITOR` (prefilled with its text; an empty save removes it) and recalculates token stats |
| `p` (`p(rompt)`), `e` | `Step #: Output` card | `p` focuses `p(rompt)`; `e` there creates or edits `<step>/prompt.md` in the external editor (a new prompt left empty is not saved) |
| `m` (`m(eta)`) | All `i(nfo)` views | Open `<session>/meta.json` (`START SESSION`) or `<session>/<step>/meta.json` (step cards) in `$VISUAL`/`$EDITOR` |
| `y` / `c` / `Enter` | `Step 0` and `Step #: Output` cards | Copy `<session>/0`, or `out` plus `prompt.md`, to the clipboard in place with a toast and keep the TUI open; above 100 KB the copy first asks `Large output (<size>). Copy full output anyway?`, and `y` / `Enter` confirm a modal Bottom Bar confirmation (`[ Yes (y/Enter) ] [ No (n/Esc) ]`) |
| `Esc`, `q` / `Ctrl+C`, `i` | All `i(nfo)` views | `Esc` closes one layer at a time (an expanded panel, a cursor or part subview, search, the `g` prompt, or a modal confirmation) and, at the top level with nothing left to close, asks `Leave fullscreen view?` like `q` / `Ctrl+C` (`y`/`Enter` leave, `Esc` or any other key stays, so a double `Esc` never exits); `i` is ignored inside it, and leaving continues in the live inline card of the session head (`START SESSION`, `START STEP` for an unexecuted step, or `END STEP` for an executed step), where `i` re-enters fullscreen; transient feedback (`✓ Copied ...`, `✗ ...`) is a toast on the right of the Bottom Bar that clears after about 3 seconds |

## Context Bundles & Part Inspection

- **Preamble headers & `Workdir` resolution**: Optional leading `Key: Value`
  lines on `stdin` (before the first blank line) are stored in
  `<session>/meta.json`. `<session>/0` is assembled in `[system] -> [user]` delivery order: all
  `scope == "system"` parts come first from token 0, followed by an explicit
  `===== Session =====` section holding `Session`, `Next-Block`, `Workdir`,
  optional `Sandbox`, `Date`, and non-transport preamble headers (such as
  `Role`, `Task`, `Title`), followed by remaining `scope == "user"` parts,
  while `Bundle-*` transport headers (`Bundle-Name`,
  `Bundle-Command`, `Bundle-Protocol`, `Bundle-Boundary`, `Bundle-Workdir`,
  `Bundle-Mount`, `Bundle-Pre-Run`, `Bundle-Post-Run`) remain in
  `<session>/meta.json` only. When
  `RUN_BLOCK_CWD=auto`, an existing `Bundle-Workdir` directory (falling back to
  a piped `Workdir` header) is preferred over the current directory or Git root
  and rendered as `Workdir:` in `<session>/0`.
- **Rule injection & deduplication**: `run` injects embedded `bash`
  execution rules into `===== Rules =====`, deduplicating against existing
  `vitalio/run-block:run` parts or `## Terminal blocks (` headings, and wraps
  unlabeled plain text under `===== Prompt =====`.
  `Sandbox: off` is omitted from `<session>/0` and clipboard output while
  remaining visible inside `i(nfo)`.
- **Boundary markers & hierarchical `Parts` table**: When
  `Bundle-Boundary: <nonce>` is present, `<!-- bundle:<nonce>:part {...} -->` /
  `<!-- bundle:<nonce>:end -->` markers are parsed into per-part metrics and
  stripped from `<session>/0` (keeping raw markers in `<session>/0.raw` for
  `e(dit)`, and falling back to `===== ... =====` sections when no boundary is
  set). The `Parts` table (`i(nfo)` and `--bundle-plan`) shows `%`, `CHARS`,
  `~TOKENS` (row values without `~`), `KIND`, and `SOURCE` columns (bracketed
  by top and bottom `100.0%` `[total]` rows in `--bundle-plan` and inline
  `START SESSION` tables; `totals=False` in fullscreen `Step 0`), with
  sequential dim row numbers `1..M`, `chain`-indented `[bundle]` / `[rule]`
  tree shares, and automatic highlights for large parts (>=10% or ~3k tokens
  accented; >=25% or ~10k tokens warning).
- **Bundle protocol version & fragment kinds**: `Bundle-Protocol: 1` declares
  `context-bundle-protocol` v1; an unsupported version prints a warning on
  `stderr` while the bundle is still ingested. Fragments use the 4 canonical
  kinds `rule`, `file`, `cmd`, and `prompt` and carry `"scope": "system" | "user"`
  (defaulting `rule` and legacy root `AGENTS.md` parts to `"system"`, and
  `===== Session =====` plus `cmd`, other `file`, and `prompt` parts to `"user"`). Repeatable
  `-p`/`--prompt` text merges only into a
  trailing root user `prompt` fragment (`chain: []`, `name: "Prompt"`), or
  appends a new trailing root `Prompt` part after upstream producer `prompt`
  fragments (such as `chain: ["vitalio/todo-md"]`); interactive `p(rompt)` edits
  replace or remove only that root fragment, and any empty `prompt` fragment
  raises a `fragment_empty` warning in `--bundle-plan` and `START SESSION`.
- **Fragment deduplication & overlap warnings**: With a declared boundary,
  a fragment whose text (ignoring a leading `===== ... =====` header line and
  surrounding blank lines) is identical to an earlier fragment, or is a
  contiguous block of at least 3 lines inside one, is dropped from
  `<session>/0` (`0.raw` keeps it) and reported as a `fragment_deduped`
  warning naming the kept part and the saved lines/tokens. Upstream `prompt`
  fragments (with a non-empty `chain`) participate in deduplication, while the
  user's root session `prompt` fragment (`chain: []`) is never dropped. When
  two remaining fragments share a contiguous block of at least 5 lines and 200
  characters without being duplicates, a `fragment_overlap` warning shows the
  earlier part, shared line count, and overlap percentage in `--bundle-plan`
  and `START SESSION`.
- **Inspecting individual parts (`--bundle-plan` & `--show --part N`)**: Each
  part in `bundle_plan` records 1-based `line_start` / `line_end` offsets into
  cleaned `<session>/0`. Inspect the full table with `--bundle-plan` or slice a
  single 1-based part index `N` with `--show --part N` (`stdout` receives the
  part text; `stderr` receives a one-line summary):

```bash
run --bundle-plan s1
run --bundle-plan s1 --order
run --bundle-plan s1 --json
run --show s1 --part 1
run --show s1/0 --part 2
run --show s1 --system
run --show s1 --system --transport api_tool
run --show s1 --user
```

## Safety Scanner, Sandboxing & Approval Hooks

- **Pre-execution analysis (`--plan`)**: `run` parses Bash and Python
  scripts via AST and regex rules before running, expanding multi-file or
  read+write Python operations into sub-items and flagging destructive commands,
  network calls, credential access, or history mutations. Pipe any script to
  `run --plan` to emit the structured JSON execution and risk plan without
  running it.
- **Session sandboxing (`--sandbox` & `RUN_BLOCK_SANDBOX`)**: Restrict block
  execution with `off` (default), `strict` (read-only filesystem outside working
  / temp directories and restricted network where supported), `nonet` (network
  disabled), or a custom wrapper command prefix. Query or update a session's
  sandbox mode via `run --sandbox [MODE] [session]`; active non-`off`
  modes are recorded in `<session>/0`'s `Sandbox:` header.
- **Writable mounts (`Bundle-Mount`)**: A comma-separated `Bundle-Mount`
  transport header grants `strict`/`nonet` blocks write access to extra
  existing files or directories (for example `~/tickets/TODO.md`), bound
  read-write by `bwrap` (`--bind`) or Seatbelt (`literal` for files, `subpath`
  for directories) while parent directories stay read-only. Mounts resolving to
  `/`, `$HOME`, ancestors of `Workdir` or `$HOME`, the session state directory,
  secret directories (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.kube`,
  `~/.config/gh`, `~/.config/gcloud`), `.git` paths, `.context.bundle`, or
  `.run-block.json` are dropped, and `.git/hooks` / `.context.bundle` inside
  mounted directories stay read-only. The `Sandbox:` header reports the count
  (`+N mount(s)`). File mounts must be edited in place: atomic rename-over
  writes need a writable parent directory.
- **`Bundle-Pre-Run` & `Bundle-Post-Run` hooks**: `Bundle-Pre-Run: <shell_cmd>`
  executes inside each step's shell process in `Workdir` before the step script
  (suppressing routine `stdout` via `>/dev/null`, capturing `stderr`, and
  failing fast with `[<session>/<step>] PRE-RUN ERROR (exit <rc>)` on non-zero
  exit) so environment exports, sourced shell libraries, functions, and shell
  options persist across all operations in the step. `Bundle-Post-Run:
  <shell_cmd>` filters the `<session>/0` start bundle body (before token
  counting, part ranges, and warning scans) and each step's captured output
  (before wrapping with `[<session>/<step>] START`/`END` and writing
  `<step>/out` and `<step>/out.ansi`) via `[shell_bin, "-c", post_run_cmd]` in
  `Workdir` with `scrub_child_env()`, failing closed on non-zero exit or
  `OSError` by replacing the output with `[<label>] POST-RUN ERROR (exit <rc>):
  output suppressed by Bundle-Post-Run (<stderr_summary>)`.
- **External approval hook (`RUN_BLOCK_APPROVE_CMD`)**: When set, `run`
  pipes the `--plan` JSON to this validator command before execution: exit `0`
  approves automatically, exit `2` requires interactive user confirmation with
  the validator's note, and any other exit code rejects execution
  (`NOT RUN: rejected: <note>`, or `NOT RUN: rejected by approve command
  (exit <rc>)` without a note).
- **Customizing risk rules (`RUN_BLOCK_SAFETY_*`)**: Disable specific built-in
  risk categories via `RUN_BLOCK_SAFETY_DISABLE=cat1,cat2` or register custom
  regex patterns via `RUN_BLOCK_SAFETY_RULES="cat1=regex1;cat2=regex2"`.
  Built-in `git-history` requires explicit `y` for history-changing Git
  commands (`commit`, `tag`, `merge`, mutating `stash`/`notes` subcommands,
  `branch` create/rename, ...); read-only forms stay silent.

## Step Artifacts & `--fix` Diagnostics

- **Step descriptors & saved artifacts (`<session>/<step>/`)**: Child `stdout`
  and `stderr` share a single descriptor (the PTY slave or capture pipe write
  end), so `<session>/<step>/out` preserves the exact interleaved write order
  without a separate `stderr` file. `out` is written once the block finishes and
  ends with the `[<session>/<step>] END` marker. `aborted` marks a block that
  was declined or rejected before running, `error` records a pre-execution
  failure message shown by `--show`, and `meta.json` stores the structured
  outcome (`ok`, `failed`, `interrupted`, `syntax-error`, `not-run`, `aborted`,
  `saved`), exit code, duration, optional `fix_target`, and model `reasoning`
  (also saved to `plan.md`). Steps created from a model reply (`run -r` or `run -rc`) also
  keep the untouched reply text in `reply.raw`.
- **Error summary & syntax context**: `END STEP` extracts its `Error:` summary
  line from the last meaningful line of `out` (preferring the last `Traceback`
  exception line when output ends with a generic test-runner summary tail). Both
  Python `SyntaxError` failures and shell syntax errors include a `+-2` line
  code context.
- **`--fix` failure hints & fuzzy-anchor repair**: When a `--fix` patch fails,
  `NOT RUN` appends `Hint:` lines diagnosing the root cause: closest matching
  line and similarity score for a missing anchor, collapsed backslashes from
  non-raw Python string literals (advising `r'...'` / `r'''...'''` for both
  `old` and `new`), trailing-newline mismatches, ambiguous anchors
  (`actual: N == 1`), discarded `text.replace(...)` / `re.sub(...)` return
  values, anchors located in a repository file instead of the target step
  script, or a shell script passed where a Python patch was expected (advising
  to run it as the next `<session>/<step>`). In an interactive `clipboard=prompt`
  TTY, a single missing anchor with `similarity >= 0.85`, a clear margin over
  the runner-up, and no backslash-unescaping mismatch adds `r(epair)` to the
  `NOT RUN` clipboard prompt (`Enter`/`y` copies `out` by default; `r` replaces
  the anchor and re-runs); `-y`, `--headless`, and `clipboard=auto` never offer
  fuzzy repair. Pasted payloads stop at the first closing terminator, strip nested
  wrappers and fence debris, and recover a missing terminator before a closing
  fence.

## Configuration Files

Every setting resolves from the environment first, then the project
`.run-block.json`, then the user `config.json`, then the built-in default;
`run --config` prints each value with its source (`env`, `project`,
`config`, `default`).

- **User config**: `XDG_CONFIG_HOME/run-block/config.json` (default
  `~/.config/run-block/config.json`), or `RUN_BLOCK_CONFIG=PATH` when set.
  Keys are the lowercase setting names (`pager`,
  `max_fix_attempts`, `approve_cmd`, ...). `run --config KEY=VALUE` writes the file with `0600`
  permissions; an empty value unsets the key.
- **Project config**: `.run-block.json` in the working directory may set only
  non-privileged keys: `clipboard`, `token_stats`, `progress`, `pager`,
  `max_fix_attempts`, `max_state_mb`, `auto_archive`, `auto_append`, `bundle_max_tokens`,
  `fragment_max_tokens`, and `large_output_bytes`. Hooks, commands, safety
  switches, `auto_confirm_*` settings, sandbox, paths, and the update URL are ignored and listed by `run --config`.
- **Invalid JSON** in either file fails with an explicit error.

Step environments never contain `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`,
`RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or
`AWS_SESSION_TOKEN`, in every sandbox mode.

## License

[MIT](LICENSE) © 2026 [vitalio](https://github.com/vitalio)
