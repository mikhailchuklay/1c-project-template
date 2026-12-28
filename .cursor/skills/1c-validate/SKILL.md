---
name: 1c-validate
description: "Validate final saved 1C artifacts — BSL syntax (syntaxcheck_file), logic (check_1c_code), style/ITS (review_1c_code), metadata XML (verify_xml) — within verification-policy budget."
argument-hint: "<module path | xml> [lines]"
allowed-tools: mcp__1c-syntax-checker-mcp__syntaxcheck_file, mcp__1c-syntax-checker-mcp__syntaxcheck, mcp__1c-code-check-mcp__check_1c_code, mcp__1c-code-check-mcp__review_1c_code, mcp__1c-code-metadata-mcp__verify_xml
---

# 1c-validate — the validator chain

Select BSL validators from the depth table in `.cursor/rules/verification-policy.mdc` using the task path and explicit review request. Run the selected chain in order on saved modules within that policy's retry budget. Changed metadata XML also requires `verify_xml`. Full-cycle gate procedures and unavailable validators — `.cursor/rules/verification-gates.mdc`.

## Tools and exact arguments

| Gate | Call | Arguments |
|---|---|---|
| 1 Syntax — saved file (default) | `syntaxcheck_file` | `file_path` relative to the mounted sources root, optional `lines="5, 10-20"` — save first; retry once only with a corrected path (never repeat an identical failing path) |
| 1 Syntax — text (fallback) | `syntaxcheck` | `code` — only when `syntaxcheck_file` is unexposed, the fragment has no file yet, or the file sits outside the mounted root (note that index checks do not run; confirm by path once written inside root) |
| 2 Logic & performance | `check_1c_code` | exactly one of `code` (module text) or `files` (paths **inside the server's own mounted roots** — a working copy or worktree path is refused). Saved module: `python3 tools/mcp-code-check.py check_1c_code <module.bsl>` sends the text, splits a large module and reports line coverage |
| 3 Style & ITS | `review_1c_code` | same shape as `check_1c_code` |
| 5 Metadata XML | `verify_xml` | `xml_content`, `object_type` = the file's kind (descriptor — its type; `Форма`, `СКД`, `Макет`, `ПраваРоли` for `Rights.xml`) |

`syntaxcheck` and `syntaxcheck_file` are one validator for budgeting. Never feed syntax-broken code to the AI validators.

## Calls

```json
{"tool": "syntaxcheck_file", "args": {"file_path": "Documents/РеализацияТоваровУслуг/Ext/ObjectModule.bsl", "lines": "120-185"}}
{"tool": "check_1c_code", "args": {"code": "<text of the edited fragment or a short module>"}}
{"tool": "review_1c_code", "args": {"code": "<text of the edited fragment or a short module>"}}
{"tool": "verify_xml", "args": {"object_type": "Справочник", "xml_content": "<MetaDataObject …>"}}
```

Saved module of any size, from the working copy (the script reads the file; nothing passes through the prompt):

```bash
python3 tools/mcp-code-check.py check_1c_code  src/cf/Documents/РеализацияТоваровУслуг/Ext/ObjectModule.bsl --out <report>.md --summary <report>.json
python3 tools/mcp-code-check.py review_1c_code src/cf/Documents/РеализацияТоваровУслуг/Ext/ObjectModule.bsl --out <report>.md --summary <report>.json
```

Exit code: `0` covered, no statements · `4` covered, statements to verify · `1` part of the lines not checked · `2` launch error · `3` server unreachable.

## Reading the answers

- **`syntaxcheck` and `verify_xml` are deterministic and block. `check_1c_code` / `review_1c_code` answers are leads from an AI reviewer:** check every statement against the code before it goes to an executor or a report; discard one refuted by the code or by a passed deterministic check on the same state, with a report line; an empty, cut or partial answer is «не проверено» with the reason and line ranges, never «clean» (`.cursor/rules/verification-gates.mdc → Evidence classes`).
- An `answer` starting with `Ошибка:` (path outside `ONEC_AI_WORKSPACE_ROOTS`, file not found in the declared directories) is a refusal — nothing was checked; send the text instead, once.
- Blocking, in the new code only (`verification-policy.md → Validator budget`): `Blocker` / `Critical` / `Error` from syntax; `critical` / `error` from check; `error` from review; a logic, data-integrity, security, transaction or performance defect named by the validator. Style noise never starts another AI pass.
- `provenance` on a syntax answer says what a clean report proves: cross-module resolution only with `index: ready` and `cross_module_checks: ran`, otherwise syntax and local rules only. Read it, never wait for it.
- Guard against silent-clean failures (unparsed file fragments, suspiciously empty response after a transport blip → one sentinel check per session) and isolated CFE dumps (unresolved calls to base-configuration modules are *base-context unresolved*, verified via Gate 6 rather than "fixed").
- A check of a large module may run for minutes; the server retries transport failures itself — do not resend.
- A module over the server input limit (`ONEC_AI_INPUT_MAX_LENGTH`) is cut: `check_1c_code` / `review_1c_code` see only its beginning (`checks` → `partial`) and take no line range. Run `syntaxcheck_file` on the whole file and send the module through `tools/mcp-code-check.py` (above): it splits the text and reports line coverage. "Undefined method" findings on a part are artifacts of the cut, and the validator has no cross-module context — name that in the `Risk:` line.
- Rewrites from `rewrite_1c_code` / `modify_1c_code` are drafts and re-enter this chain.
- A missing validator is graceful degradation with a `Risk:` line, never a silent skip. Typed answers map to actions by code — `.cursor/rules/mcp-policy.mdc → C. Server answers → actions`.

## Comparing two BSL LS reports (before vs after)

Compare two ready BSL LS reports only when both are **complete** (parsed structured `diagnostics` and `summary` with no tool/parse error and `summary.truncated=false`) and comparable: both calls ran without `lines` and with the same `min_severity`; normalized relative `.bsl` file sets, `filters` and `provenance` (including `tool`) match between reports; and each source SHA-256 matches its report's own version (`before` → baseline version, `after` → current saved file). The caller records `lines`, `min_severity` and the full SHA-256: `filters` holds only yes/no flags, and the response never carries a full hash.

- Match multisets by `(relative_file, code, severity, message)` — **ignoring line/column** so line shifts stay `remaining`, **keeping `relative_file`** so files never cancel each other, and **counting multiplicity** so adding even one duplicate in a file (`1 → 2`) is detected as `new` (removing `2 → 1` is `resolved`, though which instance disappeared is indeterminate).
- Flag any missing, unparsed/errored, truncated, missing-or-mismatched baseline/current source hash, mismatched file-set/`filters`/`provenance`, a call with `lines`, different or unrecorded `min_severity`, or message/file-moved diff explicitly as `сомнительный результат (Не проверено: <reason>)` — never «новых замечаний нет».

Details & examples: `.cursor/skills/mcp-1c-tools/docs/1c-syntax-checker-mcp.md → Comparing two BSL LS reports`, `.cursor/skills/mcp-1c-tools/docs/1c-code-check-mcp.md`, `.cursor/skills/mcp-1c-tools/docs/1c-code-metadata-mcp.md → XSD schemas & validation`. License: `.cursor/skills/1c-platform-help/NOTICE.md`.
