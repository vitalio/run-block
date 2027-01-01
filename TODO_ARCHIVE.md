### ✅ [DONE] L12: Simplify the wording of the embedded execution rules

> - **Depends on:** `B66`
> - **Note:** 2027-01-01, Review passed: all-caps headings removed, long items split into short topic items, requirements and transport alignment kept, lines <= 80 chars, build/check/tests green; nit: 80-char line assertion now repeated in three rule tests

Problem: `agents/run.md` and `agents/run-api.md` use all-caps headings and
emphasis and long sentences with nested parentheses (for example, the
batching item mixes the script line limit, output tokens, step splitting,
and the parallel-call ban in one sentence); a tool-call client reported the
rules as hard to read.

Change: drop all-caps headings and emphasis in `agents/run.md` and
`agents/run-api.md`, and split long sentences and nested parentheses into
short separate items (for example, split the batching item into the script
line limit, the output token budget, step splitting, and the parallel-call
ban).

Invariants: every existing requirement is kept; the step-numbering scheme,
`--fix` / `fix_target` constraints, and the `[<session>] DONE` marker stay
aligned in both files, with only transport mechanics differing.

Acceptance criteria:
- No line in either rule file exceeds 80 characters (counted in characters,
  not bytes).
- Rule wording tests are updated to the new wording and pass:
  `tests/test_bundle_parse.py` (`test_embedded_rules_require_intent_in_reasoning`,
  `test_embedded_tool_rule_step_refs_and_declined_steps`,
  `test_embedded_block_rules_injection_dedup_and_tty_bare_start`) and
  `tests/test_cli.py` (`test_embedded_rules_files_exist`).
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### ✅ [DONE] B66: Drop unreachable approve-command reject fallbacks in confirm_execution

> - **Note:** 2026-12-31, Review passed: both reject paths pass the run_approve_cmd reason unchanged; fallback string gone from src/ and run; subTest covers note and exit-code reasons for initial and post-edit rejects; build check and 512 tests pass; released as PATCH

Problem: `run_approve_cmd()` in `src/safety.py` always returns a non-empty note for `reject` (`rejected: <note>` or `rejected by approve command (exit <rc>)`), so the `note or "rejected by RUN_BLOCK_APPROVE_CMD"` fallbacks in `confirm_execution()` (`src/ui_prompt.py`, initial check and post-edit callback) are dead code. Impact: two reason strings documented nowhere suggest a third default reason that never reaches the model.

Change: in `confirm_execution()` (`src/ui_prompt.py`), pass the reason returned by `run_approve_cmd()` unchanged on reject in both the initial check and the post-edit callback, without the `"rejected by RUN_BLOCK_APPROVE_CMD"` fallback.

Acceptance criteria:
- The string `rejected by RUN_BLOCK_APPROVE_CMD` no longer appears in `src/` or the built `run`.
- `tests/test_ui_prompt.py` covers both reject paths (initial check and post-edit) and asserts the model receives the approve-command reason (`rejected: <note>` or `rejected by approve command (exit <rc>)`).
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### ❌ [CANCELED] L13: Wrap the over-long fence rule line in the block rule

> - **Note:** 2026-12-31, Line 35 of agents/run.md is 80 characters; the 82 count was bytes (the em dash takes three bytes), so there is no wrapping defect

Problem: `agents/run.md` line 35 (CRITICAL item 2, the RUN_BLOCK/RUN_FIX glue sentence) is 82 columns, while the rule files are otherwise wrapped at 80. Impact: inconsistent wrapping in the embedded block rule; F200 guards only the tool rule. Found while reviewing L11; this line came before L11.

---

### ✅ [DONE] F200: Guard the tool-call rule wording with a test

> - **Depends on:** `L11`
> - **Note:** 2026-12-31, Review pass: domain test guards EMBEDDED_RULE_API Step refs and Declined steps items, absence of --done and last_step + 1, and the 80-column limit on the built rule; build check and 512 tests pass; tests-only change, no release

Problem: no test checks the `EMBEDDED_RULE_API` wording; only
`EMBEDDED_RULE_BASH` is guarded in `tests/test_bundle_parse.py`.

Acceptance criteria:
- A domain test checks that `EMBEDDED_RULE_API` has the "Step refs" and
  "Declined steps" items, does not mention `--done` or `last_step + 1`, and
  keeps every line within 80 columns.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] L11: Refine the tool-call rule for clients that allocate steps themselves

> - **Depends on:** `F198`, `F199`
> - **Note:** 2026-12-31, Review passed: API rule takes step refs from tool results, no step counting or --done, declined steps keyed on the F199 reason prefix, leftovers dropped; both rules state text contents and fix-slot counting matching _consecutive_failed_fixes; AGENTS.md lists invocation syntax; build and 511 tests pass

Observations from a tool-call client that delivers `agents/run-api.md` through `run --show --system --transport api_tool` and proposes steps via `run --propose --json`.

- Step numbering: in the tool transport the client never passes a step number (`--propose` allocates it), yet the rule teaches the model to track and increment numbers from `Next-Block`; possibly only the result ref and its use in `fix_target` matter.
- Leftovers from the manual mode, such as the mention of calling `--done`, may not fit the tool transport.
- The rule does not say what the tool result looks like when the operator rejects or cancels a step, so the model may not know how to proceed after it.

- Bump: PATCH

Agreed (step numbering): in `agents/run-api.md` the model no longer counts steps from `Next-Block`; it takes the step ref from the `[<session>/<step>]` header of each tool result and uses it only in `fix_target` (targeting the latest fix slot when chaining), normal steps leave `fix_target` unset because `--propose` allocates the number, and the fix-slot rules and the 2-attempt limit stay. `agents/run.md` keeps its numbering text because manual mode writes the ref into the block header; this is an accepted exception to updating both files together, since only how the model learns the number changes, not the numbering scheme.

Agreed (completion): in the "Session completion" item of `agents/run-api.md` the words "or call `--done`" are removed; the item keeps only "do not invoke the tool and end the final reply with the standalone `[<session>] DONE` line". `agents/run.md` is unchanged.

Agreed (declined steps): `agents/run-api.md` gains one item: a `[<session>/<step>] NOT RUN: <reason>` tool result means the operator did not run the step (default reasons `rejected` or `aborted by user`); it is neither an execution failure nor a reason for `fix_target`; the model never resends the declined script unchanged, takes a clear reason into account in the next step, and when the reason is unclear replies without a tool call and asks why the step was declined. `agents/run.md` is unchanged.

Acceptance criteria:
- `agents/run-api.md` reflects the three agreed items above; `git diff -- agents/run.md` is empty.
- The "Embedded execution rules" statement in `AGENTS.md` no longer contradicts the transport-specific differences above: the shared numbering scheme, `--fix` constraints, and the `[<session>] DONE` marker stay aligned in both files, while how the model learns the step ref, the `--done` wording, and the declined-step item may differ per transport.
- Tests that assert the embedded rule text are updated to the new wording.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

Refined (declined steps, agreed): the item covers only `NOT RUN` results whose reason starts with `rejected` or `aborted by user`; other `NOT RUN` results (such as a failed patch or `STOP --fix`) keep following the `fix_target` rules.

- Review (a5ba917 — changes requested):
  - Delivered & verified:
    - `agents/run-api.md` "Step refs" item replaces Next-Block counting; fix-slot chaining and the 2-attempt limit are kept.
    - "Session completion" no longer mentions `--done`; `git diff -- agents/run.md` is empty.
    - The `AGENTS.md` "Embedded execution rules" statement lists the allowed per-transport differences.
    - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass (509 tests).
  - To fix:
    1. `agents/run-api.md` "Declined steps": operator reasons passed through `--reject -m` reach the model as-is (`src/json_api.py` sets `note = reason or "rejected"`; `tests/test_json_api.py` `test_reject_proposed_then_not_proposed` expects `[s1/1] NOT RUN: too risky`), and `RUN_BLOCK_APPROVE_CMD` / `confirm_execution` notes in `src/ui_prompt.py` / `src/runner.py` can be custom too. These declined steps do not start with `rejected` or `aborted by user`, so the rule sends them to the `fix_target` rules, and the agreed "take a clear reason into account" case never applies. Acceptance: every operator-declined `NOT RUN` result the tool transport can produce (default reasons and custom reject notes) is identified as declined, and the failed-patch / `STOP --fix` exclusion still holds.
    2. `agents/run-api.md` "Session completion" still says "continuing sequentially from `<session>/<last_step + 1>`", which contradicts "never count steps yourself" in "Step refs". Acceptance: the API rule nowhere tells the model to compute a step number (`agents/run.md` stays unchanged).
    3. Tests: no test checks `EMBEDDED_RULE_API` wording (`tests/test_bundle_parse.py` checks only `EMBEDDED_RULE_BASH`). Acceptance: a domain test checks that the API rule has the step-refs and declined-steps items, does not mention `--done` or `last_step + 1`, and keeps lines within 80 columns.

- Decided (review item 1): an operator-declined step is identified by the
  `rejected` / `aborted by user` reason prefix, which F199 guarantees.
- Moved (review item 3): the `EMBEDDED_RULE_API` wording test is F200.

Agreed (cleanup, from a tool-call client review):
- Leftovers: in `agents/run-api.md` the numbering section heading becomes
  "Step refs & `fix_target`", the raw-script item forbids Markdown fences
  and heredoc wrappers without naming `RUN_BLOCK` / `RUN_FIX`, and the
  sentence about invoking `run <session>/<step>` or passing `-y` / `--yes`
  is dropped.
- `text` contents: in both rule files the `--fix` / `fix_target` item states
  that `text` holds the script of the targeted step or fix slot.
- Attempt counting: in both rule files the 2-attempt limit counts
  consecutive failed fix slots of the same base step; a successful slot
  resets the count, and aborted or interrupted slots do not count.
- The "Embedded execution rules" statement in `AGENTS.md` also lists the
  invocation syntax as a transport mechanic that may differ.
- Acceptance (replaces "`git diff -- agents/run.md` is empty"): in
  `agents/run.md` only the `text` and attempt-counting clarifications
  change; its numbering and session completion items stay unchanged.

---

### ✅ [DONE] F199: Mark operator-declined steps with a fixed reason prefix

> - **Note:** 2026-12-31, Review passed: rejected_reason() prefixes --reject -m and approve-command notes as 'rejected: <note>'; defaults and system NOT RUN reasons unchanged; tests and README synced; build and 511 tests pass

Problem: custom operator notes (`--reject -m`, a `RUN_BLOCK_APPROVE_CMD`
reject note, and an interactive `reject_msg`) reach the model verbatim in the
`[<session>/<step>] NOT RUN: <reason>` tool result, so the tool-call rule
cannot tell an operator-declined step from a system `NOT RUN` reason.

Acceptance criteria:
- The reason of every operator-declined step starts with `rejected` or
  `aborted by user`; a custom note follows the prefix as `rejected: <note>`.
- Default reasons (`rejected`, `aborted by user...`,
  `rejected by RUN_BLOCK_APPROVE_CMD`) stay unchanged.
- System `NOT RUN` reasons (parse errors, conflicts, empty script, session
  state, every `--fix` failure including `STOP --fix`) stay unchanged.
- Tests cover `--reject -m`, an approve-command reject note, and an
  interactive reject; `test_reject_proposed_then_not_proposed` is updated.
- `README.md` is synced where it describes these reasons.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### ✅ [DONE] F198: Leave the fullscreen view with Esc after a confirmation

> - **Depends on:** `L10`
> - **Note:** 2026-12-31, Review passed: top-level Esc in ribbon and plain views asks the shared Leave fullscreen view? confirmation, inner layers close first, Esc inside it stays, y/Enter leave; README, ADR 0004 items 2 and 6 updated; no TUI? text in src; build check and 509 tests pass

Outcome: in the fullscreen view `Esc` closes one layer at a time (expanded panel, cursor or part subview, search, `g` prompt, modal confirmation) and, at the top level with nothing left to close, asks the leave confirmation; confirming leaves exactly like `q` / `Ctrl+C` (back to the live inline card of the session head).

Agreed behavior:
- The leave confirmation text becomes `Leave fullscreen view?` and is shared by `Esc`, `q`, and `Ctrl+C`; no confirmation text contains the word `TUI`.
- Inside the leave confirmation `y` / `Enter` leave and `Esc` (and any other key) stays, so a double `Esc` never exits.
- `i` and EOF behavior is unchanged.

Affected: `LEAVE_CONFIRM` in `src/ui_sections.py`, the key loop in `src/ui_ribbon.py`, `tests/test_ui_layout.py`, `tests/test_ui_ribbon.py` (or the test module covering the loop), the `Esc` rows of the key table in `README.md`, and a revision note in `docs/adr/0004-two-card-tui-layout.md` (items 2 and 6).

