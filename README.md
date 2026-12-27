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
| `run --list`, `-l [--archive] [session \| --filter TEXT]` | List active and archived (`[ARCHIVED]`) sessions with block count, size, UTC timestamp, `Workdir`/`Role`/`Task` headers, the last step outcome (`ok (<duration>)`, `exit <rc> (<duration>)`, `syntax-error (exit <rc>)`, `not-run`, `aborted`, `saved`) and `next: <session>/<step>` for open sessions (`[DONE]` marks completed and `[CANCELLED]` marks cancelled sessions, both without `next:`; step execution on a cancelled session exits `2`); `--archive` lists only archived sessions in `<base_dir>/archive/`, and `--filter TEXT` keeps only sessions whose name or any header value contains `TEXT` (case-insensitive) |
| `run --done [-y] [session] [-m NOTE] [--report-file PATH] [--no-archive]` | Mark a session (default: latest) as completed, print the `END SESSION` summary with accumulated statistics, and archive the session into `<base_dir>/archive/<session>.tar.gz` when `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE` is enabled; models do not call it and instead end their final reply with `[<session>] DONE` (or `[<session>] DONE: <note>`), which `run -r` and `Paste from clipboard` turn into the same completion with the reply prose shown as `Report:`; `--report-file PATH` stores the file text as the full `completed_report`, and `--no-archive` skips auto-archiving so `run --clean <session>` can pack the session later |
| `run --start\|--list\|--show\|--done ... --json` | Machine-readable mode for external brokers: print exactly one JSON document on `stdout` (`{"schema": 1, "ok": true, ...}` or `{"schema": 1, "ok": false, "error": {"code", "message"}}`) with diagnostics on `stderr` and exit `0` (ok), `1` (failed analysis), or `2` (contract error, nothing mutated); `--start` returns `session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`; `--list` returns `sessions` records (active or archived, read in memory); `--show` returns the session record, a block with `script`/`out`/`error`, or `text` for `--script`/`--out`/`--part N`/`--system`/`--user`; `--done` returns the session record including the full `completed_report`. Files written by external tools belong under `<session>/ext/<tool>/` and survive archiving and restoration |
| `run -i \| --info [session[/step]]` | Open the fullscreen card ribbon (`i(nfo)`) focused on `<session>/<step>`, the `<session>/0` bundle, or the latest step of `<session>` (latest step of the latest session when omitted; transparently unpacks archived sessions) with the `Actions` dialogue bound to the session head (`Step 0`, unexecuted `Step #: Input`, or finished `Step #: Output`); requires a TTY, and leaving with `q` → `y` continues in the live inline card of the session head (auto-archiving when newly completed in the TUI) |
| `run --show [session[/step]] [--script \| --out]` | Show session path, state, size, update time, statistics, headers (including `Bundle-*` transport headers), and all blocks for a bare `<session>`, the `<session>/0` bundle, or saved script and output of `<session>/<step>` (transparently unpacking archived sessions); `--script` / `--out` print only the script or only the captured output (a bare `<session>` selects its latest block) |
| `run --propose --json [--session S] [--fix-target REF] [--reasoning TEXT \| --reasoning-file PATH] [--transport api_tool] < script` | Materialize the next step (`block.sh` or, with `--fix-target`, `fix.py`) without running it: validates syntax (or `validate_fix_ast()`), writes `plan.md` and `meta.json` with `"outcome": "proposed"` and `proposed_sha256`, and returns `step`, `proposed_sha256`, `plan`, `findings` (syntax and AST failures exit `1` and materialize nothing; `--plan` stays stateless) |
| `run --reopen SESSION [-y] [--headless] [--json \| --json-out PATH]` | Unpack an archived session and clear its completed mark so `--propose` can continue it: asks `Reopen session?` (default No, same `SESSION COMPLETED` card as step runs) unless `-y`, `--headless`, or `RUN_BLOCK_AUTO_CONFIRM_REOPEN=on` (ignored while the hold file exists). Returns `session` and `reopened` (`false` when the session was not completed); `declined` (exit `1`, the session stays completed and an archive stays packed), `not_found`, `usage`, and `session_cancelled` are errors. Run it on the TTY with `--json-out`; `--json` on stdout never prompts. A `--propose` refused with `session_completed` also leaves an archive packed |
| `run --reject <session>/<step> [-m REASON] --json` | Move only a `proposed` step to `not-run` and return `tool_result` `[<session>/<step>] NOT RUN: ...`; any other state returns `step_not_proposed` with the current `outcome` and changes nothing |
| `run [-y] <session>/<step> --reasoning TEXT \| --reasoning-file PATH` | Attach reasoning to a normal or `--fix` step (saved to `plan.md`, shown in `START STEP`) |
| `run [--headless -y] --json[=stream] <session>/<step> [--expect-sha256 H]` | Execute a step and print one JSON result on `stdout` (`step`, `outcome`, `exit_code`, `duration_ms`, `proposed_sha256`, `script_sha256`, `edited`, `syntax_ok`, `findings`, `output` (step output without `prompt.md`), `prompt` (`prompt.md` text or `null`), `tool_result` equal to the clipboard payload, i.e. `output` plus the prompt; output and cards go to `stderr`). A `proposed` step runs its `block.sh` (non-empty `stdin` must equal it, else `script_conflict`); a missing step runs `stdin` (`empty_script` when empty); any other step returns `step_not_proposed`. Exit `0` ok, `1` failed step (`ok: false`, `error.code` is the outcome), `2` contract error (`sha256_mismatch` with `expected`/`actual` leaves `meta.json` unchanged); `RUN_BLOCK_APPROVE_CMD` still gates the run; `=stream` prints a `step_start` line before the final `step_end` document |
| `run [--headless -y] [--json \| --json-out PATH] [--expect-sha256 H] --fix <session>/<fix_step>` | Execute a `proposed` fix step (from `--propose --fix-target`) instead of reading the patch from `stdin`: `stdin` must be empty or equal `fix.py` (`script_conflict`), non-proposed steps return `step_not_proposed`, and the result document matches step runs (`proposed_sha256` then covers the patched script, `--expect-sha256` the `fix.py` text) |
| `run [-y] --json-out PATH [--expect-sha256 H] <session>/<step>` | Interactive run with the usual cards that atomically writes the same result document to `PATH` on exit, including `not-run` / `aborted` with a `NOT RUN` `tool_result` on reject, abort, and `Ctrl+C` (`--expect-sha256` checks the script loaded into `START STEP`; a later `e(dit)` is reported via `edited`) |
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
| `--json-out PATH` | Write the `--json` result document of an interactive `<session>/<step>` run to `PATH` atomically on exit; with `--start`, render the `START SESSION` card as usual, then write the `--start --json` document (or the error envelope, exit `1`/`2` as for `--json`) to `PATH`, also when the card handoff is declined |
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
| `RUN_BLOCK_PAGER` | `cat` | Non-interactive pager command exported to child steps across `PAGER`, `GIT_PAGER`, `GH_PAGER`, `MANPAGER`, `SYSTEMD_PAGER`, `BAT_PAGER`, `AWS_PAGER`, `PSQL_PAGER`, and `DELTA_PAGER` (`inherit`/`off`/`0`/`false` preserves parent pager variables) |
| `RUN_BLOCK_PROGRESS` | `1` | Show live `[N/M]` step progress markers and elapsed timings during interactive execution (`0`/`false` to disable) |
| `RUN_BLOCK_MAX_FIX_ATTEMPTS` | `2` | Max consecutive failed `--fix` attempts per base step before requiring `<session>/<step+1>` |
| `RUN_BLOCK_MAX_STATE_MB` | `100` | Warn on `stderr` when total session state size exceeds this threshold in MB (`0` disables) |
| `RUN_BLOCK_AUTO_ARCHIVE` | `true` | Automatically pack completed sessions into `<base_dir>/archive/<session>.tar.gz` upon `run --done`, `[<session>] DONE` replies, or exiting the fullscreen TUI after completion (`0`/`false` disables; also `auto_archive` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_AUTO_APPEND` | `true` | When a block targets a step label that already exists (reopened session), append it as the next free step without asking; `0`/`false` restores the Append / Overwrite dialogue and the `NOT RUN` result without a TTY (also `auto_append` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_SHELL` | `bash` | Shell binary (`bash` or POSIX `sh`) |
| `RUN_BLOCK_EDITOR` | `auto` | Override the external editor command for `E` / `Ctrl-E`, `START SESSION` `p(rompt)`, `m(eta)`, and `e(dit)` outside `Prompt` inside `i(nfo)` (`auto` uses `VISUAL` / `EDITOR`); `+<line>` is passed to `vi`, `vim`, `nvim`, `view`, `nano`, and `emacs` |
| `VISUAL` / `EDITOR` | `vim`/`less`/`nano` | Terminal editor/viewer for `E` / `Ctrl-E`, `START SESSION` `p(rompt)`, `m(eta)`, and `e(dit)` outside `Prompt` inside `i(nfo)` |
| `RUN_BLOCK_SAFETY_DISABLE` | *(none)* | Comma-separated built-in risk categories to disable |
| `RUN_BLOCK_SAFETY_RULES` | *(none)* | Semicolon-separated `<cat>=<regex>` rules |
| `RUN_BLOCK_UPDATE_URL` | GitHub `main/run` | Override remote script URL used by `--update [--check]` |
| `RUN_BLOCK_CONFIG` | `XDG_CONFIG_HOME/run-block/config.json` | User config file path |
| `RUN_BLOCK_HANDOFF` | `clipboard` | `tool` replaces the clipboard handoff with a model-oriented one: `END STEP` and `START SESSION` ask `Send output to model?`, TUI buttons read `Send to model` / `Send prompt only` / `Send existing`, and no clipboard command is looked up or run (no `xclip` needed); the payload is taken from the step files by the tool bridge. `clipboard=never` still disables the prompt; not read from `.run-block.json` (also `handoff` in `config.json`) |
| `RUN_BLOCK_CARD_MIN_COLS` | `80` | Minimum fullscreen TUI card width (at least 20); the card ribbon shows `max(1, (cols + 1) // (N + 1))` cards side by side (also `card_min_cols` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_LARGE_OUTPUT_BYTES` | `100000` | Outbound payload size in bytes above which copying asks for an explicit `y` (positive integer; invalid values use the default; also `large_output_bytes` in `config.json` / `.run-block.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_START` | `off` | `clean` starts `START STEP` without the Enter press when it has no blocking safety findings (the card is still rendered); never for step conflicts or syntax errors (also `auto_confirm_start` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_REOPEN` | `off` | `on` reopens a completed session without the `Reopen session?` question when a step is run on it or `--reopen` is used (unlike `-y`, `START STEP` still asks; also `auto_confirm_reopen` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_ALLOW` | *(none)* | Comma-separated risk categories (for example `git-history,git-push`) whose findings stay visible on the card but no longer need an explicit `y`; with `auto_confirm_start=clean` such a step also starts without Enter. `unicode-spoof` is never allowed and unknown names fail in `--config`. Unlike `RUN_BLOCK_SAFETY_DISABLE`, findings are not hidden (also `auto_confirm_allow` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_END_BYTES` | `0` | Confirm the `END STEP` output handoff automatically when the payload (output plus `prompt.md`) is at most this many bytes (`0` = off). The effective limit is `min(this, RUN_BLOCK_LARGE_OUTPUT_BYTES)`, so the explicit `y` for large output stays. Also applies with `--json-out`, which shows the same `END STEP` prompt (also `auto_confirm_end_bytes` in `config.json`) |
| `RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE` | *(none)* | Path of a hold file: while it exists at the moment of a decision, all `auto_confirm_*` decisions (`start`, `allow`, `end_bytes`, `reopen`) are ignored and the normal prompts are shown. Checked at every decision; `run` never creates or deletes it. `-y` and `RUN_BLOCK_APPROVE_CMD` are unchanged. Environment and user `config.json` only (also `auto_confirm_hold_file` in `config.json`) |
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
right border is drawn). Inline cards do not redraw on terminal resize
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
| `START STEP` (conflict) | `[C(opy)/a(ppend)/o(verwrite)/n] · e(dit)/i(nfo):` | Shown when the step already exists (`Conflict: <step> already exists; a(ppend) -> <next>`) or the previous step has not run (only `a(ppend)/n`); `Enter`/`c` copies the existing `<step>/out` (plus `<step>/prompt.md`) to the clipboard without running the block (offered only when `out` exists), `a` runs the block as the next free step at the session end, `o` replaces the existing step in place, `n`/`Esc` cancels; `i(nfo)` shows the existing `Output` next to the candidate `Script`; without a TTY the block is `NOT RUN` |
| `END STEP` | `[Y/n] · p(rompt)/i(nfo):` | Shows `Output` as a per-operation breakdown mirroring `START STEP` `Script` (`N. [<tag>] <stats> · <duration>`, `(failed)` on the failing operation) instead of the raw output tail; copy `<step>/out` (plus `<step>/prompt.md` when present) to the clipboard, create or re-edit the step prompt in `$EDITOR` with `p(rompt)` (shown as a `Prompt (<stats>):` section; per-section `(<stats>)` appear only when both sections are present), or open `i(nfo)` |
| `SYNTAX ERROR` / `NOT RUN` | `[Y/n] · p(rompt)/i(nfo):` (or `[Y/n] · p(rompt)/r(epair)/i(nfo):`) | Copy formatted `[<session>/<step>]` result to clipboard, append a trailing `p(rompt)` note to `out`, replace an unambiguous non-backslash-collapsed `--fix` anchor with `r(epair)`, or open `i(nfo)` |
| `END SESSION` | *(summary card)* | Displays session completion note, step counts (ok/failed/`--fix`/renumbered), and total duration |
| `SESSION COMPLETED` | `[y/n] · i(nfo):` | Shown before running a block on a completed session (`Enter` is ignored); `y` (or `-y`/`--yes`) clears completion and reopens |
| `CLEAN SESSIONS` | `[y/n]:` | Confirm (`Enter` is ignored) archiving (or permanently deleting with `--purge`) target sessions during interactive `run --clean` |

### Prompt Action Keys

| Key | Action |
| :--- | :--- |
| `Enter` / `y` | Accept the uppercase default action (run clean step or copy output/bundle to clipboard) |
| `n` / `Esc` | Cancel or skip the current prompt without proceeding |
| `p` (`p(rompt)`) | `END STEP`: open `<step>/prompt.md` in `$VISUAL`/`$EDITOR` (created on first use, re-edited on later presses, removed when saved empty); other cards: open a temporary `.md` file and append saved text to `===== Prompt =====` in `<session>/0` or step `out` (preserving `0.orig` / `out.orig`) |
| `c` (`C(opy)`) | `START STEP` conflict: copy the existing step `out` (plus `prompt.md`) to the clipboard without running the block (default on `Enter`) |
| `a` (`a(ppend)`) | `START STEP` conflict: run the block as the next free `<session>/<step>` at the session end and record a renumber notice in `out` |
| `o` (`o(verwrite)`) | `START STEP` conflict: clear the existing step artifacts and run the block in its place |
| `r` (`r(epair)`) | `--fix` `NOT RUN` (when an unambiguous non-backslash-collapsed match exists): replace the missing anchor with the closest match and re-run the patch |
| `[` / `]`, `{` / `}`, `b` | `START STEP` / `END STEP`: open the previous, next, first, or latest step of the session, or the session bundle `<session>/0`, in `i(nfo)`; `q` → `y` returns to the card |
| `i` (`i(nfo)`) | Open the fullscreen card ribbon (a 1-2 line Session Panel above the `Step 0`, `Step #: Input`, and `Step #: Output` cards); the alternate screen stays up across copies, pastes, and conflict decisions until `q` → `y` |

### Fullscreen `i(nfo)` Inspector Shortcuts

| Key | Context | Action |
| :--- | :--- | :--- |
| `Up`/`Down`, `j`/`k`, `PgUp`/`PgDn` | All `i(nfo)` views | Scroll the fullscreen report vertically (the footer shows `Lines a-b/N` and the scroll hint only when the body overflows) |
| `/`, `n` / `N` | All `i(nfo)` views | Search the current view (fullscreen panel, `PART`, or operation view; in the step overview `/` first opens the focused panel, or the active log from `Actions`, fullscreen): `/` opens a footer query (smart case: case-insensitive unless the query contains uppercase; `Enter` applies, an empty query repeats the last one, `Esc` cancels), matches are highlighted with the current one styled distinctly when color is enabled, and the footer shows `/<query> i/N`; while a query is active `n` / `N` jump to the next/previous match (wrapping) instead of the next/previous part or operation, and `Esc` clears the query |
| Mouse wheel | All `i(nfo)` views | Fullscreen views request no mouse tracking, so native terminal text selection works, and enable Alternate Scroll Mode (`?1007h`; disabled on exit and around external editors) so the wheel arrives as `Up`/`Down` in the active view (scrolling the report or a section, moving the `Parts` cursor, scrolling the active log while `Actions` is focused, or moving the built-in editor cursor) |
| `1`..`9`, `Tab` / `Shift-Tab`, `[` / `]`, `{` / `}` | Card ribbon | `1`..`K` focus a visible card slot and `Tab` / `Shift-Tab` cycle the slots; `[` / `]` shift the ribbon window by one card keeping the active slot, and `{` / `}` jump to the first or last cards (nothing happens at an end) |
| `b`, `o`, `Up`/`Down`, `Enter` | `Step 0` card | `b` focuses the bundle parts table and switches `l(og)` to its `Part` tab; `o` (`o(rder): model/tree`) toggles live between the source-chain hierarchy tree (`#1..#M`, `[bundle]` folders and leaf parts) and the `[system]`/`[user]` model-delivery order table (`#1..#N`, canonical part indices) while keeping `Part` log and viewer selection synchronized; `Enter` opens `PART N/M` for a leaf part or `BUNDLE R/M` (with constituent part delimiters) for a folder row |
| `r` / `s` / `l` / `p` / `a`, `h`, `f` / `F`, `Esc`, `Enter` | Card ribbon | The Session Panel renders background-filled pills for the session, `Workdir`, and every other non-transport preamble header (`Role: <role>`, `Task: <task>`, `Title: <title>`, ...) on the left and `edited`, `sandbox:<mode>`, and `context: ~<used> / <limit> (<pct>%)` pills on the right (one row when it fits, two otherwise), while the Bottom Bar right shows the live session workflow status pill (`● AWAITING EXECUTION`, `● AWAITING SEND TO MODEL`, `● AWAITING MODEL REPLY`, or `✓ DONE`). `K = max(1, (cols + 1) // (card_min_cols + 1))` cards share the width (`card_min_cols`, default 80); each card has a header row above its box (`[<slot>] Step <n>[: Input|Output] [LATEST|DONE] · <status> · <size> · ~<tokens>`) and its first panel title in the top border, and the active card's frame is accented. `Step 0`: `b(undle)`, `l(og)` (`Bundle` / `Part`), `p(rompt)` (the root user `Prompt` fragment), `a(ctions)`; `Step #: Input`: `r(easoning)` (rendered Markdown), `s(cript)` (operations `#1..#N`), `l(og)` (`Script` / `Part` / `Raw`), `a(ctions)`; `Step #: Output`: `r(esult)` (operation results with timings), `l(og)` (`Term` / `Part` / `Raw`), `p(rompt)`, `a(ctions)`. Panel letters focus panels of the active card (`a(ctions)` by default; the focused panel's own letter does nothing), and `h` opens the `Session Headers │ Step Headers` table fullscreen. Panels size to their wrapped content, `a(ctions)` stays at the bottom at its button rows, and empty panels collapse to their divider (a prose-only reply gives `r(easoning)` the card, a card without results gives `p(rompt)` the card). `f` zooms the focused panel to the card and `F` to the whole screen (tables share the zoom 50/50 with `l(og)`); `Esc` leaves the zoom, then returns a table focus (restoring its full log tab) or any panel to `a(ctions)`, then resets the selected button; `Enter` opens the focused panel fullscreen. Log tabs: `Script` (`block.sh`, or `fix.py`), `Part` (the selected operation), and `Raw` (the verbatim `<step>/reply.raw` or API turn, else thinking or `plan.md`); `Term` (operation headers `▸ [k/N] [<tag>] <desc> · ✓ <time>` with the output in the child's colors from `<step>/out.ansi`), `Part`, and `Raw` (the exact payload copied for the model). `L` cycles the active card's log tabs and `Left`/`Right` the focused log's. Colors use TrueColor, 256, or 16 colors (`NO_COLOR` renders plain), scripts and replies get line highlighting, and built panels are cached until their files, a log tab, or the width change |
| `Up`/`Down`, `j`/`k`, `Enter` (`Parts` cursor) | `s(cript)` / `r(esult)` tables | One `Parts` cursor (part 1 on entry) moves across the numbered operation rows `1..N` of the focused column, highlights the selected row there, dims the matching row in the other column, and scrolls both columns together; focusing the table or moving the cursor switches that card's log to its `Part` tab (the `block.sh` slice in `Input Log`, the operation's `Term` block in `Output Log`), `Esc` restores the full tab and returns focus to `Actions`, and `Enter` opens `PART k/N` (`Command`, `Timing`, `Script-Range`) with the operation's `block.sh` slice from `Input`, or its captured output slice (`Range: lines a-b of <out>`) from `Output`; `n`/`N` step across operations, `e`/`E` open the shown artifact in the external editor (`block.sh` from `Input`, `out` from `Output`), `o` edits `out` from `Output`, `s` edits the script, `m` opens `meta.json` |
| `Tab` (`Tab: full` / `Tab: parts`) | Fullscreen `Script` panel | Toggle both columns between the `Parts` breakdown tables and the full raw script and output text |
| `l`, `Esc` | Fullscreen `Script` panel | Keeps the focused column's log (`Input Log` for `Input`, `Output Log` for `Output`) visible below `Script` so selected parts read immediately while browsing; `l` switches to a log fullscreen and `Esc` there returns to fullscreen `Script` (from the overview, `Esc` returns to the overview) |
| `d` (`d(elete)`) | Focused `Prompt` panel | Delete `<step>/prompt.md` after the modal `Delete prompt?` confirmation, leaving the always-visible `Prompt` section empty |
| `n` / `N` | `PART` / `BUNDLE` viewer | Step forward or backward across sequential numbered rows `1..M` |
| `e` (`e(dit)`) | `START SESSION` / step `i(nfo)` | Focused `Prompt` panel: edit `<step>/prompt.md` in the built-in editor (falling back to the external editor without a TTY); everywhere else (`<session>/0.raw` with boundary markup and `0.orig`, `block.sh` with `block.orig.sh`, `out` with `out.orig`, `PART` and operation views) open the artifact in the external editor without leaving the alternate screen and re-parse in place |
| `E` | `START SESSION` / step `i(nfo)` | Open the same artifact directly in the external editor (`RUN_BLOCK_EDITOR`, `VISUAL`, or `EDITOR`) without leaving the alternate screen |
| Arrows, `Home` (`Ctrl-A`) / `End`, `PgUp`/`PgDn`, `Backspace`/`Delete`, `Enter`, `Tab`, `Ctrl-K` | Built-in editor | Move the cursor and edit UTF-8 text in place (`Ctrl-K` deletes to the end of the line or joins the next line); the header marks unsaved changes with `[+]` and the footer shows `Ln`/`Col` |
| `Ctrl-S` / `Esc` / `Ctrl-E` | Built-in editor | `Ctrl-S` saves (writing the `*.orig` backup before the first change), `Esc` closes (asking `Discard unsaved changes? [y/n]` when dirty), and `Ctrl-E` saves pending edits, opens the external editor at the cursor line, and reloads the file on exit; changes made on disk by other programs (detected by `mtime` and `sha256`) reload a clean buffer automatically or prompt `o(verwrite)` / `r(eload)` / `Esc` (keep editing) when the buffer has unsaved changes |
| `s` (`s(cript)`) / `o` (`o(utput)`) | Non-step `i(nfo)` views (`SESSION COMPLETED`) | Edit the saved block script or captured step output in the external editor (preserving `*.orig` backups and updating stats) |
| `p` (`p(rompt)`), `e` | `Step 0` card | `p` focuses `p(rompt)` (the trailing root user `Prompt` fragment of `<session>/0`); `e` there appends a prompt note via `$VISUAL`/`$EDITOR` and recalculates token stats |
| `p` (`p(rompt)`), `e` | `Step #: Output` card | `p` focuses `p(rompt)`; `e` there creates or edits `<step>/prompt.md` in the built-in editor (removed when saved empty); the external editor opens only via `E` / `Ctrl-E` |
| `m` (`m(eta)`) | All `i(nfo)` views | Open `<session>/meta.json` (`START SESSION`) or `<session>/<step>/meta.json` (step cards) in `$VISUAL`/`$EDITOR` |
| `y` / `c` / `Enter` | `Step 0` and `Step #: Output` cards | Copy `<session>/0`, or `out` plus `prompt.md`, to the clipboard in place with a toast and keep the TUI open |
| `Left`/`Right`, `Enter`, `Up`/`Down` (`Actions` focused) | Head card of the ribbon (opened from an inline card or `run -i`) | `a(ctions)` shows up to two diagnostic rows (conflict, safety warnings, analyzer notes, exit / error / `--fix` status, renumber notes, protocol and prompt-injection warnings, `✓ Session completed: <report>`; more lines collapse into `(+N) <last>`) above horizontal buttons: `Left`/`Right` move the selection, `Enter` activates it, and `Up`/`Down`, `PgUp`/`PgDn`, and the mouse wheel scroll the card's log. `Step 0`: `Copy to clipboard` (copies `<session>/0` in place and moves to `Paste from clipboard`) and `Paste from clipboard`. `Step #: Input`: `Execute script` (with safety warnings it first asks `Safety warning detected. Execute anyway?`) and `Copy prompt only` (writes the prompt first when `<step>/prompt.md` is empty, records the step as `not-run` with `[<session>/<step>] NOT RUN: skipped by user; see prompt below.`, copies that line with `prompt.md`, and switches in place to `NOT RUN` with `Paste from clipboard` selected), or on `STEP ALREADY EXISTS` `Copy existing` / `Append as <step>` / `Overwrite step` / `Cancel` next to the existing step's `Output` card (`Append` and `Overwrite` confirm first, then run inline once the TUI is left). `Execute script` leaves the view and runs the step in the inline card (the view never spawns a step). `Step #: Output`: `Copy to clipboard` (copies `out` plus `prompt.md` in place and moves to `Paste from clipboard`; above 100 KB `a(ctions)` warns `⚠ Large output: <size> (~<tokens> tokens) exceeds 100 KB` and copying asks `Large output (<size>). Copy full output anyway?`), `Copy prompt only` (copies `[<session>/<step>] Output omitted (<size>); see user prompt below.` plus `prompt.md`), and `Paste from clipboard` (the reply must hold a runnable `run` / `--fix` block for the current session, or end with `[<session>] DONE` to mark the session completed and materialize and focus the `DONE` completion card on the ribbon; errors such as `Clipboard block belongs to session s810 (expected s811)` appear as a toast, while a valid reply is saved as the next step and its `Input` card opens in the same fullscreen session). History cards show no buttons |
| `y` / `c`, `v` | Head card dialogue | Shortcuts for the confirming choice (`Execute script`, `Copy existing`, or `Copy to clipboard`) and `Paste from clipboard`; `y` / `Enter` also confirm a modal Bottom Bar confirmation (`[ Yes (y/Enter) ] [ No (n/Esc) ]`) |
| `Esc`, `q` / `Ctrl+C`, `i` | All `i(nfo)` views | `Esc` only leaves a zoom, cursor or part subview, panel fullscreen, search, or a modal confirmation and never exits the TUI, and `i` is ignored inside it; `q` / `Ctrl+C` ask `Leave fullscreen TUI?` (`y`/`Enter` leave, any other key stays), and leaving continues in the live inline card of the session head (`START SESSION`, `START STEP` for an unexecuted step, or `END STEP` for an executed step), where `i` re-enters fullscreen; transient feedback (`✓ Copied ...`, `✗ ...`) is a toast on the right of the Bottom Bar that clears after about 3 seconds |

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
  `-p`/`--prompt` text and interactive `p(rompt)` notes merge only into a
  trailing root user `prompt` fragment (`chain: []`, `name: "Prompt"`), or
  append a new trailing root `Prompt` part after upstream producer `prompt`
  fragments (such as `chain: ["vitalio/todo-md"]`), and any empty `prompt` fragment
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
  the validator's note, and any other exit code rejects execution (`NOT RUN`).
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
  outcome (`ok`, `failed`, `syntax-error`, `not-run`, `aborted`, `saved`), exit
  code, duration, optional `fix_target`, and model `reasoning` (also saved to
  `plan.md`). Steps created from a model reply (`run -r` or `run -rc`) also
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
  `fragment_max_tokens`, `card_min_cols`, and `large_output_bytes`. Hooks, commands, safety
  switches, `auto_confirm_*` settings, sandbox, paths, and the update URL are ignored and listed by `run --config`.
- **Invalid JSON** in either file fails with an explicit error.

Step environments never contain `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`,
`RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or
`AWS_SESSION_TOKEN`, in every sandbox mode.

## License

[MIT](LICENSE) © 2026 [vitalio](https://github.com/vitalio)
