### 🔎 [REVIEW] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

> - **Depends on:** `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`
> - **Note:** Added Bundle-Protocol v1 scope ingestion, [system] -> ===== Session ===== -> [user] bundle assembly, --bundle-plan --order/--tree, and Step 0 o(rder) live toggle

- Bump: `MINOR`
- Consume `Bundle-Protocol: 1` `"scope": "system" | "user"` fragment metadata, place the dynamic session header block under an explicit `===== Session =====` section between `[system]` and `[user]` in `<session>/0`, and add a model-delivery order view mode alongside the source-chain hierarchy tree across `src/bundle.py`, `src/bundle_parse.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/session_meta.py`, `src/agent.py`, `src/cli.py`, `src/ui_viewers.py`, `src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Protocol `scope` ingestion & `===== Session =====` placement in `<session>/0` (`src/bundle.py`, `src/bundle_parse.py`, `src/bundle_plan.py`, `src/session_meta.py`, `src/agent.py`)**:
    - Persist `"scope": "system" | "user"` on every `bundle_plan["parts"]` entry from `Bundle-Boundary` JSON markers (defaulting `inject_embedded_block_rule()` and `kind == "rule"` parts to `"system"`, `kind == "header"` `===== Session =====` to `"user"`, and unframed/legacy fallback parts without explicit `"scope"` to `"system"` for `rule` and root `AGENTS.md` `file` parts and `"user"` otherwise), and move `[system]`/`[user]` part partitioning (`classify_bundle_parts_for_api()`) into `src/bundle_plan.py` without hardcoded filename heuristics when `"scope"` is present.
    - Assemble `<session>/0` (and `0.raw`) in `format_start_bundle()` and `reconcile_bundle_plan()` strictly in `[system] -> [user]` delivery order: all `scope == "system"` parts first from token 0, followed by `===== Session =====` containing the dynamic session headers (`Session`, `Next-Block`, `Workdir`, optional `Sandbox`, `Date`, and exposed context headers as `kind == "header"`, `scope == "user"`), followed by remaining `scope == "user"` parts (`cmd`, `file`, `prompt`), so flat clipboard/text chat sessions share the exact same byte-identical `[system]` prefix as `split_bundle_for_api()` and `--bundle-plan --order`.
    - Update `_update_bundle_text_header()`, `refresh_bundle_plan_meta()`, `refresh_bundle_plan_after_edit()`, `_merge_bundle_and_meta_headers()`, `parse_bundle_header_items()`, and archived session inspection (`_read_archived_bundle_head()` and `inspect_archived_session()` in `src/session_meta.py`, avoiding the 4 KB leading-bytes assumption when `===== Session =====` sits below `[system]`) so reading and mutating session headers works cleanly both for `===== Session =====` below `[system]` and for legacy top-of-file session preambles.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/cli.py`, `src/ui_viewers.py`, `src/ui_pager.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` and `--tree` (default `--tree`, rejecting mutually exclusive `--order --tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`, syncing usage strings in `src/header.py`, `src/cli.py`, and `src/bundle_view.py`.
    - In `order` mode, render bundle parts in exact stitched prompt delivery order grouped under `[system]` (`scope == "system"` parts) and `[user]` (`scope == "user"` parts starting with `===== Session =====`), displaying each part's canonical part index without a `lines` column (`F126`).
    - In the `Step 0` card in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the source-chain hierarchy tree and the model-delivery order table, storing the active bundle view mode on `PanelState`, including it in the `ribbon_bundle_panels()` cache key, and synchronizing row/part selection (`#1..#N`), `_info_table_rows()`, `bundle_row_part()`, `_open_part_viewer()`, and `bundle_log_source()` (`Bundle` / `Part` tabs) in `src/ui_viewers.py`.
- Add unit tests in `tests/test_bundle.py`, `tests/test_bundle_parse.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_session_meta.py`, `tests/test_agent.py`, `tests/test_cli.py`, `tests/test_ui_viewers.py`, `tests/test_ui_ribbon.py`, `tests/test_ui_info.py`, and `tests/test_ui.py` covering `scope`-driven `<session>/0` `===== Session =====` placement, archived session header inspection after `===== Session =====` relocation, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling with synchronized `Part` log and viewer navigation in `Step 0`.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`), OS sandbox executor (`bwrap` / `sandbox-exec`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile settings in `src/config.py`), decoupling `src/ui_ribbon.py`, `src/ui_sections.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

---

### 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D4`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`, `src/ui_ribbon.py`, `src/ui_dialogue.py`):
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with one-key revert in `END STEP` / `Step #: Output` `a(ctions)` (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation in `START STEP` / `Step #: Input`: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from `todo-md` file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), detect when a step requires network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py`, and let the user grant one-step network or extra-folder access interactively in `START STEP` (`s(andbox)` in inline cards, or an `a(ctions)` choice / non-conflicting hotkey in the fullscreen `Step #: Input` card where `s` focuses `s(cript)`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission prompts, domain proxy filtering, and rollback semantics in `tests/test_runner.py`, `tests/test_safety.py`, and `tests/test_ui.py`.

---

### 🎯 [NEXT] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in `START STEP` (`src/ui.py`, `src/safety.py`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### 🎯 [NEXT] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint) linked via `prev_hash` in `src/runner.py`.
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`), a `run --verify <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### 🎯 [NEXT] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `src/runner.py` so session history forms an unambiguous DAG rather than relying solely on lexical step names.
- Align the parent-step DAG and time-travel model with the multi-card state ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) from `F126`:
  - Support two distinct branching points on the card ribbon: pre-execution branching from `Step #: Input` (`parent_step = k - 1`: re-generating, editing, or patching a proposed `Reasoning` + `Script` reply against the post-`k-1` workspace state) and post-execution branching from `Step #: Output` (`parent_step = k`: forking from a completed step `k`'s `Result`/`Output` by editing or adding a user `Prompt` in `p(rompt)` or reverting the workspace snapshot).
  - Define how branch lineage is inspected in `--list` / `--show` and navigated via `[`/`]` and `{`/`}` across the card ribbon in the TUI, and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.