Acceptance criteria:
- Tests cover: `Esc` with an expanded panel or open search only closes it; `Esc` at the top level shows `Leave fullscreen view?`; `Esc` inside that confirmation stays; `y` / `Enter` leave; `q` / `Ctrl+C` show the same text.
- `grep -rn "TUI?" src` finds no confirmation text.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### ✅ [DONE] L10: Allow Esc to ask before leaving the fullscreen view

> - **Depends on:** `F188`
> - **Note:** 2026-12-31, Review passed: AGENTS.md confirmation rule matches the agreed Esc behavior (close innermost layer, then the shared leave confirmation) and keeps i and EOF prompt-free; build check and 507 tests pass; README, ADR 0004, and code still describe the old Esc behavior until F198, which already covers them; no release (AGENTS.md is not a shipped deliverable)

Role: law.

Problem: the owner agreed that `Esc` at the top level of the fullscreen view asks for confirmation to leave it, but `AGENTS.md` (Confirmation rules) states that `Esc`, `i`, and EOF never prompt.

Evidence: `AGENTS.md` "Confirmation rules"; `docs/adr/0004-two-card-tui-layout.md` items 2 and 6 say `Esc` never leaves the view.

Proposed invariant (one sentence): in the fullscreen view `Esc` first closes the innermost open layer and, only when nothing is left to close, asks the same leave confirmation as `q` / `Ctrl+C`, while `i` and EOF still never prompt.

Acceptance criteria:
- The `AGENTS.md` confirmation rule no longer contradicts the agreed `Esc` behavior and keeps `i` and EOF prompt-free.

---

### ✅ [DONE] F188: Remove internal paths and names from the full history

> - **Depends on:** `F187`, `L9`
> - **Note:** 2026-12-31, Review passed: real username and SSH host alias removed from full history; owner confirmed the generic me user is the accepted placeholder; 221 annotated tags match VERSION and remote; origin uses github.com; build check and 507 tests pass; tree parity against the original history not verifiable after rewrite; no release (no shipped deliverable changed)

Problem: earlier commits (messages, diffs, tags, or author data) contain absolute home-directory paths and names of internal tools or hosts that must not be published.

Outcome: the full history of every ref and tag contains no absolute home-directory paths and no names of internal tools or hosts; remaining commit content is unchanged apart from neutral replacements, and release tags still point to equivalent commits. The rewritten history needs explicit owner approval before any force-push.

Acceptance criteria:
- `git log --all -p --format="%an %ae %cn %ce%n%B"` and `git for-each-ref --format="%(contents)"` show no absolute home-directory paths and no internal tool or host names.
- Tags match the rewritten commits and the build still verifies.

Agreed scope (paths): every absolute home-directory path form found in history is replaced with a neutral placeholder, including the real developer username, the generic example users, and the truncated macOS home-directory forms, across all commit messages, diffs, and tag messages. The current tree must stay clean as well, including archived task cards that quote such paths.
Author and committer identity stay unchanged.
Open: the list of internal tool and host names is not yet provided; it is kept outside the repository and the task stays unscoped until it is supplied.

Agreed scope (hosts): the personal SSH host alias used in remote URLs is replaced with a neutral host name everywhere in history; the literal alias is not quoted in this card. Old project names, public API hosts, example hosts, and loopback addresses are not part of the cleanup.

Additional acceptance criteria:
- The personal SSH host alias is replaced by the plain `github.com` host in every remote URL found in history, and the `origin` remote of the working repository uses the same neutral URL.
- The rewrite is prepared in a fresh clone; the working repository is untouched until the owner approves the result.
- For the rewritten HEAD and a sample of rewritten tags, the tree differs from the original only in lines touched by the replacements; the build check and the full test suite pass on them.
- Every rewritten release tag is annotated, points to the rewritten counterpart of its original commit, and matches `VERSION` at that commit.
- The tracked archived task cards in the current tree contain no home-directory paths or the personal host alias.
- The task changes no shipped deliverable, so it needs no version bump or release; the final summary states this.
- Recreating tags and force-pushing happen only after explicit owner approval in the working session; clearing hosting-side caches and forks is out of scope and is listed as a follow-up for the owner.

Agreed scope (names): the owner's list of internal tool names was checked against the full history, ref names, tag messages, and file names with a case-insensitive scan and produced no matches. The worker repeats that scan with the owner-supplied list kept outside the repository and confirms it stays empty after the rewrite.

Owner answer: no separate list of internal tool names exists, so the name scan is not repeated; the earlier scan of the full history found no matches.

- Review (917f7d4 — changes requested):
  - Delivered & verified:
    - The real developer username no longer appears in any commit message, diff, identity field, or tag message.
    - The personal SSH host alias is gone: the only SSH remote form in history is `git@github.com:`, and `origin` uses `git@github.com:vitalio/run-block.git`.
    - All 221 `v*` tags are annotated, match `VERSION` at their commits, and match the remote tag set. No `refs/original` or stash refs remain.
    - The current tree has no home-directory paths. `python3 build.py && python3 build.py --check` passes, and `python3 -m unittest discover -s tests` passes all 507 tests.
  - To fix:
    1. Some home-path forms were not replaced. Scanning `git log --all -p --format="%an %ae %cn %ce%n%B"` with `grep -oE '/(home|Users|root)/[A-Za-z0-9._-]+'` finds 85 hits for the generic `me` user under the Linux home root and 30 hits under the macOS home root. They are spread over 26 commits on `main` (`git log --all -G` with the same pattern), mainly in the following places:
       - `tests/test_safety.py` env-prefix fixtures (B45, F137, removed later in F187 work).
       - The kv-wrap `Workdir:` fixture in `tests/test_ui.py` (B28 and v0.22.9 era).
       - The F187 and B65 review cards in `TODO.md` and `TODO_ARCHIVE.md`.
       - The earlier scope text of this card.
       Replace every such form with a neutral placeholder across all commits, in the same way as the real username. Acceptance: the scan above prints nothing for every ref and tag.
    2. Do not quote these literal forms again in this card, in task notes, or in commit messages. Otherwise each new commit brings them back.
    3. Check the other acceptance criteria again on the new rewrite:
       - Tags are annotated, point to the rewritten commits, and match `VERSION`.
       - Tree-diff parity for HEAD and a sample of tags.
       - The build check and the full test suite pass.
       - `origin` uses the neutral URL.
       The second force-push needs explicit owner approval again.

- Owner decision (review follow-up): the generic `me` user under the Linux and macOS home roots is the accepted neutral placeholder and may remain in history; the changes-requested block above is withdrawn.

---

### ✅ [DONE] F196: Truncate step output from the inline card with an explicit marker for the model

> - **Note:** 2026-12-29, review passed: t(runcate) delivers head, gap marker, tail, closing notice via out.sent to clipboard, handoff, and JSON; 507 tests and build check pass

Problem: a step can produce output far larger than the operator wants to hand to the model, and today the only options are to send it whole or to edit it by hand. The model also cannot tell deliberate shortening from a failure.

Outcome: on the inline `END STEP` card the operator presses `t`, enters a size in bytes, and the model receives a shortened result that keeps the head and the tail of the output with an explicit marker stating the output was truncated on purpose by the operator.

Agreed behavior:
- Key `t` on the inline `END STEP` card, followed by a prompt for the size in bytes, in the unified prompt-line style. No modal confirmation (the action is non-destructive); `Esc`, `i`, and EOF never prompt.
- The byte budget is shared between head and tail (half each); cuts fall on line boundaries and never split a UTF-8 character.
- The full `<step>/out` stays untouched. The shortened text is stored as a separate step artifact (for example `<step>/out.sent`), and `meta.json` records a `truncated` flag with original, kept, and omitted sizes.
- The shortened text contains an explicit marker stating that the operator truncated the output intentionally, giving kept and omitted sizes, and telling the model not to treat the gap as a command failure.
- The same shortened text and marker reach every handoff channel: clipboard copy, `tool_result` payload, and the `--json` / `--json-out` result document. None of them contain ANSI escapes.
- Interrupted, failed, and aborted outcomes stay distinct and are unaffected.

Affected: `src/runner.py`, `src/ui.py`, `src/ui_prompt.py`, `src/ui_ribbon.py`, `src/json_api.py`, `src/session_meta.py`, `src/reply.py`, `README.md`, `agents/run.md`, `agents/run-api.md` (only if the in-session protocol changes), tests under `tests/`.

Acceptance criteria:
- Pressing `t` on the inline `END STEP` card prompts for a byte size and produces a shortened artifact; the full `<step>/out` is byte-identical to before.
- The shortened text keeps head and tail within the budget, splits no UTF-8 character, and includes the intentional-truncation marker.
- `meta.json` carries the `truncated` flag and the original, kept, and omitted sizes.
- Clipboard, `tool_result`, and `--json` / `--json-out` deliver the same shortened text; none contain ANSI escapes.
- Output smaller than the requested size is delivered unchanged with no marker.
- Unit tests cover the cut logic, the marker, the metadata, and each handoff channel; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

- Follow-up (owner request): besides the gap marker, the shortened text ends with a closing line after the tail stating that the output above was truncated on purpose by the operator, with the kept size.

---

### ✅ [DONE] B65: Stabilize wall-clock bounds in the linear-time scaling tests

> - **Note:** 2026-12-29, review passed: shared best-of-N timing helper replaces all single-shot bounds; helper fails on slow runs and aborts early on far-over-budget runs; tests only, no release

Problem: `test_cmdsub_compound_quote_barriers_and_deep_nested_arith_subshell_scaling` in `tests/test_shell_lex.py` asserts that planning finishes in under 50 ms of wall-clock time. On a loaded machine it measured about 56 ms once, and the next full run passed. Impact: the suite fails at random, without any code change, and blocks the guarded commit steps.

The same single-shot 50 ms pattern exists in two more places, and the literal `50.0` is repeated in each:
- `tests/test_shell_lex.py`: section "2. Linear-time scanning" of the test above (four `scan_script_risks` timings at depth 30 plus one `analyze_script` timing).
- `tests/test_shell_lex.py`: section "3. Linear-time scaling" on bare `((` nested expressions (three `scan_script_risks` timings).
- `tests/test_runner.py`: `test_clean_out_text_linear_time_on_long_single_line_output` (four `_clean_out_text` timings on a 600,000-character line, regression guard for B19).

Measured baseline (load average about 4 on 4 cores, 7 runs each): `analyze_script` min 13 ms, median 21 ms; every other timed call min 0.4-5.8 ms, max under 13 ms. Variance between runs reaches 2-4x, so a single sample against a near-baseline bound is inherently flaky.

Agreed approach: best-of-N timing against one generous budget.
- Add one shared timing helper and one budget constant to `tests/helpers.py`: the helper runs the timed callable 5 times, takes the minimum elapsed wall-clock time, and asserts it stays under a 250 ms budget, reporting the label and measured time on failure.
- Replace every single-shot timing assertion in the three places above with the shared helper; no timing literal remains in those tests.
- Keep the existing functional assertions (finding categories, cleaned text, empty findings) on the results.

Acceptance criteria:
- `grep -n "50.0" tests/test_shell_lex.py tests/test_runner.py` finds no timing bound; the repeat count and budget are defined only in `tests/helpers.py`.
- The three tests still fail on a deliberately reintroduced super-linear regression (for example, an exponential nesting walk or the quadratic `CR_LINE_RE` from B19), checked locally and not committed.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.
- No change to `src/`, `run`, or other shipped deliverables (tests only, no release needed).

- Agreed refinement: the helper exits early in both directions. The first run within budget passes at once. A single run slower than `TIMING_ABORT_FACTOR` budgets fails at once, so a real super-linear regression cannot stall the suite with repeated runs.

---

### ✅ [DONE] F195: Report the card phase of a running step to the caller

> - **Note:** 2026-12-29, review passed: phase events verified for step runs, reopen, and start --confirm; docs, help, and robustness tests in place

Problem: a caller that runs `run <ref>` on a terminal and waits for it cannot tell whether `run` is waiting for the operator at a card (START STEP, END STEP, reopen, START SESSION) or is executing the step. A tool bridge that marks its terminal tab as "waiting for you" or "running" therefore shows "waiting" for the whole step, and also briefly for cards that are auto-confirmed. Parsing the terminal output of `run` is fragile, since card rendering belongs to `run`.

Decision: `run` reports phase transitions as NDJSON lines on an inherited file descriptor named by `RUN_BLOCK_PHASE_FD=N`. A state file and a hook command were rejected (polling misses short phases; a hook spawns a process per transition and needs the hook allowlist).

