---
name: 1c-validate
description: "Validate changed 1C artifacts — BSL by path (BSL Language Server), logic and performance (1С:Напарник check), style and ITS review, metadata XML against XSD — within the verification-policy budget. Use after every BSL or metadata edit."
argument-hint: "<module path | xml> [lines]"
allowed-tools: mcp__1c-syntax-checker-mcp__syntaxcheck_file, mcp__1c-syntax-checker-mcp__syntaxcheck, mcp__1c-code-check-mcp__check_1c_code, mcp__1c-code-check-mcp__review_1c_code, mcp__1c-code-metadata-mcp__verify_xml
---

# 1c-validate — the validator chain

Order for touched BSL: `syntaxcheck_file` → `check_1c_code` → `review_1c_code`, at the depth of `VERIFICATION_DEPTH` and within the budget of `.cursor/rules/verification-policy.mdc → Validator budget` (one clean pass on the latest state; after a blocking fix one confirmation at `standard`, up to two at `full`; never a run on unchanged content). Pure metadata XML without BSL: `verify_xml` once. Which gates a change needs — `.cursor/rules/verification-gates.mdc`.

## Tools and exact arguments

| Gate | Call | Arguments |
|---|---|---|
| 1 Syntax — saved file (default) | `syntaxcheck_file` | `file_path` relative to the mounted sources root, optional `lines="5, 10-20"` — save first; a failed path is retried once, then fall back to text |
| 1 Syntax — text (fallback) | `syntaxcheck` | `code` — only when the file tool is not exposed or the fragment has no file yet; confirm by path once written |
| 2 Logic & performance | `check_1c_code` | exactly one of `code` (module text) or `files` (paths **inside the server's own mounted roots** — a working copy or worktree path is refused). Saved module: `python3 tools/mcp-code-check.py check_1c_code <module.bsl>` sends the text, splits a large module and reports line coverage |
| 3 Style & ITS | `review_1c_code` | same shape as `check_1c_code` |
| 5 Metadata XML | `verify_xml` | `xml_content`, `object_type` (`Справочник`, `Документ`, `Форма`, `Роль`, `СКД`, `Макет`) |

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

- Blocking: any `error` from syntax; `critical` / `error` from check; `error` from review; a logic, data-integrity, security, transaction or performance defect named by the validator. Style noise never starts another AI pass.
- `provenance.index` on a syntax answer says what a clean report proves: `absent` / `building` / `failed` = syntax and local rules only; `ready` = cross-module resolution included. Read it, never wait for it.
- A check of a large module may run for minutes; the server retries transport failures itself — do not resend.
- Rewrites from `rewrite_1c_code` / `modify_1c_code` are drafts and re-enter this chain.
- A missing validator is graceful degradation with a `Risk:` line, never a silent skip. Typed answers map to actions by code — `.cursor/rules/mcp-policy.mdc → C. Server answers → actions`.

Details: `.cursor/skills/mcp-1c-tools/docs/1c-syntax-checker-mcp.md`, `.cursor/skills/mcp-1c-tools/docs/1c-code-check-mcp.md`, `.cursor/skills/mcp-1c-tools/docs/1c-code-metadata-mcp.md → XSD schemas & validation`.
