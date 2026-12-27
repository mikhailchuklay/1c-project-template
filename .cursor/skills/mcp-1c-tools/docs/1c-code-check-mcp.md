# 1c-code-check-mcp — tool catalog

1С:Напарник: code review and technical code checking, AI rewrite / modify, platform documentation by version, ITS standards, configuration documentation.

> Load this file only if the `1c-code-check-mcp` server is actually available in the current session.

## Code analysis & modification

| Tool | Purpose | When to use |
|---|---|---|
| **check_1c_code** | `code` **or** `files`; technical check: syntax, logic, performance | After writing code — find bugs and performance issues |
| **review_1c_code** | `code` **or** `files`; code review: style, ITS standards, naming, structure | After writing code — verify standards compliance |
| **rewrite_1c_code** | `code` **or** `files`, optional `goal`; AI rewrite proposal | When code needs significant improvement. **Non-deterministic — mandatory re-validation** via `syntaxcheck` + `check_1c_code` + `review_1c_code` |
| **modify_1c_code** | required `instruction`, optional `code` **or** `files`; modify/generate proposal | Targeted fixes, specific bug fixes, feature additions. **Non-deterministic — mandatory re-validation** |
| **ask_1c_ai** | required `question`, `create_new_session=false`, optional `files` | Architectural questions, concept explanations, advice. **Non-deterministic — treat as a hint, not authority** |

## Passing code: text from a working copy, `files` only for mounted sources

- **The server reads `files` from its own container, not from your machine.** It accepts a path only inside a directory its operator declared in `ONEC_AI_WORKSPACE_ROOTS` (or a client prefix mapped by `ONEC_AI_WORKSPACE_PATH_MAP`). A working copy, a `git worktree` or an agent container's `~/work/<task>` is not mounted there, so such a path is refused: `Ошибка: путь «…» находится вне каталогов, объявленных в ONEC_AI_WORKSPACE_ROOTS` for an absolute path, `Ошибка: файл «…» не найден в объявленных каталогах` for a relative one. The refusal arrives as an ordinary `answer` with `error: null` — it is not a validator result, and nothing was checked.
- **From a working copy send the text.** Saved module: `python3 tools/mcp-code-check.py <check_1c_code|review_1c_code> <module.bsl> [...]` — reads the file itself (nothing is lost or spent assembling a large `code` argument in the prompt), opens a fresh session, splits a module longer than `--chunk-lines` (default 600) at method boundaries and reports which line ranges were covered. Short fragment: the `code` argument.
- Use `files` only when the deployment is known to mount these sources (a local server started with the project directory as a declared root). Then the server reads at most 20 regular files from declared `ONEC_AI_WORKSPACE_ROOTS`, enforces `ONEC_AI_WORKSPACE_MAX_FILE_BYTES`, resolves links before containment checks, and writes nothing.
- For code tools other than `ask_1c_ai`, pass exactly one of `code` or `files`, never both. `modify_1c_code` may omit both only when generating new code from `instruction`.
- Paths may be relative to a declared root or absolute inside the container. A Windows/UNC client path is accepted only through an operator-declared `ONEC_AI_WORKSPACE_PATH_MAP`; never guess a mapping or retry arbitrary path variants.
- A one-file call preserves the file text and returns `sources[].text_sha256`; rewrite/modify proposals carry the matching `original_hash`. Two or more files are concatenated with context headers and are not one directly applicable patch target.
- One invalid/out-of-root/oversized file refuses the entire call. Do not assume that the remaining files were sent upstream.

## Reading a `check_1c_code` / `review_1c_code` answer

The tool result is a JSON object: `answer` (Markdown prose of the AI reviewer), `truncation`, `sources`, `fallback_reason`, `error`.

- `answer` is prose from a model, not a list of typed diagnostics: statements in it are leads to verify against the code, and a statement contradicted by a passed deterministic check is discarded (`.cursor/rules/verification-gates.mdc → Evidence classes`). Observed on a three-line procedure: «the variable must be declared with `Перем` before use» reported as a syntax error — BSL has no such requirement.
- `truncation[]` — per field `truncated`, `original_length`, `transmitted_length`. `truncated: true` or a shorter `transmitted_length` means the reviewer did not see the whole text: «не проверено» for the module.
- `fallback_reason` (on `check_1c_code`) — the upstream syntax capability was not used and the answer came from the prompt path; syntax statements of such an answer carry no more weight than any other prose.
- An empty `answer`, one that stops inside a code block, an `answer` starting with `Ошибка:` / `Ошибка сети`, or a non-null `error` — no validator result: «не проверено» with the text, never «no findings».
- A long module gets a short answer: the reviewer comments on what it chose to, and silence about a method is not evidence that the method was reviewed. `tools/mcp-code-check.py` narrows this by sending method-aligned parts and reports coverage as «lines sent in full and answered», which is the most that can be established.