Scope:
- Commands: `run <session>/<step>` (including `--fix` and `--json-out`), `run --reopen SESSION`, and `run --start --confirm`.
- Line format: one JSON object per transition, `{"schema": 1, "event": "phase", "phase": "<phase>", "card": "<card>", "ref": "<ref>"}`; `card` is present only for `waiting`.
- Phases: `waiting` (with `card`: `start`, `end`, `reopen`, or `session`), `running`, and `done` (explicit final event). The caller treats EOF without `done` as completion.
- `ref`: the step ref `<session>/<step>` for step runs (also at the reopen card of a step run); the session name for session-level cards (`--start --confirm`, `--reopen`).
- Waiting covers every place the card still needs operator input: modal confirmations, the prompt editor, and the `i(nfo)` view over a card stay inside the current `waiting` and emit no new event.
- Auto-confirmed cards (`auto_confirm_start`, `auto_confirm_reopen`, `auto_confirm_end_bytes`, `-y`, `--headless`) emit no `waiting`.
- Interruption: `Ctrl+C` or `SIGINT` while the step runs moves to `waiting` with `card: end`; cancellation at START STEP, the reopen card, or START SESSION emits `done`. No separate interrupted phase (the outcome stays in `--json-out`).
- Robustness: unset, invalid, closed, or broken descriptors (`EBADF`, `EPIPE`) never affect the step or the exit code; the first write error disables the channel silently. The descriptor is never inherited by the step child or hooks. The setting is read from the environment only (not `.run-block.json`, not `config.json`).
- Compatibility: no version marker; an older `run` writes nothing and the caller falls back to its current behavior.

Affected: `src/ui_prompt.py` (START STEP and END STEP decisions, modal and `i(nfo)` loops), `src/runner.py` (`decide_session_reopen()`, step spawn and interruption path), `src/cli.py` (`--start --confirm`, `--reopen`), `src/header.py` (`--help` environment table), `README.md` (environment table and `--json-out` handoff), `docs/adr/0005-json-runner-contract-and-api-client-extraction.md` (section 5 amendment), tests in `tests/test_runner.py`, `tests/test_ui_prompt.py`, `tests/test_start_confirm.py`, `tests/test_cli.py`.

Acceptance criteria:
- Tests cover the event sequence for: interactive START STEP -> running -> END STEP -> done; auto-confirmed START and END (no `waiting`); `Ctrl+C` during execution (`waiting` `end` after `running`); cancel at START STEP and at reopen (`done`); `--reopen` and `--start --confirm` with the session name as `ref`; modal confirmation and `i(nfo)` emitting no extra events.
- Tests show that an unset, invalid, or closed descriptor and a reader that closes early leave the outcome, exit code, and `<step>/out` unchanged, and that the step child does not inherit the descriptor.
- `RUN_BLOCK_PHASE_FD` is documented in `--help`, `README.md`, and ADR 0005.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

---

### ✅ [DONE] F194: Syntax-highlight scripts and bundle parts in the fullscreen log and part viewers

> - **Note:** 2026-12-29, Review passed: per-token shell highlighting verified (tests, build, README); display-only, no ANSI in artifacts

Problem: `highlight_raw_lines` in `src/ui_markdown.py` colors whole lines only (comment lines, status words, diffs); script text in the Input Log (`src/ui_sections.py`) and in bundle part views (`src/ui_viewers.py`) has no token-level highlighting.

Outcome: shell script lines are colored per token (comments, quoted strings, `$var` / `${var}` expansions, control keywords, operators and redirects) in the Input Log and the part viewer; bundle parts get the same treatment (script parts as shell, Markdown parts through the existing Markdown/raw path).

Design constraints (keep it simple):
- One small stdlib-only, regex-based, per-line highlighter next to `highlight_raw_lines` in `src/ui_markdown.py`; colors come from `_md_style` / theme roles, no new color tables or settings.
- No pygmentize or other external tool, no emulation of full Bash grammar; an unterminated quote simply colors to the end of the line. It is display-only and must not touch the risk-triage lexer in `src/shell_lex.py`.
- Displayed text is unchanged: stripping ANSI from the result yields the input lines exactly; search highlighting and wrapping in `src/ui_pager.py` keep working on the colored lines.
- No ANSI escapes reach `<step>/out`, clipboard copies, or `tool_result` payloads; no color when colors are disabled.

Acceptance criteria:
- Unit tests in `tests/test_ui_markdown.py` cover each token kind, ANSI-stripped identity, and the no-color path; a test in `tests/test_ui_viewers.py` or `tests/test_ui_sections.py` covers a bundle script part.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.
- `README.md` mentions the highlighting where the log views are described.
- Bump: MINOR

---

### ✅ [DONE] D16: Record the interrupted step outcome in the JSON runner contract ADR

> - **Note:** 2026-12-28, ADR 0005 records the interrupted outcome for headless --json and --json-out; card cancellation stays not-run / aborted

Problem: `docs/adr/0005-json-runner-contract-and-api-client-extraction.md`
describes the `--json-out` and headless `--json` result documents, but lists
only `not-run` / `aborted` for reject, abort, and `Ctrl+C` at the cards. Since
F193 a running step stopped by `SIGINT` yields the distinct outcome
`interrupted` (exit `130`) with the output captured so far, and this path of
the contract is missing from the ADR.

Acceptance criteria:
- ADR 0005 states that a running step stopped by `SIGINT` yields
  `outcome: "interrupted"` with the captured `output` in both the headless
  `--json` and the `--json-out` documents, distinct from `failed` and
  `aborted`.
- The ADR keeps card cancellation (`START STEP` or reopen) as `not-run` /
  `aborted` and does not contradict `AGENTS.md`, `README.md`, or `--help`.

---

### ✅ [DONE] L9: Record the step interruption invariant in AGENTS.md

> - **Depends on:** `F193`, `B64`
> - **Note:** 2026-12-28, Review passed: interruption invariant in AGENTS.md matches F193 (interrupted outcome, output kept, END STEP and JSON handoff); no contradicting statements; build check and 469 tests pass. No release: agent rules only

Problem: the JSON runner contract consumed by external frontends (outcome and
output from `--json-out`) gains an interruption path that must survive
refactors and is not inferable from code or help output. Evidence: today with
`--json-out` only `KeyboardInterrupt` is caught (`src/json_api.py`), and the
document records `aborted` without the execution result.

Proposed invariant (one sentence): interrupting a running step never loses the
output captured so far, `interrupted` stays a distinct outcome (neither
`failed` nor `aborted`), and the result of such a step reaches the handoff
(`END STEP` interactively, the document with `--json`); cancellation before
the step starts is not covered by it.

Acceptance criteria:
- `AGENTS.md` states the invariant consistently with F193 as implemented.
- No other `AGENTS.md` statement contradicts it.

---

### ✅ [DONE] B64: Move test classes placed after the __main__ guard

> - **Note:** 2026-12-28, Review passed: trailing test classes now above the __main__ guard, inspect stats test folded into TestInspectCmd; 469 tests pass. No release: test-only change

tests/test_runner.py (TestStepInterrupt), tests/test_session_meta.py (TestStepOutcomes) and tests/test_inspect_cmd.py (TestInterruptedStats) are defined after the `if __name__ == "__main__"` block, so they are skipped when a file is run directly. Move them above the guard; fold the inspect stats test into the existing suite class.

---

### ✅ [DONE] F193: Interrupt a running step on SIGINT without losing the captured output

> - **Note:** 2026-12-28, review passed: SIGINT ladder, interrupted outcome, JSON and END STEP behavior verified; build and 469 tests pass

Problem: a tool bridge stops a hung step by sending SIGINT only to the `run`
process of the step, not to the terminal process group. The step child is
spawned by `subprocess.Popen` in `_StepExecution` (`src/runner.py`) without its
own process group, so its processes get no signal. With `--json-out` only
`KeyboardInterrupt` is caught (`src/json_api.py`), and the document records
`aborted` without the execution result.

Required behavior:
- The step runs in its own process group. While the step runs, that group is
  the terminal foreground group (`tcsetpgrp`) when the child inherits the TTY,
  so steps reading the terminal do not get `SIGTTIN`; the terminal foreground
  is handed back to `run` after the step.
- On the first SIGINT during execution `run` sends SIGINT to the step group,
  then after the grace period SIGTERM, then after the same period SIGKILL. A
  second SIGINT skips the grace period.
- Grace period setting `interrupt_grace_ms` / `RUN_BLOCK_INTERRUPT_GRACE_MS`
  in `_SETTING_SPECS` (`src/config.py`): non-negative integer, one canonical
  default of 3000; `0` means SIGKILL immediately. It is not added to
  `PROJECT_SETTING_ALLOWLIST` (a project `.run-block.json` cannot set it).
- New step outcome `interrupted` (exit code 130) in `STEP_OUTCOMES`
  (`src/session_meta.py`), distinct from `failed` and `aborted`. It is recorded
  when `run` received SIGINT during execution or the step ended by SIGINT.
  Stats, `inspect_cmd.py`, `fix.py`, `ui_layout.py`, and `ui_ribbon.py` show it.
- `END STEP` shows the output captured so far and is confirmed as usual;
  `auto_confirm_end_bytes` never auto-confirms an interrupted step.
- `--json-out` and `--json` carry `outcome: "interrupted"` and the captured
  output (`step_result_doc` in `src/json_api.py`).
- SIGINT at `START STEP` or the reopen card cancels as Ctrl+C does today
  (`not-run`). SIGINT at `END STEP` confirms the handoff like Enter.
- `--help` (`src/header.py`) and `README.md` (options and settings tables)
  document the SIGINT behavior, the grace setting, and the process-group
  limitation (processes that call `setsid` leave the group).

Acceptance criteria:
- A step `sleep 300` run interactively with `--json-out` stops within the
  grace period after `kill -INT <run pid>`; no `sleep` process survives,
  `END STEP` shows, and the JSON has `outcome: "interrupted"` and the output.
- The same holds with `--headless --json`, without the card.
- A second SIGINT skips the grace period; `interrupt_grace_ms=0` kills at once.
- A step reading the inherited terminal still works interactively.
- Unit tests cover the outcome, the JSON documents, the END STEP auto-confirm
  exclusion, and the allowlist exclusion, using a small grace value.
- `python3 build.py && python3 build.py --check` and
  `python3 -m unittest discover -s tests` pass.

- Bump: MINOR

---

### ✅ [DONE] B63: Render prompt.md on NOT RUN and SYNTAX ERROR inline cards

> - **Note:** 2026-12-28, review passed: prompt section and stats shared via helper on NOT RUN/SYNTAX ERROR cards; tests and build check pass

Problem: only the END STEP inline card body (`_build_end_step_lines` in `src/ui.py`) renders the step Prompt section and counts `prompt.md` in its stats; NOT RUN and SYNTAX ERROR cards (built in `src/runner.py` with `extra_lines`, sourced from `<step>/error` and `<step>/out`) now let `p` edit `<step>/prompt.md` and send it with the copied output, but the card shows neither the prompt text nor its size. Impact: the operator cannot see what will be sent with the output without opening the editor or the fullscreen view.

Outcome: when `<step>/prompt.md` is non-empty, NOT RUN and SYNTAX ERROR inline cards include the prompt size in their `Stats:` line and show a `Prompt (<stats>):` section with a text preview after the detail lines, matching END STEP.

Affected: `build_box_body_lines` in `src/ui.py` (reuse a shared helper with `_build_end_step_lines` instead of duplicating the prompt rendering; `step_prompt_path` already resolves both `out` and `error`).

Acceptance criteria:
- NOT RUN and SYNTAX ERROR cards with a non-empty `prompt.md` show the Prompt section and count the prompt in `Stats:`.
- With an empty or missing `prompt.md`, both cards render exactly as before.
- After editing the prompt via `p`, the redrawn card shows the updated prompt text.
- `<step>/out` and clipboard copies stay free of ANSI escapes.
- Tests in `tests/test_ui.py` and `tests/test_ui_prompt.py` cover the cases above.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Bump: PATCH

---

### ✅ [DONE] B62: Make p edit the existing prompt on START SESSION and step cards instead of appending

> - **Note:** 2026-12-28, review passed: p edits the root user Prompt part in place and step result cards edit prompt.md; build, check and 455 tests pass

