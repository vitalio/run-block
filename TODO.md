### 🔎 [REVIEW] F181: Muted gruvbox-style green theme

> - **Depends on:** `F180`
> - **Note:** ui.py titles, tags, findings, badges, and token grades resolve through theme roles; tests pin 16-color and TrueColor output

Implements decision 9 of `docs/adr/0004-two-card-tui-layout.md`.

Files and symbols: `src/ui_layout.py` (`THEME_PALETTE`, `theme_sgr`, `theme_paint`, `theme_row_highlight`, `_paint_card_header`, `render_card`, pills, footer, tab strip), `src/ui_sections.py` and `src/ui_markdown.py` color uses.

Acceptance criteria:
- Roles (TrueColor, with the existing 256 / 16-color fallbacks): `text #d5c4a1`, `muted #928374`, `accent #8ec07c`, `ok #a9b665`, `warn #d8a657`, `err #ea6962`, `sys #7daea3`, `usr #a9b665`, `pill #3c3836`, `row #32302f`, `footer #1d2021`, `border #504945`, `dark #282828`.
- The terminal background is never painted; surfaces use backgrounds only for pills, selected rows, and the footer; 16-color selection stays inverse video; `NO_COLOR` and non-TTY output stay plain.
- Focus, status, `sys` / `usr` badges, and findings use consistent roles; no saturated pure colors remain in `src/ui_*.py`.
- Tests assert palette roles and fallbacks; build and unit tests are green.

- Review (f218ec6 — changes requested):
  - Delivered & verified: `THEME_PALETTE` roles and fallbacks, role-resolved `src/ui_markdown.py`, `src/ui_pager.py` search styles, `src/ui_sections.py` rules, `border` frame role; build, `build.py --check`, and 444 unit tests pass; keep all of it.
  - To fix:
    1. `src/ui.py` `_TITLE_COLORS`, `_BORDER_COLOR`, `_ERROR_COLOR`, `_WARN_COLOR`, `_HIGHLIGHT_COLOR`, `_PROMPT_WARN_COLOR`, `_TAG_COLORS`, `_STATS_TOK_*_COLOR`, and `_block_colors` still use saturated SGR codes (`1;91`, `1;93`, `1;96`, `1;31`, ...); resolve them through theme roles (`accent`, `ok`, `warn`, `err`, `muted`) so no saturated pure colors remain in the TUI color code.
    2. Findings are inconsistent: `src/ui_info.py` `_format_safety_warning_lines` uses role `warn`, but `src/ui.py` safety/bundle warning headers (about lines 1296 and 2149, `_colorize_warning_lines`) use `_WARN_COLOR` (`1;31`, red); use the same role for all findings.
    3. `sys` / `usr` badges are inconsistent: `_color_scope_badge` uses roles `sys` / `usr`, while `_colorize_bundle_lines` tags (about lines 508 and 524) use `_BUNDLE_TAG_COLORS["system"]` (`1;36`) and `["user"]` (`1;34`); map them to the `sys` / `usr` roles.
    4. Add tests asserting that `src/ui.py` title, tag, finding, and badge colors follow the theme roles (including 16-color fallbacks) and that no saturated SGR literals remain.

---

### 🎯 [NEXT] F182: Update documentation and agent rules for the inspector laboratory

> - **Depends on:** `F181`, `F186`

Final consistency pass after the layout, editing, mouse, and theme tasks.

Files: `README.md` (`i(nfo)` section, hotkeys, `mouse` option, removed `card_min_cols`), `docs/adr/0004-two-card-tui-layout.md` (status and filename reference check), `agents/run.md` and `agents/run-api.md` only if they mention removed behavior, `--help` tables in `src/header.py`.

Acceptance criteria:
- No document mentions `Actions`, `Execute script`, `Paste from clipboard` in the fullscreen view, `card_min_cols`, the card ribbon window, or the built-in editor.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ⚪ [NEW] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`, `F168`

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md` and `agents/run-api.md`, which stays as the tool-mode rule for wrappers that bind an external agent to `run` over the `--json` contract), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D8`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec` in `src/sandbox.py`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_sandbox.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⚪ [NEW] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] F188: Remove internal paths and names from the full history

> - **Depends on:** `F187`

Problem: earlier commits (messages, diffs, tags, or author data) contain absolute home-directory paths and names of internal tools or hosts that must not be published.

Outcome: the full history of every ref and tag contains no absolute home-directory paths and no names of internal tools or hosts; remaining commit content is unchanged apart from neutral replacements, and release tags still point to equivalent commits. The rewritten history needs explicit owner approval before any force-push.

Acceptance criteria:
- `git log --all -p --format="%an %ae %cn %ce%n%B"` and `git for-each-ref --format="%(contents)"` show no absolute home-directory paths and no internal tool or host names.
- Tags match the rewritten commits and the build still verifies.

---

### ⚪ [NEW] B60: Restore the previous SIGTSTP handler across nested alt_screen_enter calls

src/ui_pager.py: `alt_screen_enter()` installs the suspend handler via `_install_suspend_handler()` and overwrites `_SCREEN_STATE["prev_tstp"]` without checking for an earlier save. A second enter without a matching `alt_screen_release()` would lose the original handler, so `_restore_suspend_handler()` would put back the view handler instead of the original. No current caller nests, so the impact is latent; a future nested fullscreen view would leave a stale handler after exit.

Files and symbols: `src/ui_pager.py` (`alt_screen_enter`, `alt_screen_release`, `_install_suspend_handler`, `_restore_suspend_handler`, `_SCREEN_STATE`), `tests/test_ui_pager.py`.

Acceptance criteria:
- A nested `alt_screen_enter` keeps the first saved SIGTSTP handler, and the matching releases restore the original handler only after the outermost release.
- A test covers two enters followed by two releases and asserts the original handler is back.
- Non-nested behavior is unchanged; build and unit tests are green.

- Bump: PATCH

---

### ⚪ [NEW] B61: Theme roles for runner progress line colors

Problem: `src/runner.py` progress lines hardcode SGR codes (`\x1b[90m` for progress, `\x1b[31m` for failures) instead of the theme roles from `THEME_PALETTE` in `src/ui_layout.py`.

Context: found while moving `src/ui.py` card colors to theme roles; the runner module is outside the `src/ui_*.py` scope of the muted green theme.

Impact: step progress lines keep basic 16-color codes on TrueColor terminals and can drift from the `muted` / `err` theme roles.