`tools/mcp-code-check.py` exit codes: `0` — every line covered, no statements; `4` — every line covered, statements to verify; `1` — part of the lines not checked (ranges and reasons in the output, `--out` report and `--summary` JSON); `2` — launch error; `3` — server unreachable. `--summary` writes `mcp-code-check/1` JSON: `calls` (`total`, `answered`, `no_answer`, `not_requested`, `session_reopened`), `lines`, and per file `sha256`, `lines`, `lines_checked`, `coverage`, `checked_ranges`, `unchecked_ranges`, `parts[]` with `status`, `reason`, `verdict`.

## Timeouts and transport retries

The image published since 2026-08-24 bounds a whole upstream operation by one budget (`ONEC_AI_OPERATION_TIMEOUT`, default 300 s) and retries a transport failure — network error, single-request timeout, HTTP 5xx/429 — up to `ONEC_AI_TRANSPORT_RETRIES` times (default 2) on a fresh discussion, inside that budget. `ONEC_AI_TIMEOUT` (30 s) no longer cuts the event stream, so a large module no longer fails with an empty `Ошибка сети при отправке сообщения:`.

- A check of a large module may legitimately run for minutes. Do not re-issue the same call because it is slow — the server is already retrying, and a manual retry spends the call budget above on nothing.
- When a call does fail, the diagnostic, the fallback reason and the telemetry state how many attempts were made and name the exception class. Report that instead of guessing, and treat a budget-exhausted failure as an operator/configuration matter, not something to work around by resending.

## Documentation & knowledge base

| Tool | Purpose | When to use |
|---|---|---|
| **search_1c_documentation** | Search platform documentation for a specific version (`v8.3.25`) | Verify method signatures in a specific version, version-specific platform features |
| **onec_help** | Deprecated compatibility alias for `search_1c_documentation` using the server's concrete default version | Existing callers only; new calls should use `search_1c_documentation(query, version)` and inspect `version_used` |
| **its_help** | Search the ITS knowledge base (standards, methodology) | Find ITS standards, best practices. **Returns document IDs → use `fetch_its`** |
| **fetch_its** | Read the full content of an ITS document by ID | **Always after `its_help`** — read every found article. Special IDs: `root`, `v8std` |
| **diff_1c_documentation_versions** | Compare documentation between platform versions | Changes between versions (`v8.3.25` → `v8.5.1`) |
| **config_help** | Search documentation for specific configurations (ERP, БП, ЗУП, УТ) | Configuration-specific business logic, object descriptions |

## Key ITS workflow

`its_help` → get document IDs → `fetch_its` for each ID → read the full content. **Never ignore ITS article references without `fetch_its`.**

For BSLLS / ACC / EDT diagnostic codes (e.g. from `syntaxcheck`), prefer `v8std_explain_diagnostics` on `v8std-mcp` first for navigation to standard ids, then `fetch_its` when normative ITS text is required. See [`docs/v8std-mcp.md`](v8std-mcp.md).

## Notes on AI tools

`ask_1c_ai`, `rewrite_1c_code`, `modify_1c_code` are non-deterministic. Their output is a draft hint, not authority. The answers of `check_1c_code` / `review_1c_code` are non-deterministic too — see «Reading a `check_1c_code` / `review_1c_code` answer» above. Generated / rewritten code is **always** re-validated: `syntaxcheck` + `check_1c_code` + `review_1c_code`.

`rewrite_1c_code` and `modify_1c_code` return a **proposal**, never write the workspace. Apply it only when `safe_to_apply` is true, validation is acceptable, and the current source hash still equals `original_hash`; then run the validators against the actual saved result.

## Call limit

Budget, blocking severities (`critical` / `error` for `check_1c_code`, `error` for `review_1c_code`) and the confirmation rule are owned by `.cursor/rules/verification-policy.mdc → Validator budget`. Tool-specific: never re-call against unchanged code; for pure metadata-XML changes with no BSL touched use `verify_xml` instead.
