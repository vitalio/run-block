# 0007: Non-interactive step execution

**Status:** Accepted (D17).

## Context

A step is meant to run autonomously, but on a TTY it inherited the operator
terminal as `stdin`, while `--headless` and `--json` steps received
`/dev/null`. An interactive program (an observed case: `sqlite3` started as a
REPL, also editors and credential or confirmation prompts) hung until the
operator interrupted it, and the model never saw what the program waited on.
Steps have no timeout.

Two facts shape the design:

- Prompts for passwords and confirmations are often read from `/dev/tty`,
  not from `stdin`. A PTY step is not a session leader, so its controlling
  terminal stays the operator terminal, and changing `stdin` does not close
  that path.
- Child environment defaults are injected before `scrub_child_env`, as for
  `RUN_BLOCK_PAGER`; none of the new names match the secret-variable filter.

## Decision

Principle: a step never receives user input.

1. **`stdin` is `/dev/null` for every step in every mode.** The PTY remains
   only for output (`stdout`/`stderr`); the runner no longer opens `/dev/tty`
   for the child. Interactive programs get EOF: a REPL or pager-less tool
   exits, usually with status `0` and empty output. This silent exit is
   accepted and documented in the embedded rules (call programs in their
   non-interactive form, for example `sqlite3 db "SQL"`, `python3 -c`).
2. **Editors.** Child steps get `GIT_EDITOR=true` and
   `GIT_SEQUENCE_EDITOR=true` (Git accepts the prepared message or todo list;
   `git rebase --continue` and `git merge` work, `git commit` without `-m`
   fails with an empty message) and `EDITOR=false`, `VISUAL=false` (`crontab
   -e`, `visudo` and similar fail visibly instead of pretending success).
   The opt-out setting is `RUN_BLOCK_STEP_EDITOR=off|inherit`; the existing
   `RUN_BLOCK_EDITOR` (operator editor) is unrelated and unchanged.
3. **Prompts.** Child steps get `GIT_TERMINAL_PROMPT=0`,
   `DEBIAN_FRONTEND=noninteractive`, `PIP_NO_INPUT=1`, and
   `GIT_SSH_COMMAND="ssh -o BatchMode=yes"`. Unlike the pager, a value the
   operator already exported wins (set only when unset); the SSH default is
   set only when neither `GIT_SSH_COMMAND` nor `GIT_SSH` is set, because it
   would override `core.sshCommand`. The opt-out setting is
   `RUN_BLOCK_STEP_PROMPTS=off|inherit`.
4. **Scope and guards.**
   - Defaults are added before `scrub_child_env` and apply in every sandbox
     mode, including `off`.
   - One code path serves the TUI, `--headless`, and `--json`; the JSON result
     gains no fields.
   - The nested-run guard is unchanged (`IN_RUN_BLOCK=1`, mutations inside a
     step exit `2`).
   - Both new settings follow the normal `env > user config > default`
     precedence and are not in the project `.run-block.json` allowlist, so a
     project cannot disable the protection.

## Rejected Alternatives

- **Keeping `/dev/tty` as `stdin` on a PTY and relying on environment
  variables only:** a REPL still hangs.
- **`EDITOR`/`VISUAL` set to `true` everywhere:** `crontab -e` and similar
  commands would report success without changing anything.
- **`false` for Git editors:** breaks `git rebase --continue` and `git merge`,
  which are safe with the default message.
- **A safety scanner finding for bare REPL invocations:** a growing heuristic
  list, contrary to ADR 0006.
- **A step timeout or idle watchdog:** cannot tell waiting for input from a
  long computation on a PTY.
- **`CI=1`:** changes tool and test behavior beyond input handling.
- **A note on steps that exit `0` with empty output:** many quiet commands
  (`mkdir`, `cp`) would trigger it.
- **`setsid` to detach the controlling terminal:** would also block
  `/dev/tty` prompts, but requires reworking foreground handoff and interrupt
  handling; deferred as a separate backlog question.

## Consequences

- REPLs and other interactive programs no longer hang, but exit silently; the
  model must be told to use non-interactive forms (embedded rules task).
- Programs that read `/dev/tty` directly (`sudo`, `ssh` passwords, credential
  helpers) can still prompt the operator on a PTY step. Environment defaults
  remove the common cases only.
- Operators who rely on an editor or prompt inside a step use
  `RUN_BLOCK_STEP_EDITOR=inherit` or `RUN_BLOCK_STEP_PROMPTS=inherit`.
- The new settings extend the `--help` tables and `README.md`.