- Problem: on `START SESSION`, `NOT RUN`, and `SYNTAX ERROR` (inline cards and the fullscreen view) `p` opens an empty temporary file and appends the saved text — into the root `Prompt` part of `<session>/0` for `START SESSION`, into `<step>/out` for step cards — so the current prompt can never be edited and each press stacks more text.
- `START SESSION` (inline card and fullscreen `Step 0`): `p` opens the editor prefilled with the current text of the trailing root user `Prompt` part; the saved text replaces that part's content in `<session>/0` and `0.raw`; an empty save removes the part; an unchanged save writes nothing; the `0.orig` backup is still written once. Upstream (non-user) `Prompt` parts are neither edited nor shown in the editor.
- `END STEP`, `NOT RUN`, `SYNTAX ERROR` (inline, fullscreen, and the head card reopened after `run -i`): `p` always edits `<step>/prompt.md` (create, edit, remove on empty save); `<step>/out` is never modified; clipboard copy and model handoff on all these cards send `out` plus `prompt.md`.
- Keep the create/edit/remove-on-empty `prompt.md` logic in one function (currently duplicated in `edit_step_prompt` and `_edit_step_prompt_file`).
- Affected: `src/ui_prompt.py` (`_prompt_append_text`, `append_note_to_file`, `edit_step_prompt`, `offer_clipboard_copy`, `is_end_box` checks), `src/ui_artifacts.py` (`_prompt_artifact`), `src/ui_sections.py` (`_edit_step_prompt_file`), `src/bundle_parse.py` (read/replace of the root user `Prompt` part next to `inject_embedded_prompt`), `README.md` (`p` rows in Prompt Action Keys and the card table).
- Bump: PATCH

Acceptance criteria:
- After saving a prompt on `START SESSION`, pressing `p` again shows the same text; the edited text replaces the previous one instead of being appended (tests for boundary-framed and plain bundles).
- An empty save removes the user `Prompt` part; upstream parts stay unchanged.
- On `NOT RUN` and `SYNTAX ERROR`, `p` edits `prompt.md`, `out` stays byte-identical, and the copied payload includes `prompt.md`.
- `README.md` describes the new behavior.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] F192: Add full-frame mode for inline cards via card_frame setting

> - **Depends on:** `L8`, `D15`
> - **Note:** 2026-12-28, review passed: card_frame full/open verified, tests and build check pass

