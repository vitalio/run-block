#!/usr/bin/env python3
# run-block-repo: vitalio/run-block
"""Safe, sequential terminal block execution protocol for AI coding agents."""

from __future__ import annotations

if __doc__ is None:
    raise SystemExit("missing usage documentation")

import ast
import contextlib
import difflib
import hashlib
import json
import math
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import time
import unicodedata
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

try:
    import pty
    import termios
    import tty
    HAS_PTY = True
except ImportError:
    pty = None  # type: ignore[assignment]
    termios = None  # type: ignore[assignment]
    tty = None  # type: ignore[assignment]
    HAS_PTY = False

VERSION = "__VERSION__"
REPO_MARKER = "run-block-repo: vitalio/run-block"
DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/vitalio/run-block/main/run"
EMBEDDED_RULE_BASH = "__EMBEDDED_RULE_BASH__"
EMBEDDED_RULE_API = "__EMBEDDED_RULE_API__"


HELP_USAGE = (
    "{prog} [options] [<session>/<step>]",
    "<command> | {prog} [options]",
)

HELP_SESSION_COMMANDS = (
    ("{prog}", "Start a rule-only session on TTY stdin (or read a bundle from piped stdin)"),
    ("<command> | {prog}", "Start a new session from a stdin context bundle into {base_dir}/<session>/0"),
    ("--start [opts]", "Start a session from stdin or rule-only on TTY (--session NAME, --force, --confirm)"),
    ("[-y] <session>/<step>", "Run the block from stdin (-y/--yes: auto-confirm START STEP and reopen a completed session)"),
    ("-r | --run [-c] [-y] [sess]", "Run full model reply from clipboard (-c), editor (TTY), or stdin with step inference"),
    ("--fix [-y] <session>/<ref>", "Patch <ref> script via Python on stdin and run as <ref>_N"),
    ("--retry [-y] [session/step]", "Re-run the last block of a session or <session>/<step>"),
    ("--done [session] [-m NOTE]", "Mark session completed and print END SESSION summary (later blocks ask to reopen)"),
    ("--done ... --no-archive", "Keep the completed session unpacked (pack later with --clean <session>)"),
    ("--done ... --report-file PATH", "Store the file text as the full completion report"),
    ("--propose --json [opts]", "Materialize stdin as the next proposed step (--session S, --fix-target REF, --reasoning TEXT, --reasoning-file PATH, --transport api_tool)"),
    ("--reopen SESSION [-y]", "Unpack an archived session and clear its completed mark (asks unless -y, --headless or auto_confirm_reopen; --json | --json-out PATH: reopened, or declined/not_found/usage/session_cancelled)"),
    ("--reject <ref> [-m TEXT] --json", "Move a proposed step to not-run (any other state: step_not_proposed, nothing changes)"),
    ("--headless -y [--json[=stream]] <ref>", "Run a proposed step (block.sh) or the script on stdin headlessly and print one JSON result (exit 0 ok, 1 failed step, 2 contract error; =stream adds a step_start line)"),
    ("--fix <ref> --json | --json-out", "Run a proposed fix step (fix.py) with the same JSON result, --expect-sha256 and exit codes as steps"),
    ("--reasoning TEXT | -file PATH", "Reasoning for <session>/<step> and --fix runs (shown in START STEP, saved to plan.md)"),
    ("--start|--list|--show|--done --json", "Print one JSON envelope on stdout (exit 0 ok, 1 failed, 2 contract error)"),
)

HELP_INSPECT_COMMANDS = (
    ("-i | --info [session[/step]]", "Open the fullscreen step view (default: latest step of the latest session)"),
    ("--list | -l [opts] [session]", "List sessions/blocks: last step, next free step ([DONE], [ARCHIVED]; --archive)"),
    ("--list --filter TEXT", "List only sessions whose name or headers contain TEXT (combinable with --archive)"),
    ("--show [session[/step]]", "Show session info (<session>), <session>/0 bundle, or block script, output, and backups"),
    ("--show <session> --part N", "Print only part N of <session>/0 (1-based part index, see --bundle-plan --json)"),
    ("--show <ref> --script|--out", "Print only a block's script or only its output"),
    ("--show [sess] --system|--user", "Print raw [system] or [user] scope of [<session>[/0]] (no banner; default: latest session)"),
    ("--show [sess] --system --transport api_tool", "Same, with the run rule swapped for the API tool-protocol rule"),
    ("--bundle-plan [opts] [sess]", "Print the Parts table and warnings from stdin or session (--order, --tree, --json)"),
    ("--plan", "Analyze the script from stdin and print the JSON execution and safety plan"),
)

HELP_CONFIG_COMMANDS = (
    ("--config [KEY[=VAL] | opts]", "Show settings with sources; get/set KEY[=VALUE] in config.json (KEY= unsets), open in editor (--edit), or print path (--path)"),
    ("--sandbox [MODE] [session]", "Show or set session sandbox mode (off, strict, nonet)"),
    ("--clean [opts] [session...]", "Archive sessions in {base_dir} or delete with --purge (--keep N, --older-than DAYS, --max-size MB, --all)"),
    ("--update [--check | --force]", "Self-update {prog} from GitHub (vitalio/run-block) or check for a newer version (--check)"),
    ("--uninstall [--purge]", "Remove installed {prog} binary (--purge also removes {base_dir})"),
)

HELP_COMMAND_SECTIONS = (
    ("Session & Execution Commands:", HELP_SESSION_COMMANDS),
    ("Inspection & History Commands:", HELP_INSPECT_COMMANDS),
    ("Configuration & Maintenance Commands:", HELP_CONFIG_COMMANDS),
)


HELP_OPTIONS = (
    ("-r, --run [session]", "Full-reply mode: extract block & reasoning from clipboard (-c), editor (TTY), or piped stdin"),
    ("-c, --clipboard", "Read full model reply directly from system clipboard (use with -r/--run, e.g. {prog} -rc)"),
    ("-y, --yes", "Auto-confirm START STEP and reopen a completed session (keeps TUI cards and clipboard prompts)"),
    ("--headless", "Non-interactive headless mode without TUI boxes or prompts (same as RUN_BLOCK_HEADLESS=1)"),
    ("-p, --prompt TEXT", "Embed repeatable prompt text into the started session bundle (===== Prompt =====)"),
    ("--sandbox [MODE]", "Set the sandbox mode for the run or started session (off, strict, nonet); bare flag means strict"),
    ("--json-out PATH", "Interactive <session>/<step>: on exit atomically write the --json result document to PATH (also for reject, abort, Ctrl+C, and outcome interrupted); with --start: render START SESSION, then write the start document"),
    ("--confirm", "With --start: ask at the START SESSION card (Enter/y continue; n, q, Ctrl+C, EOF cancel with exit 130, error code cancelled)"),
    ("--expect-sha256 H", "Abort with sha256_mismatch (exit 2, nothing changed) unless the script about to run has SHA-256 H"),
    ("-V, --version", "Print version and exit 0"),
    ("-h, --help", "Print this usage and exit 0"),
)

HELP_ENV = (
    ("RUN_BLOCK_AUTO_ARCHIVE=1|0", "Auto-archive completed sessions into {base_dir}/archive/ (default 1)"),
    ("RUN_BLOCK_AUTO_APPEND=1|0", "Append a block with an existing step label as the next step (default 0)"),
    ("RUN_BLOCK_AUTO_CONFIRM_REOPEN=off|on", "Reopen a completed session without asking when running a step (default off)"),
    ("RUN_BLOCK_AUTO_CONFIRM_START=off|clean", "Start START STEP without Enter when it has no blocking findings (default off)"),
    ("RUN_BLOCK_AUTO_CONFIRM_ALLOW=CATS", "Comma-separated risk categories that no longer need an explicit y (default none)"),
    ("RUN_BLOCK_AUTO_CONFIRM_END_BYTES=N", "Auto-confirm END STEP handoff up to N bytes, capped by large_output_bytes (0 = off)"),
    ("RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE=PATH", "While PATH exists, every auto_confirm_* decision is ignored (default none)"),
    ("RUN_BLOCK_INTERRUPT_GRACE_MS=N", "SIGINT to {prog} during a step: SIGINT to the step process group, then SIGTERM and SIGKILL N ms apart (default 3000; 0 = SIGKILL at once; a second SIGINT sends SIGKILL at once, skipping SIGTERM); SIGCONT follows SIGINT and SIGTERM, so a stopped (Ctrl+Z) step handles them; outcome interrupted, exit 130, END STEP still shows the output. SIGINT at START STEP or reopen cancels, at END STEP confirms. Processes that call setsid leave the group"),
    ("RUN_BLOCK_STEP_EDITOR=on|off", "Editor variables for child steps (GIT_EDITOR, EDITOR, ...) fail fast instead of opening an editor (default on; off/inherit keeps parent env)"),
    ("RUN_BLOCK_STEP_PROMPTS=on|off", "Prompt-suppressing variables for child steps (GIT_TERMINAL_PROMPT, DEBIAN_FRONTEND, ...) (default on; off/inherit keeps parent env)"),
    ("RUN_BLOCK_HANDOFF=clipboard|tool", "Outbound handoff: clipboard copy (default) or model tool bridge without clipboard"),
    ("RUN_BLOCK_PHASE_FD=N", "Inherited descriptor (N >= 3) that receives NDJSON phase events of a step run, --reopen, and --start --confirm: waiting (card start|end|reopen|session), running, done; read from the environment only, never passed to children (default none)"),
    ("RUN_BLOCK_CONFIG=PATH", "User config file (default: XDG_CONFIG_HOME/run-block/config.json)"),
    ("RUN_BLOCK_CWD=auto|cwd|PATH", "Working directory (auto prefers piped/session Workdir, project root, or $PWD)"),
    ("RUN_BLOCK_CARD_FRAME=open|full", "Inline cards: open-right layout (default open) or a full four-side frame"),
    ("RUN_BLOCK_MOUSE=on|off", "Fullscreen views: wheel scrolls the panel under the pointer, clicks focus and select, Shift+drag selects text; off keeps Alternate Scroll (default on)"),
    ("RUN_BLOCK_PAGER=cat|inherit", "Non-interactive pager for child steps (PAGER, GIT_PAGER, GH_PAGER, MANPAGER, ...; inherit/off keeps parent env)"),
    ("VISUAL / EDITOR", "External editor for e(dit), p(rompt), and m(eta) inside i(nfo) (keeps *.orig backups)"),
)