Problem: inline cards draw only top, left and bottom rules; some frontends need a fully enclosed card.
Outcome: a new setting `card_frame` (env `RUN_BLOCK_CARD_FRAME`, values `open` and `full`, default `open`) is registered in the settings table in `src/config.py` with env > user config > default precedence and is not accepted from the project `.run-block.json`. In `full` mode inline cards drawn in `src/ui.py` (and the matching info card in `src/ui_info.py`) get a complete frame on all four sides, with the right border placed using the terminal width at render time; no resize handling is added, and already printed cards are not redrawn. Plain `<step>/out`, clipboard copies and `tool_result` payloads stay unchanged and free of ANSI escapes. Invalid values fail explicitly like other enum settings.
Acceptance criteria:
- Default output of inline cards is byte-identical to the current output.
- With `RUN_BLOCK_CARD_FRAME=full`, every row of a card has equal display width and ends with the right border, including wide characters, colored rows, clamped bodies and prompt rows.
- The setting is listed in `README.md` configuration reference and covered by tests in `tests/test_config.py` and `tests/test_ui.py`.
- `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.
- Bump: MINOR

---

- ✅ [DONE] D15: Revise ADR 0004 inline card layout for the opt-in full-frame mode — *2026-12-28, ADR 0004 inline cards section keeps open-right default, records opt-in full-frame mode, still rejects resize watching* · depends: `L8`
- ✅ [DONE] L8: Allow a right border on inline cards in full-frame mode — *2026-12-28, review passed: AGENTS.md allows a right border in opt-in full-frame mode and keeps the no-resize-watching rule; no release (non-shipped file)*
- ✅ [DONE] B61: Theme roles for runner progress line colors — *2026-12-28, Review passed: progress lines use muted/err theme roles, plain without color, tests and build green* · depends: `F191`
- ✅ [DONE] B60: Restore the previous SIGTSTP handler across nested alt_screen_enter calls — *2026-12-28, review passed: nested enters keep the first saved handler, outermost release restores it, tests cover nesting and unmatched release*
- ✅ [DONE] L7: Remove the stale dialogue-choices statement from the fullscreen TUI invariant — *2026-12-28, Review pass: AGENTS.md has no dialogue mention; remaining Fullscreen TUI invariant unchanged; build check and 446 tests OK. No release: AGENTS.md is not a shipped deliverable*
- ✅ [DONE] F191: Switch the TUI theme palette from gruvbox-style green to a cool Nord-style palette — *2026-12-28, review passed: Nord palette values, docs and legibility test verified; 446 tests pass*
- ✅ [DONE] F182: Update documentation and embedded execution rules for the inspector laboratory — *2026-12-28, Review pass: README, ADR 0004, embedded rules, and --help tables contain no stale current-behavior mentions; build check and 445 tests pass. No release: no shipped files changed.* · depends: `F181`, `F186`
- ✅ [DONE] F181: Muted gruvbox-style green theme — *2026-12-28, review passed: ui.py colors resolve through theme roles; findings and sys/usr badges consistent; tests pin 16-color and TrueColor output; build and 445 tests green* · depends: `F180`
- ✅ [DONE] F180: Input: coalesce queued keys and add tmux-style mouse with a hit map — *2026-12-28, review passed: build, check and 441 tests green; hit map, coalescing, mouse setting, pointer-mode restore verified* · depends: `F179`
- ✅ [DONE] F186: Align README prompt tables with the unified prompt line — *2026-12-28, Review passed: conflict card and README prompt tables follow the unified prompt line; build and 429 tests pass*
- ✅ [DONE] F187: Remove absolute home-directory paths from tracked files — *2026-12-28, Review passed: no home paths in tracked files, build check and 429 tests pass*
- ✅ [DONE] F190: Remove unused clipboard_reply_error from src/reply.py — *2026-12-28, Review passed: clipboard_reply_error removed, parser coverage kept via extract_reply_block; build, --check and 429 tests green. Patch release cut.*
- ✅ [DONE] F179: Edit every artifact in the external editor and drop the built-in editor — *2026-12-27, Review pass: external-editor-only edits verified, built-in editor and E/Ctrl-E removed, reasoning sync covered by tests; build and 430 tests green* · depends: `F178`
- ✅ [DONE] F178: Script laboratory: findings in the margin and part details — *2026-12-27, review passed: margin severity markers and Part log details verified; build and 441 tests green; safety.py and shell_lex.py untouched* · depends: `F177`
- ✅ [DONE] F177: Bundle laboratory: sys/usr scope badges, summaries, and part details — *2026-12-27, review passed: scope badges, node summaries, delivery-ordered Order groups, and Part log details verified; build and 435 tests green; plain output unchanged* · depends: `F176`
- ✅ [DONE] F176: Single-card inspector layout with a tab strip and goto — *2026-12-27, review passed: single-card tab strip, goto, expand, config removal verified; build and 432 tests green* · depends: `F175`
- ✅ [DONE] F175: Remove the Actions dialogue, paste queue, and held alternate screen — *2026-12-27, Review passed: Actions dialogue, paste queue, held alternate screen removed; build, --check and 428 tests green; no stale references. Dead clipboard_reply_error tracked in F190.* · depends: `F174`
- ❌ [CANCELED] F189: Unused clipboard_reply_error after Actions dialogue removal — *2026-12-27, duplicate of F190*
- ✅ [DONE] L5: Review AGENTS.md: remove implementation details — *2026-12-27, Review passed: AGENTS.md reduced to invariants, rationale in ADR 0006, denylist rule removed; build, 443 tests, todo --check green. No release: AGENTS.md is not a shipped deliverable* · depends: `D14`
- ✅ [DONE] F174: Remove in-place fullscreen execution and live step state — *2026-12-27, review passed: fullscreen view never spawns steps; build, build --check, 443 tests, denylist grep clean* · depends: `D13`
- ✅ [DONE] D14: Record rationale of AGENTS.md invariants in one ADR — *2026-12-27, ADR 0006 records rationale for static risk triage vs sandbox, session lifecycle, and bundle transport headers; gaps marked not recorded*
- ✅ [DONE] B59: Test suite leaks RUN_BLOCK_* environment when run inside a step — *2026-12-27, Review passed: tests isolate RUN_BLOCK_\* and IN_RUN_BLOCK by prefix, restore after each test; 443 tests pass in a leaky step env and a clean env. No release: tests-only change.*
- ✅ [DONE] F185: Align interactive card prompts with the unified [Y/n] / [y/n] format — *2026-12-27, Review passed: unified [Y/n] / [y/n] prompts, Enter ignored on dangerous confirmations, tests and README aligned* · depends: `L6`
- ✅ [DONE] L6: Define the unified interactive prompt format in AGENTS.md — *2026-12-27, review passed: AGENTS.md states the unified prompt line invariant without contradictions; docs-only change, no release*
- ✅ [DONE] B58: Make n cancel the session start at the START SESSION card with --confirm — *2026-12-27, review passed: n/no/q cancel with --confirm, prompt uses [Y/n] convention; tests green in a clean env*
- ✅ [DONE] B57: Make the compound parity test independent of the bash version — *2026-12-25, Review pass: wrapper ${V:-$(...)} is valid in every bash; 440 tests and build check pass locally on bash 5.2.21. Runner CI not reachable offline; verified by the tag push.* · depends: `F184`
- ✅ [DONE] F184: Run CI on ubuntu-latest only — *2026-12-25, review passed: ci.yml has no macos runner, release job keeps needs: test and tag condition, docs make no macOS CI claim; build check and 440 tests pass; no release since only CI config changed*
- ✅ [DONE] F183: Add run --reopen to continue a completed session before proposing — *2026-12-25, reviewed: reopen shares one decision with step runs, archive preserved on decline and session_completed, tests/build/denylist green*
- ✅ [DONE] D13: Design fullscreen i(nfo) as a read-only inspector with a muted gruvbox-style green theme — *2026-12-24, Design agreed; see revised ADR 0004 and tasks F174..F182*
- ❌ [CANCELED] F169: Review handoff=tool: Paste from clipboard still probes clipboard utilities — *2026-12-24, Superseded by D13: the Paste from clipboard dialogue choice is removed with the Actions dialogue* · depends: `D13`
- ✅ [DONE] F173: Publish with a history free of internal references — *2026-12-24, History rewritten with tags preserved: denylist scans of all commits, diffs, and tags are clean; authors unified; tests and todo --check pass. Old history kept in a local mirror backup; not pushed.* · depends: `B56`
- ✅ [DONE] B56: Remove internal tool and company references from the tree; keep run-block abstract — *2026-12-24, Reviewed: denylist scan of tracked files is clean, ADR neutralized, AGENTS.md rule and verification added; todo --check, build --check and 441 tests pass. Note: older commit message 33c7839 still names a tool (history rewrite not done).*
- ✅ [DONE] F170: Cancel a session start from the START SESSION card (--start --confirm) — *2026-12-24, Reviewed: README and AGENTS.md updated, embedded rules untouched, build and 441 tests green* · depends: `F171`, `F172`
- ✅ [DONE] F172: Add run --start --confirm: confirmation at START SESSION card and cancelled start result — *2026-12-24, Review passed: tests green, build check ok, cancel path/json/help verified* · depends: `F171`
- ✅ [DONE] F171: Mark a session as cancelled: cancelled marker, --list/--clean handling, step refusal — *2026-12-24, Review passed: marker, list/JSON, step refusal verified; build, 434 tests, todo --check OK*
- ✅ [DONE] B55: Handle leading and attached redirections in the cd target — *2026-12-24, Reviewed: redirections stripped via unquoted-position regex; acceptance cases covered; build and 432 tests pass*
- ✅ [DONE] F167: Add auto_confirm_hold_file: a file that suspends every auto-confirm — *2026-12-24, Reviewed: all four decisions honor the hold file at decision time; tests, build check pass* · depends: `F166`
- ✅ [DONE] F166: Add auto_confirm_reopen setting to skip the Reopen session question — *2026-12-24, Review passed: setting wired in config/runner/help/README, tests and build check pass* · depends: `F164`
- ✅ [DONE] F164: Add handoff=tool setting: model-oriented card labels without clipboard use — *2026-12-24, Reviewed: handoff=tool setting verified; labels switch, no clipboard lookup/spawn, default unchanged, build and 429 tests pass* · depends: `F165`
- ✅ [DONE] F165: Add run --start --json-out PATH: render START SESSION card and write the start document — *2026-12-24, Reviewed: --start --json-out renders card then writes start doc/error envelope atomically, also on declined card; tests, build check pass* · depends: `B54`
- ✅ [DONE] B54: Strip shell redirections from the cd target in BLOCK PLAN and START STEP Workdir line — *2026-12-24, Review passed: redirections stripped from cd target; build, check and 424 tests pass*
- ✅ [DONE] F168: Add output and prompt fields to the step JSON result — *2026-12-24, Review passed: output/prompt fields verified, tool_result unchanged, build and 424 tests pass*
- ✅ [DONE] F163: Refresh ADR 0005 wording after profile shim removal — *2026-12-24, review passed: ADR 0005 section 7 refreshed, no stale MAJOR/deprecation claims; build check and 422 tests pass*
- ✅ [DONE] F160: Auto-append conflicting step when reopening a session — *2026-12-24, Review passed: auto_append setting appends conflicting step without prompt; tests, build check pass* · depends: `F159`
- ✅ [DONE] F159: Add auto-confirm settings for START STEP and END STEP cards — *2026-12-24, Review passed: settings, exclusions, min() rule and json-out budget covered; build and 420 tests pass* · depends: `F158`, `F161`, `F162`
- ✅ [DONE] F162: Limit git-history to mutating stash/notes subcommands — *2026-12-24, Review passed: read-only stash/notes forms no longer flagged, mutating forms (incl. git -C) still flagged; build and tests pass*
- ✅ [DONE] F158: Make the large-output warning threshold a byte setting — *2026-12-24, Review passed: setting, allowlist, label and tests verified; build and 415 tests pass*
- ✅ [DONE] F154: Drop the deprecated -P/--profile error handling and legacy profile config warning — *2026-12-24, Review passed: shims removed from src/cli.py and src/config.py, README and AGENTS.md updated, unknown-option test added, build check and 413 tests pass* · depends: `F153`
- ✅ [DONE] F161: Require explicit confirmation for Git history-changing commands — *2026-12-24, Review passed: git-history category, tests, build and 414 tests green* · depends: `F143`, `B52`
- ✅ [DONE] B52: Summary drops operations after a leading set/echo/printf in a chained line — *2026-12-24, Review passed: clauses after leading set/echo/printf are classified; tests, build and check pass*
- ✅ [DONE] B53: Roll the version back to the 0.x line — *2026-12-24, Pass: VERSION, src/header.py placeholder and built run agree on 0.62.0; no 1.x strings; build --check and 412 tests pass. Note: local/remote v1.0.0 and v1.0.1 tags still exist (owner-approved deletion not performed)*
- ✅ [DONE] F143: Compress _scan_shell() and summarize_script_actions() heuristics — *2026-12-24, Review pass: net -301 lines (3085 -> 2784), helper removed, build and 412 tests pass; F162 recorded for pre-existing summary gap* · depends: `F141`
- ✅ [DONE] F156: Execute proposed fix steps and write --json-out for --fix — *2026-12-24, Review passed: build check and 411 tests OK; --fix runs proposed fix steps with --json, --json-out, --expect-sha256* · depends: `F155`
- ✅ [DONE] F155: Document the proposed step outcome in AGENTS.md and show it in step cards — *2026-12-24, Review passed: AGENTS.md lists proposed outcome, format_step_status labels it, START STEP reasoning test added; build and 408 tests OK*
- ✅ [DONE] F157: Remove stale chat.json fixtures from archive tests — *2026-12-24, Verified: chat.json fixtures and unused meter limit removed, build check and 407 tests pass*
- ❌ [CANCELED] B51: Document the proposed step outcome in AGENTS.md — *2026-12-24, Duplicate of F155*
- ✅ [DONE] F153: Update README, AGENTS.md, and embedded rules for the JSON runner contract — *2026-12-24, Review passed: README/AGENTS.md document the JSON runner contract; stale API-agent references removed; build and 407 tests pass* · depends: `F152`
- ✅ [DONE] F152: Remove model profile settings, deprecate -P/--profile, and finalize secret scrubbing — *2026-12-24, Review passed: profile settings removed, -P exits 2, legacy keys warned, scrubbing verified in all modes, help rows restored; 407 tests pass* · depends: `F151`
- ✅ [DONE] F151: Remove the built-in LLM API client and decouple the UI and CLI from src/agent.py — *2026-12-24, review passed: agent.py and chat.json coupling removed, build check and 408 tests pass; stale chat.json test fixtures recorded as follow-up* · depends: `F149`, `F150`
- ✅ [DONE] F150: Add run --show --system --transport api_tool for the tool-protocol rule — *2026-12-24, Verified: tool-protocol swap, default, archived and --transport validation covered; build and 426 tests pass* · depends: `F144`
- ✅ [DONE] F149: Add --json step execution, --json-out, --expect-sha256, and executed-script hashes — *2026-12-24, Reviewed: all acceptance criteria met incl. edited-script json-out test; build and 426 tests pass* · depends: `F148`
- ✅ [DONE] F148: Add run --propose, --reject, reasoning flags, and script hashes — *2026-12-24, review passed: propose/reject/reasoning verified, 415 tests and build check pass* · depends: `F144`
- ✅ [DONE] F144: Add common --json envelope, session --json commands, --no-archive, and ext/ artifacts for external brokers — *2026-12-24, Review passed: envelope, session --json commands, --no-archive, --report-file and ext/ round trip verified; build and 403 tests pass* · depends: `B50`
- ✅ [DONE] B50: Parse only the cd target before compound operators in _classify_shell_stmt — *2026-12-24, review passed: cd target split from tail, tests and build check pass* · depends: `F147`
- ✅ [DONE] F147: Add e(dit) to END STEP, NOT RUN, SYNTAX ERROR and other inline cards — *2026-12-24, Review passed: e(dit) offered on END STEP/NOT RUN/SYNTAX ERROR cards when artifact exists, reuses _edit_inline, tests/docs/ADR updated; build and 394 tests pass* · depends: `F146`
- ✅ [DONE] F146: Add e(dit) to START SESSION and START STEP inline cards — *2026-12-24, Reviewed: inline e(dit) on START STEP and START SESSION verified; build and 392 tests pass* · depends: `F145`
- ✅ [DONE] D9: Design machine-readable --json runner contract and extract built-in LLM API client — *2026-12-24* · depends: `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F141`, `F139 -> F140`, `F142`
- ✅ [DONE] F145: Require brief run-block intent in model reasoning (embedded rules) — *2026-12-24, Review passed: both embedded rules carry the intent-in-reasoning requirement, covered by a unit test; build check and 386 tests pass*
- ✅ [DONE] B49: Reject inapplicable execution flags on read-only inspection commands — *2026-12-24, Verified: inspection commands reject -y/--yes/--headless/--sandbox forms before/after target; headless passed explicitly; tests pass*
- ✅ [DONE] B48: Reject unknown options in run --retry and run --fix — *2026-12-24, Review passed: dash-prefixed tokens rejected for --retry and --fix before lookup/stdin read; regression tests cover -x, --bogus, --, -; build check and 383 tests pass*
- ✅ [DONE] B47: Reject unknown options and duplicate scope/artifact flags in run --show — *2026-12-24, verified 147e27d: unknown dash-prefixed options and duplicate --script/--out/--system/--user flags in run --show exit 1 with the --show usage error; regression tests, build.py --check, install parity, and 382 unit tests pass*
- ✅ [DONE] F140: Expand inline cards to full terminal width by default with optional MAX_CARD_COLS cap — *2026-12-24, verified: a792de1 full-width inline cards and 96d91b9 README.md/ADR 0004 sync pass build check and 381 tests; two non-blocking test style notes left as-is* · depends: `F139`
- ✅ [DONE] F141: Simplify shell_lex.py and fail-closed python -c risk scanning — *2026-12-24, Verified remote-exec -c revert, AGENTS.md advisory boundaries, valid Bash 3.2 fail-closed fixtures (51/51 pass bash -n), negative echo/grep checks, build check, and 380 passing tests* · depends: `F136`
- ✅ [DONE] F142: Add --system and --user bundle split output to run --show — *2026-12-24, verified: split_bundle_by_scope() extracted to src/bundle_plan.py with default Bash-rule preservation and no EMBEDDED_RULE_API ref, split_bundle_for_api() delegates cleanly, run --show [<session>[/0]] --system|--user outputs raw scope text for active/archived sessions with help and README docs, build check and 380 tests pass (892d72b)*
- ✅ [DONE] F136: Extract compact shell lexer and simplify static python -c risk scanning — *2026-12-23, Verified 375f8ea (Bash 3.2 case syntax test fix); 378 tests, build --check, and install.sh pass* · depends: `B38`, `F135 -> F137 -> B44 -> B45 -> F139`
- ❌ [CANCELED] B46: Scan Python AST risks on env-prefixed and env-wrapped python -c commands — *2026-12-23, Folded into F136 under simplified direct-AST + fail-closed RISK_RULES static scanner boundary* · depends: `F136`
- ❌ [CANCELED] F138: Instrument unredirected linear compound bodies for step progress markers — *2026-12-23, Keep progress marker injection strictly at top-level depth 0; injecting printf inside compound bodies is fragile across exit codes, pipelines, and redirections* · depends: `F136 -> B46`
- ✅ [DONE] F139: Raise inline Stats yellow-to-red token color threshold from 30k to 50k — *2026-12-22, Verified 50k yellow-to-red inline Stats token color threshold (_STATS_TOK_MID_MAX = 50_000), preserved LARGE_OUTPUT_WARN_BYTES, Parts, bright=True, and NO_COLOR/non-TTY invariants, and passed 372 unit tests and build check.* · depends: `F135`, `F137 -> B44 -> B45`
- ✅ [DONE] B45: Show executed command first in Script summaries for inline env assignments and env wrappers — *2026-12-22, verified quote-aware leading env/wrapper splitting, unquoted parameter expansions, numeric/named FD redirection guards, \*_CWD continuations/unsets, env -u identifier validation, core-command summary tags, and 372 passing unit tests* · depends: `F137 -> B44`
- ✅ [DONE] B44: Fix NOT RUN clipboard handoff, multiline box wrapping, and --fix backslash-anchor diagnostics — *2026-12-22, verified a3f30c1: single-card NOT RUN clipboard handoff with optional r(epair) in cmd_fix and resolvable-session cmd_run_reply split_err routing, embedded newline splitting across inline box rendering and line-by-line anchor previews, and --fix backslash-collapse guard with raw-string hints* · depends: `F137`
- ✅ [DONE] F137: Extract secret scanning, OS sandbox builder, and --fix AST validator from safety.py — *2026-12-22, verified b6a17f1: secret scanning, scrub_child_env, and OS sandbox builder extracted into src/sandbox.py; --fix AST validation and SAFE_FIX_BUILTINS moved into src/fix.py; 366 tests pass* · depends: `B38`, `F135`
- ✅ [DONE] F135: Color-grade bold token counts in inline card Stats rows — *2026-12-22, Verified inline card Stats: bold color-graded token spans across thresholds and wraps, removal of whole-row large-output bolding, bright=True invariance, and unit test coverage* · depends: `F131`, `B40`, `B41`, `B42 -> B43`
- ✅ [DONE] B43: Clamp non-interactive NOT RUN and SYNTAX ERROR card headers to card width — *2026-12-22, Verified non-interactive NOT RUN and SYNTAX ERROR inline card header clamping via card_cols() max_width and TestRunner path/height parity regression tests.* · depends: `B42`
- ✅ [DONE] B42: Close urllib.error.HTTPError in fetch_remote_script on --update HTTP failures — *2026-12-22, Verified lazy urllib.error import, HTTPError stream closure in fetch_remote_script(), and offline HTTP 4xx/5xx ResourceWarning regression tests in TestCli.*
- ✅ [DONE] B41: Fix macOS CI test failures (TMPDIR paths, Bash 3.2 cmdsub comments) and HTTPError cleanup — *2026-12-22, Verified macOS symlinked/long TMPDIR path bounding, START SESSION card clamping and KV continuation alignment, Bash 3.2 cmdsub comment compatibility, and HTTPError cleanup*
- ✅ [DONE] B40: Preserve vertical tree continuation bars across wrapped multi-line rows — *2026-12-21, Verified vertical tree continuation bars and dim SGR styling across wrapped operation, box, and bundle table rows* · depends: `B39`
- ✅ [DONE] B39: Disambiguate unnumbered function-body operations in START STEP preview numbering — *2026-12-21, Verified operation_items step/child classification, non-tree function-body rendering and directory grouping across START STEP and i(nfo), and unit test coverage (330224c)* · depends: `B38`
- ✅ [DONE] B38: Skip shell function bodies and compound blocks in progress instrumentation — *2026-12-21, Verified array-literal compound depth tracking, double-quoted cmdsub case/backtick/comment lexing, += and multi-assign sh_vars resolution, post-run _pre_text filtering, and dead-symbol cleanup (4b48595)*
- ✅ [DONE] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info — *2026-12-20, verified: scope-ordered <session>/0 assembly with ===== Session ===== anchoring, clean-bundle streaming and headerless body decoy guards, --bundle-plan --order/--tree CLI, and Step 0 o(rder) live toggle with synchronized Part log and viewer navigation* · depends: `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`
- ✅ [DONE] B36: Normalize inline progress command width, whitespace, and multiline span suffix — *2026-12-18, 7c1a8ff: verified inline progress whitespace collapsing, strict _hr_width display-width bounds, and multiline (... lines) truncation suffix* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion — *2026-12-18, Verified session archiving in --clean/--purge, auto_archive on completion and fullscreen TUI exit, in-memory --list [--archive] and --sandbox inspection, and transparent archive restoration (9b41248)* · depends: `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files — *2026-12-18, Verified safe_repr short=True override, postponed annotations in src/header.py and tests, in-process CLI and build.py checks, unused import cleanup, and 27 mirrored test modules (320 tests passing)* · depends: `B27 -> B31 -> B32 -> B37 -> B35`
- ✅ [DONE] B34: Mark generated single-file run executable as -diff in .gitattributes — *2026-12-18, 2243d22: verified .gitattributes run -diff rule and isolated git diff/log/show unit tests* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33`
- ✅ [DONE] B35: Split src/reply.py and tests/test_reply.py into modular block parser and reply dispatch layers — *2026-12-18, 2924d69: verified AST split of src/reply_parse.py and src/reply.py with mirrored test_reply_parse.py and test_reply.py suites* · depends: `B27 -> B31 -> B32 -> B37`
- ✅ [DONE] B37: Preserve unfenced --fix target in normalize_api_tool_script and strip indented bullet prefixes in inline headers — *2026-12-18, 55e5ba5: verified unfenced --fix target preservation in normalize_api_tool_script and indented list-marker stripping in inline headers* · depends: `B27 -> B31 -> B32`
- ✅ [DONE] B32: Remove dead legacy symbols, redundant globals() lookups, duplicate redraw code, and non-English literals across src/ and tests/ — *2026-12-17, Verified dead symbol removal, direct function calls without globals(), redraw deduplication, API part classification reuse, and English-only literals* · depends: `B27 -> B31`
- ✅ [DONE] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and embedded run rule/doc sync — *2026-12-17, Verified SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, retry out.ansi cleanup, Python 3.9 --fix EOL hint, and embedded rule/doc sync* · depends: `B27`
- ✅ [DONE] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples — *2026-12-17, verified: two-pass end-of-reply inline block fallback, Pass 1 column-0/DONE precedence, and removal of prose/shell quote lexer*
- ❌ [CANCELED] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step) — *2026-12-16, Superseded by standalone external terminal LLM agent client driving run over D9 --json contract* · depends: `F93`, `F101 -> F102 -> B20`, `L1 -> F104`, `B17`, `F128`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F134: Color-grade bold token counts in inline Stats rows, add fullscreen panel padding, and adopt muted green TUI palette — *2026-12-16, Superseded by standalone external fullscreen TUI client; built-in i(nfo) stays frozen as lightweight inspector* · depends: `F126`, `F131`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F134`, `B27 -> B31 -> B32 -> B33 -> F134`
- ❌ [CANCELED] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats — *2026-12-16, Superseded by standalone external LLM agent and fullscreen TUI clients over D9 --json contract* · depends: `F103`, `F126 -> F127`
- ❌ [CANCELED] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F127`
- ❌ [CANCELED] D12: Design mc-style fullscreen session catalog and session browser — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F127`, `F123`, `F129`
- ❌ [CANCELED] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27 -> B24`
- ❌ [CANCELED] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27`
- ❌ [CANCELED] B23: Replace remaining non-English text and language tags in code, tests, and archive — *2026-12-15, Consolidated into B32*
- ✅ [DONE] F131: Bold Stats line in inline END STEP cards when output exceeds 100k chars — *2026-12-15, verified: LARGE_OUTPUT_WARN_BYTES in src/ui.py, bold Stats row on END STEP output > 100k bytes, and unit tests in tests/test_ui.py* · depends: `B28`
- ✅ [DONE] B28: Wrap inline card status lines to card width before closing bottom border — *2026-12-15, Verified inline card closing status wrapping to card_cols(term_cols) - 2 via _format_closing_status across offer_clipboard_copy, confirm_execution, and prompt_yes_no_box with terminal grid simulation tests.* · depends: `F130 -> F126 -> B29`, `B30`
- ✅ [DONE] B29: Match wrapped 70-column Workdir lines and normalize macOS /private/var symlinks in UI tests — *2026-12-15, verified wrapped Workdir KV SGR continuation, full cwd comparison, and absolute-only symlink resolution in _shorten_home_path* · depends: `F130 -> F126`
- ✅ [DONE] B30: Fail fast on empty piped stdin in cmd_start_session without creating a session — *2026-12-15, Verified: cmd_start rejects empty piped stdin before start_session while preserving TTY rule-only sessions and explicit stdin_text callers*
- ✅ [DONE] F126: Redesign fullscreen TUI into multi-card state ribbon with f/F panel zoom, modal bottom bar, and persistent fullscreen lifecycle — *2026-12-15, verified multi-card ribbon fullscreen TUI, all 12 remediation items, and 309 unit tests* · depends: `F125 -> F128 -> F130`
- ✅ [DONE] F132: Add Bundle-Pre-Run shell prologue hook and Bundle-Post-Run output filter hook for sessions and steps — *2026-12-15, verified: Bundle-Pre-Run shell prologue hook and Bundle-Post-Run fail-closed output filter hook for sessions and steps*
- ❌ [CANCELED] B25: Normalize macOS /private/var symlink in Top Bar home-shortening test — *2026-12-14, Merged into B29*
- ❌ [CANCELED] F133: Remove legacy START SESSION pager paths left after the card ribbon — *2026-12-12, folded into F126 review remediation*
- ✅ [DONE] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support — *2026-12-12, Verified live SSE streaming with on_thinking, cache-aware prompt context token accounting, Vertex /openapi resolution, and profile headers/auth_header* · depends: `F102`, `F118 -> F125`
- ✅ [DONE] F130: Limit inline cards to 70 columns with open-right 48-col borders and no inline resize redraw — *2026-12-12, Verified 70-col inline card cap, open-right 48-col rules, no right borders, and no inline SIGWINCH resize redraw* · depends: `F128`
- ✅ [DONE] F128: Unify 80-col inline cards, add 3-tab terminal log with line wrapping, separate progress/toast/modal channels, and replace model --done with [<session>] DONE marker — *2026-12-05, verified 80-col unified cards, 3-tab Term/Part/Raw logs with Step 0 Bundle/Part, content-aware panel rows, separated progress/toast/modal channels, and [<session>] DONE completion report* · depends: `F125`
- ✅ [DONE] F125: Redesign fullscreen TUI into fixed Input/Output split columns with Top Bar, Context/Step stats, 100KB output guard, and exit confirmation — *2026-12-03, verified 2-card fullscreen TUI, Top Bar + Context Meter, out.ansi colors, 100KB output guard, and exit/interrupt confirmations* · depends: `F118`
- ✅ [DONE] F118: Add in-place fullscreen script execution with live Script Output parts and Log streaming — *2026-12-02, verified in a648e7f: in-place fullscreen execution via _StepExecution(live=True), live Actions status/Interrupt, Script Output operation timings, Log tail streaming, and END STEP transition* · depends: `F124`
- ✅ [DONE] F124: Add quest-dialogue Actions menu, compact START STEP prompt cleanup, in-TUI clipboard copy/paste with session check, and run -i — *2026-12-02, verified: Actions step dialogue (START STEP decisions, END STEP copy/paste/prompt/--done) with diagnostics, strict clipboard session validation and queued paste runs, compact START STEP prompt, and run -i* · depends: `F122`
- ✅ [DONE] F122: Add multi-mode Log panel (part view, raw input/output, model request/response with reply.raw) and Script+Log split fullscreen — *2026-12-02, verified: multi-mode Log panel (Input/Output/Request/Response/Thinking + Script part preview), Script+Log split fullscreen with l/Esc round-trip, and verbatim <step>/reply.raw persistence* · depends: `F121`
- ✅ [DONE] F121: Restructure step view into 6 fixed-height horizontal panels with 50/50 Headers and Script (Input | Output) splits — *2026-12-02, verified: 6 focusable fixed-height horizontal panels, 50/50 Headers and Script (Input | Output) splits, fullscreen toggles, and synchronized part cursor* · depends: `F120`
- ✅ [DONE] F120: Restore native mouse selection (?1007h wheel scroll), []{} history keys, Prompt-only inline editor, and clean part table columns — *2026-12-02, Verified in d997437: native mouse selection with ?1007h wheel scroll, []{}b-only history keys, Prompt-only inline editor, and LINES/CHARS/~TOKENS part tables without operation totals*
- ❌ [CANCELED] B22: Remove unused subprocess import from tests/test_bundle.py — *2026-12-02, Consolidated into F120 (which already updates tests/test_bundle.py) to save a standalone session turn*
- ✅ [DONE] F117: Add in-TUI pager search, minimalist inline text editor with $EDITOR handoff, and SGR mouse/pane resize — *2026-12-02, Verified in 2431f9e; follow-up 6-panel TUI architecture, native mouse selection with wheel scroll, multi-mode Log, and Actions lifecycle scoped in F119 and F118* · depends: `F113`
- ✅ [DONE] F113: Render terminal Markdown in Reasoning section on START STEP cards and fullscreen info — *2026-12-01, verified terminal Markdown rendering in Reasoning across START STEP cards and fullscreen info views* · depends: `F116`
- ✅ [DONE] F116: Separate fullscreen Script/Output/Log sections, side-by-side split, default Parts cursor, and Prompt deletion — *2026-12-01, Verified 5 fullscreen step sections (Headers, Reasoning, Script | Output, Log, Prompt) with blank separators, side-by-side Script | Output at >= 80 cols, direct h/r/s/o/l/p hotkeys, Parts-first Script/Output navigation with Tab full toggle, separate script vs output operation viewers, and confirmed d-to-delete Prompt; 168 tests pass* · depends: `F115`
- ❌ [CANCELED] B21: Drop dead v(iew) aliases from inline card prompt parsers — *2026-12-01, Merged into F118 (including dead e/edit and v/view cleanup in src/ui_prompt.py)*
- ❌ [CANCELED] F119: Mirror ui_pager and ui_viewers unit tests into dedicated test modules — *2026-12-01, Merged into F117 to avoid a standalone test-move session*
- ✅ [DONE] F115: Split src/ui_info.py pager, viewers, and step section loop into focused modules — *2026-12-01, Verified pure structural split of src/ui_info.py into src/ui_pager.py, src/ui_artifacts.py, src/ui_viewers.py, and src/ui_sections.py via explicit InfoViewState; 167 tests pass* · depends: `F109`
- ✅ [DONE] F114: Support Bundle-Workdir and Bundle-Mount file/directory sandbox mounts in bwrap, Seatbelt, and safety checks — *2026-12-01, verified in 1bc82f8: Bundle-Workdir resolution, validated Bundle-Mount file/directory mounts in bwrap/Seatbelt, mount-aware safety analysis, and legacy header cleanup*
- ✅ [DONE] F109: Fix START/END STEP card symmetry, non-dimmed Stats, conflict C(opy) default, and session/step timestamps — *2026-12-01, Verified symmetric START/END STEP cards with per-operation Output, non-dimmed Stats, conflict C(opy) default with existing Output in i(nfo), session/step ISO-8601 UTC timestamps, and bold-underlined Parts table header.* · depends: `F93`
- ✅ [DONE] F112: Remove remaining legacy step artifact, bundle plan bytes, and runner step-header fallbacks — *2026-12-01, Verified removal of legacy step artifact parsing, bundle_plan bytes fallback, runner _block header fallback, and config migrate parameter.* · depends: `F110`
- ✅ [DONE] L4: Forbid wrapping commands in python3 subprocess/os.system inside run blocks in agents/run.md and agents/run-api.md — *2026-11-30, Required direct top-level bash execution without python3 subprocess/os.system wrapping in agents/run.md and agents/run-api.md (v0.42.5)*
- ✅ [DONE] F110: Remove legacy run_block, .agents_bundle, and models.json migration shims — *2026-11-28, Verified legacy run_block, .agents_bundle, and models.json shim removal, tests/test_config.py extraction, and AGENTS.md compaction* · depends: `F108`, `F93`
- ✅ [DONE] F93: Split src/runner.py into src/reply.py, src/fix.py, src/inspect_cmd.py, and src/runner.py — *2026-11-28* · depends: `F94`, `B15`, `B16`, `D11`, `F101`, `F104`, `F108`, `F107`
- ❌ [CANCELED] F111: Move TestConfigSettings from tests/test_runner.py into tests/test_config.py — *2026-11-28, Consolidated into F110*
- ✅ [DONE] F107: Extract session and step metadata persistence from src/config.py into src/session_meta.py — *2026-11-28, Extracted session and step metadata persistence from src/config.py into src/session_meta.py.* · depends: `F101`, `D11`, `F108`
- ✅ [DONE] F108: Simplify CLI flags, remove in-step child-session handoff, and group run -h commands into thematic sections — *2026-11-28, Simplified CLI flags, removed in-step child-session handoff, and grouped run -h into thematic command sections (v0.42.0).* · depends: `D11`
- ✅ [DONE] F102: Add Bundle-Protocol v1 cache-prefix splitter, stdlib HTTP/SSE clients, and chat.json transcript — *2026-11-28, Added src/agent.py, agents/run-api.md (EMBEDDED_RULE_API), Bundle-Protocol v1 cache-prefix splitter, stdlib Anthropic/OpenAI SSE clients, chat.json transcript/compaction, and tests/test_agent.py.* · depends: `F101`, `L3`
- ✅ [DONE] D11: Audit run-block CLI commands, flags, settings, and TUI workflows for simplicity and user value — *2026-11-27, 2026-11-28, audited CLI flags, removed in-step child-session handoff, defined F107/F93 module split, and designed symmetric START/END STEP cards, multi-section fullscreen info, editor prompts, and history navigation*
- ✅ [DONE] B19: Fix quadratic regex backtracking in CR_LINE_RE and _clean_out_text on long single-line output — *2026-11-27, Anchored CR_LINE_RE with re.MULTILINE, guarded CR_LINE_RE in _clean_out_text after CRLF normalization, and reused captured_child_text in run_script.*
- ✅ [DONE] F104: Repair glued RUN_BLOCK/fence lines and inject mode-aware protocol reminders into step output — *2026-11-27, Repaired glued RUN_BLOCK/fence lines, added transport-aware protocol reminders, and added output prompt-injection warnings.* · depends: `B16`, `L1`, `L2`, `L3`
- ✅ [DONE] L3: Trim host CLI flags, child-session handoff instructions, and duplicate glued-fence prose in agents/run.md — *2026-11-26, Trimmed duplicate glued-fence parenthetical, host CLI flags, and child-session handoff instructions in agents/run.md and wrapped prose at 80 columns*
- ✅ [DONE] L2: Forbid fenced code blocks and triple backticks inside internal thinking in agents/run.md — *2026-11-26, Forbade fenced code blocks, triple backticks, and standalone RUN_BLOCK/RUN_FIX lines inside internal thinking in agents/run.md (v0.40.1).*
- ✅ [DONE] F101: Add unified config.json settings loader, model/role profile resolution, and unconditional child env API key scrubbing — *2026-11-26, config.json/.run-block.json settings, model profiles and roles, --config, -P/--profile, unconditional provider key scrubbing* · depends: `D10`, `F85`
- ✅ [DONE] L1: Codify terminal execution boundaries and untrusted output framing in agents/run.md — *2026-11-26, Codified terminal execution boundary, untrusted output framing, and glued/trailing fence rules in agents/run.md*
- ✅ [DONE] B18: Resolve repository audit findings across CLI help alignment, CI tag guard, state dir resolution, dead code, and docs — *2026-11-25, Resolved audit findings across help column alignment, CI tag guard, state dir resolution, dead code removal, and documentation sync*
- ✅ [DONE] B17: Guard --fix and run -r/-rc against duplicate slot allocation on repeated runs — *2026-11-25, Guarded --fix and run -r/-rc against duplicate slot allocation on repeated runs*
- ✅ [DONE] F105: Add clipboard ingestion for run -r (run -rc / --clipboard) and pre-allocation reply validation — *2026-11-24, Added clipboard ingestion for run -r (run -rc / --clipboard), read_clipboard_text(), and pre-allocation reply validation.* · depends: `B16`
- ✅ [DONE] F100: Refine README.md progressive disclosure, add Options table, and update producer chain example — *2026-11-24, Refined README.md progressive disclosure, added Options table under CLI Reference, and updated producer chain example to vitalio/todo-md*
- ✅ [DONE] D10: Design built-in API agent mode in run-block (single run tool, reasoning in BLOCK PLAN, prompt caching, and key isolation) — *2026-11-24, Designed built-in API agent mode, prompt caching, and supervisor-session orchestration in docs/adr/0001-built-in-api-agent-mode.md* · depends: `F86`, `F89`, `F82`, `F74`, `F95`
- ✅ [DONE] F85: Export non-interactive pager defaults in child step execution environment — *2026-11-24* · depends: `D3`
- ✅ [DONE] B16: Fix run -r session resolution override and audit full-reply block extraction edge cases — *2026-11-23, Fixed run -r session resolution override, multi-candidate template filtering, unfenced glued-fence extraction, and double-pass nested heredoc preservation* · depends: `F84`, `B15`
- ✅ [DONE] B15: Fix --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, and AssertionError root-cause hints — *2026-11-23, Fixed --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, AssertionError root-cause hints, and decoupled -y/--yes from --headless* · depends: `F74`
- ✅ [DONE] F94: Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards — *2026-11-23, Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards* · depends: `B14`
- ✅ [DONE] F84: Add run -r / --run [session] full-reply editor mode with automatic block extraction, repair, and step inference — *2026-11-23, Added run -r / --run [session] full-reply editor/stdin mode with block extraction, repair, step inference, and reasoning display* · depends: `F83`, `F74 -> B14 -> F92`
- ✅ [DONE] F92: Split src/ui.py into focused TUI card, fullscreen inspector, and clipboard/prompt modules and remove ticket prefixes from unit tests — *2026-11-23, Split src/ui.py into src/ui.py, src/ui_info.py, and src/ui_prompt.py and renamed ticket-prefixed unit tests* · depends: `B14`
- ✅ [DONE] F99: Update stale run_block and agents/blocks/bash.md references across open tasks in TODO.md — *2026-11-23, Updated legacy run_block, agents/blocks/bash.md, todo_md, and agents_bundle references across open tasks in TODO.md*
- ✅ [DONE] F72: Rename project to run-block and cut over CLI entrypoint from run_block to run — *2026-11-23, Renamed project to run-block, switched build output and CLI entrypoint to run, removed legacy run_block binary on install/update, and cut over GitHub repository to vitalio/run-block.* · depends: `F98`
- ✅ [DONE] F98: Prepare run-block state migration, dual run/run_block parsing, agents/run.md, and --uninstall — *2026-11-23, Prepared run-block state migration with live-step symlink fallback, dual run/run_block parsing, agents/run.md, workdir hyphen/underscore fallback, and --uninstall [--purge]* · depends: `F89`, `F95`, `F97`
- ✅ [DONE] F97: Remove transitional Bundle-Expose/Bundle-Hide headers and legacy fragment kind aliases — *2026-11-23* · depends: `F95`, `F96`
- ✅ [DONE] B14: Fix fullscreen i(nfo) meta hotkey in START SESSION part viewer, END STEP table refresh on out edit, and progress line range edge cases — *2026-11-23* · depends: `F86 -> F74`
- ✅ [DONE] F96: Align context-bundle-protocol parser and prompt-note merger with canonical 4 fragment kinds (rule, file, cmd, prompt) — *2026-11-23, Normalized context-bundle-protocol fragment kinds to rule/file/cmd/prompt, checked fragment_empty on prompt parts, and distinguished upstream chain prompt fragments from root user Prompt parts during dedup and note merging* · depends: `F95`
- ✅ [DONE] F95: Drop Windows and PowerShell support (install.ps1, agents/blocks/pwsh.md, windows-latest CI) and accept export-driven preamble headers — *2026-11-22, Dropped Windows/PowerShell support (install.ps1, agents/blocks/pwsh.md, pwsh/nt branches) and enabled export-driven preamble headers by default with Bundle-Name transport recognition.* · depends: `F82`
- ❌ [CANCELED] F70: Support model-aware token counting once model API integration is added — *Consolidated provider API token/cache usage accounting into D10 and F88* · depends: `D10`
- ✅ [DONE] F74: Diagnose broken blocks, root-cause errors, and interactively repair --fix anchors — *2026-11-22* · depends: `F57`, `B8`, `F81`, `F86`
- ✅ [DONE] F86: Unify fullscreen i(nfo) inspector with END STEP output breakdown table, step-output slice viewer, and artifact hotkeys — *2026-11-22* · depends: `F81`, `B8`, `F87`, `B13`, `F89`, `F90`
- ✅ [DONE] F90: Always render full Parts table in --bundle-plan (remove Summary/--full) and wrap --help to 100 columns — *2026-11-22* · depends: `F89`
- ✅ [DONE] F91: Refresh stale Target files symbol slices in F90 and F86 after the bundle_plan.py split — *2026-11-22, Removed stale src/bundle_plan.py symbol slices from F90 and F86 after F89 split*
- ✅ [DONE] F89: Split bundle_plan.py by responsibility into bundle_parse.py, bundle_plan.py, and bundle_view.py — *2026-11-22* · depends: `F87`, `B13`
- ✅ [DONE] B13: Keep <session>/0 free of raw boundary markers during and after START SESSION editor (_edit_artifact) — *2026-11-22*
- ✅ [DONE] F87: Deduplicate identical or contained bundle fragments and warn on partial text overlaps in bundle plan — *2026-11-22*
- ✅ [DONE] F20: Enhance session management CLI for searching, inspecting headers/bundles/blocks, and retrying steps — *2026-11-22* · depends: `F83`, `F82`
- ✅ [DONE] B8: Preserve stdout/stderr interleaving order in captured out after separate stderr capture — *2026-11-22* · depends: `B12`, `F80`
- ✅ [DONE] F82: Support Bundle-Protocol: 1, task/context fragment kinds, and RUN_BLOCK_STEP_STDOUT_INO — *2026-11-21*
- ✅ [DONE] F83: Implement session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Implemented session lifecycle states, structured step outcomes, and next/last display in run_block -l* · depends: `D1`
- ✅ [DONE] D3: Prevent unintended interactive pagers during block execution — *2026-11-21, Designed non-interactive child pager defaults (CHILD_PAGER_ENV_VARS and RUN_BLOCK_PAGER) in AGENTS.md and created F85*
- ✅ [DONE] D1: Design session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Designed session lifecycle states (bundle-only/active/done), structured step outcomes (ok, exit <rc>, syntax-error, not-run, aborted, saved), and run_block -l next/last formatting in AGENTS.md and F83* · depends: `F42`
- ✅ [DONE] F81: Add Tab operation/part cursor and Enter slice viewer in block i(nfo) inspector — *2026-11-21* · depends: `F69`, `F80`
- ✅ [DONE] F80: Restructure README.md with Quick Start workflow, TUI shortcut table, and scannable feature sections — *2026-11-21, Restructured README.md with Key Features, Quick Start workflow, TUI shortcut tables, and scannable feature sections*
- ✅ [DONE] B12: Stabilize flaky test_f56_progress_alignment_colors_and_silent_collapse (stdout/stderr ordering in live progress output) — *2026-11-21, Use single-threaded select loop prioritizing stdout before stderr in _iter_child_streams*
- ✅ [DONE] F69: Sequential dim bundle table row numbers, folder/part Tab cursor viewer, preserve boundary markup on e(dit), and omit Sandbox: off — *2026-11-21, Sequential dim bundle table row numbers without # header, folder/part Tab cursor viewer, boundary markup preservation on e(dit), and Sandbox: off omission from session bundle preamble* · depends: `F77`
- ✅ [DONE] F79: Defer nested END SESSION and START SESSION cards until after outer END STEP and guard nested step execution — *2026-11-21, Deferred nested END SESSION and START SESSION cards after outer END STEP, linked parent/child session meta, and guarded nested step execution* · depends: `D2`
- ✅ [DONE] D2: Design nested run_block contract (IN_RUN_BLOCK=1) for session initialization and subcommand guards — *2026-11-21, Designed nested run_block contract, subcommand guards, and post-END STEP deferred END SESSION / START SESSION cards in F79* · depends: `F42`
- ✅ [DONE] F77: Unify p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts, hierarchical %, and [total] rows — *2026-11-21, Unified p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts (#1 [header]), hierarchical % column, and top/bottom [total] rows* · depends: `F57`
- ✅ [DONE] F57: Add a(ppend) prompt editor action across clipboard TUI cards (START SESSION, END STEP, SYNTAX ERROR, NOT RUN) — *2026-11-21*
- ✅ [DONE] F42: Support marking sessions as completed (--done) with confirmation before reopening — *2026-11-21*
- ❌ [CANCELED] F48: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Re-prefixed as D9 per ADR 0001* · depends: `F42`, `D2`
- ❌ [CANCELED] F38: Design explicit parent-step DAG lineage for session branches and retries — *Re-prefixed as D8 per ADR 0001* · depends: `F35`
- ❌ [CANCELED] F36: Design pre-flight sandbox dry-run preview via temporary git worktree — *Re-prefixed as D7 per ADR 0001* · depends: `F37`
- ❌ [CANCELED] F37: Design session execution policies and post-step revert guards — *Re-prefixed as D6 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F35: Design tamper-evident hash chain and parent-step verification for session history — *Re-prefixed as D5 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F34: Design workspace state fingerprinting and drift detection across steps — *Re-prefixed as D4 per ADR 0001*
- ❌ [CANCELED] F16: Prevent unintended interactive pagers during block execution — *Re-prefixed as D3 per ADR 0001*
- ✅ [DONE] F15: Forbid trailing prose after closing fence in block rules — *2026-11-20, Already enforced in Rule 1 of src/rules/blocks/bash.md and pwsh.md*
- ✅ [DONE] F78: Speed up test suite and CLI startup (remove tiktoken, lazy urllib, in-process runner) and split test_run_block.py into modular tests/test_*.py — *2026-11-20, Removed tiktoken, made urllib.request lazy, split tests/ into modular files with in-process runner, and fixed test_f59 SIGWINCH race*
- ✅ [DONE] F73: Support -p/--prompt flag to embed prompt text into session bundle — *2026-11-20, Added repeatable -p/--prompt flag to embed prompt text into session bundle across TTY and piped start modes* · depends: `F66`
- ✅ [DONE] F64: Record part line ranges and support viewing individual parts by number in Details and CLI — *2026-11-19* · depends: `F63`, `F54`, `F68`
- ✅ [DONE] F68: Redesign bundle breakdown table in top style, fix header/kind attribution, and highlight heavy parts — *2026-11-19* · depends: `F54`
- ✅ [DONE] F76: Show only Parts without duplicate Summary in START SESSION i(nfo) — *2026-11-19*
- ✅ [DONE] F75: Require explicit choice on safety warnings without default N — *2026-11-20*
- ✅ [DONE] F54: Remove Steps from END box and add hybrid i(nfo) metadata viewer across TUI blocks — *2026-11-20, Remove Steps from END STEP box and unify fullscreen i(nfo) viewer across TUI prompts* · depends: `B11`
- ✅ [DONE] F71: Rename TUI boxes to START SESSION / START STEP / END STEP, unify [Y/n] prompts, and improve renumber UX — *2026-11-19, v0.23.2*
- ✅ [DONE] B11: Fix TUI box height overflow, header duplication on redraw, and keep inline boxes minimal — *2026-11-19*
- ✅ [DONE] F67: Remove obsolete src/bundles/run_block.bundle export and bundle references — *2026-11-19* · depends: `F66`
- ✅ [DONE] F66: Embed terminal block rules in run_block and start rule-only session on bare invocation — *2026-11-19, Embed bash/pwsh terminal block rules in built run_block, inject/deduplicate into session bundles, and start rule-only sessions on bare TTY invocation.*
- ✅ [DONE] F56: Align operation progress lines, update status colors, and collapse silent steps — *2026-11-19*
- ✅ [DONE] F58: Wrap long lines inside all TUI boxes while preserving hanging indents — *2026-11-18, Enforced terminal-width wrapping with hanging indents across all TUI boxes*
- ✅ [DONE] F59: Redraw active TUI box in place on terminal resize (SIGWINCH) — *2026-11-18, Redraw active TUI box in place on terminal resize (SIGWINCH)*
- ✅ [DONE] F61: Auto-detect existing step number collisions in run_block and offer interactive renumbering to the next free step — *2026-11-18, Offer interactive r(enumber) to next free step on step number collision*
- ✅ [DONE] F62: Colorize full PLAN operation lines with bold tags and regular body tint — *2026-11-18*
- ✅ [DONE] F63: Unify Stats and hierarchical tabular bundle Summary/Details with char sizes and clean Preamble — *2026-11-18, Unify Stats/Summary/Details with char sizes, neutral chain hierarchy, and header reconciliation*
- ✅ [DONE] F65: Rename TUI box titles START BUNDLE to BUNDLE and BLOCK PLAN to PLAN — *2026-11-18, Renamed START BUNDLE to BUNDLE and BLOCK PLAN to PLAN across UI, bundle start, help, docs, and tests; rebuilt standalone run_block.*
- ✅ [DONE] B10: Forward all session headers into END and fix session dir resolution — *2026-11-18, Fixed _resolve_session_dir(), passed sdir into offer_clipboard_copy(), added regression tests, and rebuilt run_block.*
- ✅ [DONE] F60: Unify [python] operation tree expansion in BLOCK PLAN — *2026-11-18, Unified [python] operation tree expansion in BLOCK PLAN*
- ✅ [DONE] F55: Hide Bundle-* transport headers from TUI boxes and clamp long Title headers — *2026-11-18, Exclude Bundle-\* transport headers from TUI boxes and clamp long exposed headers* · depends: `F46`
- ✅ [DONE] F47: Add bundle diagnostics, START BUNDLE details view, and --bundle-plan CLI — *2026-11-18* · depends: `F46`
- ✅ [DONE] F46: Implement Bundle Input Protocol header filtering and fragment marker parser — *2026-11-18*
- ✅ [DONE] F53: Hide Sandbox: off in TUI boxes and show Sandbox only when enabled — *2026-11-18, Omit Sandbox: off in TUI boxes while keeping it in session bundles and --sandbox status*
- ✅ [DONE] F43: Brighten Error line, title and border colors, and keep confirmation prompt distinct from Safety warnings — *2026-11-17, Brighten Error, title, and border colors and keep confirmation prompt distinct from safety warnings*
- ✅ [DONE] F49: Record and display execution duration for blocks and numbered operations — *2026-11-17, Record block/operation durations and nest AST sub-items in BLOCK PLAN*
- ✅ [DONE] F52: Support e(dit) on END output (and 0.orig on START BUNDLE) with original backup and stats recalculation — *2026-11-17*
- ✅ [DONE] F51: Support e(dit) on BLOCK PLAN script with original backup and plan/token recalculation — *2026-11-17*
- ✅ [DONE] B9: Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags — *2026-11-17, Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags*
- ✅ [DONE] F50: Recalculate and redraw bundle statistics after e(dit) in START BUNDLE — *2026-11-17, Recalculate bundle statistics and redraw full START BUNDLE box after edit*
- ✅ [DONE] F45: Prefer Workdir from the piped bundle header over the current directory — *2026-11-17, Prefer existing Workdir from stdin preamble when RUN_BLOCK_CWD is auto; synced docs, help, rules, and tests.*
- ✅ [DONE] F44: Connect python-stdlib and python-annotations rules in .agents_bundle — *2026-11-16, Connected stack/python-stdlib and stack/python-annotations rules in .agents_bundle*
- ✅ [DONE] B7: Capture child stderr separately to extract accurate Error lines in END box — *2026-11-16*
- ✅ [DONE] B6: Track multiline quoted strings in BLOCK PLAN analyzer and step instrumentation — *2026-11-16, Track multiline single, ANSI-C, and double-quoted strings in _iter_logical_lines and instrument_script_for_progress*
- ✅ [DONE] F40: Assign distinct non-overlapping ANSI tag colors to all BLOCK PLAN operation types — *2026-11-16*
- ✅ [DONE] F41: Highlight Exit and Error values and dim Fix, Output, and Stats in status boxes — *2026-11-16, Highlight non-zero Exit in bold red, Error in red, and dim Fix/Output/Stats in status boxes*
- ✅ [DONE] F39: Omit redundant Esc label in yes/no confirmation prompt suffixes — *2026-11-16*
- ✅ [DONE] F30: Display plan step numbers in BLOCK PLAN and live progress markers during execution — *2026-11-16, Numbered BLOCK PLAN operations and added live progress markers during interactive execution* · depends: `F29`
- ✅ [DONE] F31: Render read operations in neutral foreground instead of dim gray in BLOCK PLAN — *2026-11-16*
- ✅ [DONE] F32: Unify Esc cancel prompts across interactive TUI boxes — *2026-11-16, Unify Esc cancel prompts across interactive TUI boxes, README, and unit tests*
- ✅ [DONE] F29: Track operation start lines and build instrumented script copies for plan progress — *2026-11-16*
- ✅ [DONE] F33: Replace v(iew) with e(dit) in START BUNDLE to edit session bundle in default editor — *2026-11-16*
- ✅ [DONE] F28: Parse stdin header preamble into session metadata and exclude from session 0 bundle — *2026-11-16*
- ✅ [DONE] F27: Improve BLOCK PLAN and TUI block visual hierarchy and colors — *2026-11-16, Removed brackets around block titles, matched dim border colors to titles, and added BLOCK PLAN color hierarchy for Workdir, Sandbox, Operations, and Safety warnings.*
- ✅ [DONE] F23: Format session bundle Date header in UTC (YYYY-MM-DD HH:MM UTC) — *2026-11-16*
- ✅ [DONE] F26: Refine TUI block borders, key-value alignment, and TTY status colors — *2026-11-16*
- ✅ [DONE] F24: Remove blank lines between directory groups in BLOCK PLAN Operations — *2026-11-16*
- ✅ [DONE] F25: Add # prefix and compact # borders around TUI blocks — *2026-11-16, Rendered all TUI blocks with compact # borders and # line prefixes*
- ✅ [DONE] F22: Replace box-drawing horizontal rules with plain [TITLE] section headers — *2026-11-15, Replaced box-drawing horizontal rules with plain [TITLE] section headers and simplified in-place prompt redraws.*
- ✅ [DONE] F17: Limit --fix to small targeted patches rather than full-block replacements — *2026-11-15*
- ✅ [DONE] B3: Keep subproject working directory when initializing session from subdir — *2026-11-15, Keep subproject working directory when initializing session from subdir*
- ✅ [DONE] F11: Per-step directory layout and extensionless session/output artifacts — *2026-11-15, Implemented per-step directory layout (<session>/<step>/{block.sh|block.ps1,fix.py,out,error,aborted}) and extensionless <session>/0 bundle.*
- ✅ [DONE] F21: Replace bordered TUI boxes with full-width horizontal rule separators — *2026-11-15, Replaced full-perimeter TUI box borders with full-width horizontal rule separators in v0.19.2*
- ✅ [DONE] B5: Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards — *2026-11-15, Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards*
- ✅ [DONE] F19: Store sessions in persistent state directory (~/.local/state/run_block) and add size/prune controls — *2026-11-15, Store sessions in XDG/LocalAppData state directory and add size/prune controls*
- ✅ [DONE] B2: Fix BLOCK PLAN analyzer for backslash continuations, external paths, quoted echo, and multi-dir Python AST — *2026-11-15, Handled shell line continuations, quoted redirects in echo/printf, external paths and \*_CWD prefixes, and multi-directory Python AST loop/deletion grouping*
- ✅ [DONE] F18: Reassemble split run_block payloads caused by inner triple backticks on paste/stdin — *2026-11-15, Implemented _reassemble_split_payload in src/runner.py and added unit tests*
- ✅ [DONE] B4: Add --fix diagnostics, non-overwriting fix slots, and max-attempts loop guard — *2026-11-15, Implemented rich --fix exception diagnostics, non-overwriting fix slot allocation with chain fallback, RUN_BLOCK_MAX_FIX_ATTEMPTS loop guard, and updated bash/pwsh block rules.*
- ✅ [DONE] F1: Native PowerShell (`pwsh`) block execution mode on Windows — *15f24a8*
- ✅ [DONE] F2: Custom user-defined safety rules in config — *15f24a8*
- ✅ [DONE] F3: Session cleanup command (`--clean`) — *15f24a8*
- ✅ [DONE] F4: Smart budget-aware repository map (--tree) — *15f24a8*
- ✅ [DONE] F5: Modular agent rules knowledge base (--rules) — *f618c65*
- ✅ [DONE] F6: Modularize run_block source into src/ with build.py single-file bundler — *83863e7*
- ✅ [DONE] F8: Extract context bundler and engineering rules catalog into standalone agents_bundle project — *99bc5e1*
- ✅ [DONE] F7: Plugin architecture (pre/post hooks, LLM block analyzer, and headless stdout mode) — *412de9c*
- ✅ [DONE] F9: Audit run_block and todo_md architecture against unix-philosophy.md — *412de9c*
- ✅ [DONE] F12: Standardize minimalist TUI box titles and Key: Value body fields; suppress duplicate boxes on interactive decline — *2026-11-14, Release v0.16.3*
- ✅ [DONE] F10: Prompt injection defenses, safe --fix AST validator, and session Sandbox contract — *2026-11-14*
- ✅ [DONE] B1: Parse multiline python3 -c in BLOCK PLAN and prevent RUN_BLOCK closing-fence concatenation — *2026-11-14, fd3d533*
- ✅ [DONE] F13: Add src/bundles/run_block.bundle and remove --agents CLI flag — *2026-11-14*
- ✅ [DONE] F14: Unify TUI box titles and render session headers (Block/Session, Workdir, Sandbox, Role, Task) inside every box — *2026-11-15, Unify TUI box titles and render session headers in every box*
