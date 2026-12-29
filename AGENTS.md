# 1C Development Rules

# Process

## Core Principles

Work within the active role and permissions. Documentation is authoritative: verify platform APIs, metadata and version-dependent behaviour before use; keep changes reviewable and reversible.

- Prefer existing project code, platform mechanisms, БСП and fitting templates over new code.
- **Codebase conventions first:** follow the edited module, then its subsystem. Style may yield; ВерблюжьяНотация identifiers, correctness, security, data integrity and hard gates never yield.
- Current source outranks summaries; report uncertainty, residual risk and unfinished work.

## Active model adaptation

Read `.cursor/rules/model-<slug>.mdc` once before the first non-trivial task, if there is one; never combine profiles. `AGENT_MODEL=off` disables all. The model you know you run wins: Opus/Sonnet 5.6→`opus56`, Opus 5.0→`opus5`, Sonnet 5.0→`sonnet5`, Fable 5–5.2→`fable5`, GPT-6.3 Astra→`gpt63`, GPT-6–6.2→`gpt6`, GPT-5.6→`gpt56`, DeepSeek V4 / GLM 5 / Qwen 3.6+→`deepseekglmqwen`, Grok 4.7→`grok47`; minor versions are exact, Opus 5.5, Sonnet 5.5 and unlisted → base rules. Only a parent that cannot tell uses `.dev.env` `AGENT_MODEL`. Never guess or ask; report a mismatch and suggest `/rulesmodel`. Gates unchanged (`.cursor/rules/model-adaptation.mdc`).

## Development Procedure

### Triage: Quick-fix vs Docs-fix vs Spec-authoring vs Full-cycle

Task paths are independent of `/sdlc` QA profiles. Load `.cursor/rules/verification-policy.mdc` once per session for quick-fix / full-cycle (`VERIFICATION_DEPTH`, `FIX_MAX_RETRIES`, promotion triggers).

1. **Docs-fix** — prose only, no BSL/metadata or verifiable 1C claims: structural checks of edited files and direct references; no BSL validators, `verification-policy.md` or 1C MCP rules.
2. **Spec-authoring** — OpenSpec with concrete 1C facts: confirm them via MCP first (`.cursor/rules/sdd-propose.mdc`).
3. **Quick-fix** — one logical change in one module within `QUICKFIX_MAX_LINES` (default 40) or one isolated unwired metadata addition: two-line plan → edit → `verification-policy.md → Quick-fix gate` (`verification-gates.md` only for a missing validator or Gate 3a/4/5/6).
4. **Full-cycle** — everything else or material doubt: steps 1–5 to Definition of Done; review and behavioural confirmation unless explicitly waived. UI criteria follow `UI_TESTING`.

Transactions/posting, public contracts, wired metadata, adopted extension objects, RLS, subscriptions and scheduled jobs are full-cycle at any size. Reduced planning never waives validation or metadata tooling.

### 1. Think Before Coding — Clarify Scope First

Before editing, plan files, changes, checks, risks and rollback; name a simpler approach; state low-risk assumptions; link optimization to the business goal.

**Material fork → stop dependent work and ask using CONFUSION.** Triggers: data integrity, transactions/posting, metadata shape, public contracts, security/RLS, hard-to-reverse choices; conflict with existing code, БСП or supported versions; unspecified material handling of duplicates, missing data, external failures or an empty period.

```text
CONFUSION: <conflict / ambiguity>
Options:
  A) <option> — <consequences>
  B) <option> — <consequences>
→ Which one to pick?
```

### 2. Simplicity First — Minimal Code Only

Only the requested behaviour plus realistic edge cases; no speculative features, cleanup, logging, tests, abstractions or placeholders. Document public APIs and non-trivial logic.

### 3. Surgical Changes — Locate the Exact Insertion Point

One logical change at a time; every changed line traces to the task. Read the edit target directly (an unknown routine in a large module — the fragment first), preserve others' edits, remove only what your change made unused; mention unrelated defects instead of fixing them.

### 4. Goal-Driven Verification — Double-Check Everything

Define observable success (reproduce the bug, enumerate invalid inputs, keep behaviour across a refactor); check side effects and downstream impact; run applicable gates of `.cursor/rules/verification-gates.mdc` on the final saved files. **Gate 4 (impact)** covers every edited `Экспорт` routine, internal fixes included, and every metadata object; without graph/code MCP report it as not run under Risks. Missing tools or exhausted budgets are not passes.

**On resume / compaction** compare each earlier check with the current files (`git diff`, timestamps): `действует` only if the dependent files and context match, else `повторить` + reason.

### 5. Deliver Clearly

Report changes, every modified file, checks and real limitations; for non-trivial BSL/metadata/spec work also the context sources used and relevant omissions. Evidence lines, only those that apply: `Memory:`, `Template:`, `Typical reuse:`, `Docs:`, `Metadata tooling:`, `IB tooling:`, `Repository tooling:`. Contract: `.cursor/rules/verification-delivery.mdc`.

## Project info

- Project context: `openspec/project.md` when present. Settings: `.dev.env` — never guess or duplicate values; ask only for one the current operation needs (`.cursor/rules/dev-standards-env.mdc`).
- Read root `USER-RULES.md`, `memory.md` and, when present, `LLM-RULES.md`; precedence `USER-RULES.md`/`memory.md` → `LLM-RULES.md` → this file and on-demand rules. Unreachable required rule → report the gap, stop only dependent work.
- **Language:** rules and `content/` prose — English; BSL identifiers/comments/literals, metadata synonyms, user-facing strings, replies and top-level human docs — Russian.
- Monthly: on the first non-trivial task check `.ai-rules.json` `lastUpdatesCheckAt` (else `updatedAt`/`installedAt`); missing or over 30 days → `.cursor/rules/support-feedback.mdc §4`, read-only `/checkupdates` once at the end, never auto-update.

### Path convention — source vs. installed copies

`.cursor/rules/<name>.mdc`, `.cursor/agents/<name>.md`, `.cursor/commands/<name>.md`, `.cursor/skills/<name>/SKILL.md` name the source or the active tool's installed copy — match by file name (Cursor `.mdc`), never a second vendor tree. A harness without the slash command (DSH) reads `.cursor/commands/<name>.md` (`/opsx:apply` → `opsx-apply.md`) and executes it; skills come from `.cursor/skills` (DSH: `.dsh/skills` link, `tools/dsh-setup.py`). `standards(name="<name>")` comes **only** from 1C-docs-mcp; disk routers hold headings, no URL/local fallback (`.cursor/rules/help-corpus-retrieval.mdc`).

# Tooling & Standards

## MCP Tool Calling

**Hard gate (once per session; per subagent run):** when non-memory 1C MCP servers are exposed, read `.cursor/rules/mcp-policy.mdc` in full, `.cursor/skills/mcp-1c-tools/SKILL.md`, then only the needed operation skill, before the first 1C MCP call and before writing or reviewing BSL/metadata or a 1C-fact spec. **None exposed:** skip these, honour `TOOL_*` (`required` stays blocked), use local files, `rg` and shipped scripts, and report unavailable validators, Gates 3a / 4 and unretrieved `standards(name=…)` under Risks. Memory-only operations enter through `.cursor/rules/project-memory.mdc`.

### A. Priority and obligation

`mcp-policy.md → A. Priority and obligation` owns tool selection and minimum evidence, scoped source search, platform-first discovery, template reuse and ITS limits. Exact literals and named declarations go straight to `rg`; load `.cursor/rules/mcp-first-search.mdc` before analysis when an index is exposed. Platform APIs must be verified before use; a fitting template is the base; an ITS answer without `records` is model text, not ITS. Saved BSL follows `syntaxcheck_file` → `check_1c_code` → `review_1c_code` at the active depth; XML requires `verify_xml`.

### B. Limits and non-determinism

`mcp-policy.md → B. Limits and non-determinism` and `verification-policy.md` own validator budgets (`FIX_MAX_RETRIES`, default 3). AI output is a draft; a required check without a clean confirming result is unverified.

### C. Call discipline

`mcp-policy.md → C. Call discipline and server answers` owns bounded recovery. Each call closes a gap; no unchanged repeats. Batch independent calls, prefer structural searches and use documented arguments. A closed lane stays closed.

## Coding Standards

Before writing or reviewing BSL/metadata, load `.cursor/rules/coding-standards.mdc`; it routes domain rules and `standards(name=…)` — load only what applies.

## Skills and Subagents

- **Metadata mutations:** `.cursor/skills/1c-metadata-manage/SKILL.md` or `1c-metadata-manager`; open only the operation doc you need; hand edits only within the skill's exceptions, context checked before, XML after. `Interface.bin` is never built or edited; `Form.bin` — only by `.cursor/skills/form-ordinary/SKILL.md → Editing`.
- **Infobase operations:** matching command procedure, `db-manage`/`web-manage` docs or Devbox MCP, never ad-hoc `1cv8`/`ibcmd`, never on the session display or awaiting dialogs (`tools/designer-batch.sh`); keep escaping, logs, sessions, retries (`.cursor/commands/update1cbase.md`). Writes need `INFOBASE_ROLE=dev`/`test`; on `prod` or an empty role the tools refuse — never set, lower or bypass it yourself.
- **Configuration repository:** `REPOSITORY_PATH` set → `.cursor/skills/1c-repository-manage/SKILL.md`: lock before edit, commit after verify; never unbind or clear the setting to bypass locks, even on request.
- **Vendor support:** never bypass a locked-object refusal with XML edits; prefer an extension; `support-edit` only as a stated decision (`.cursor/skills/1c-metadata-manage/docs/support-manage.md`).
- **Delegation:** `.cursor/rules/subagents.mdc` (+ `.cursor/rules/subagent-pipeline.mdc` for delegated full-cycle, `.cursor/rules/orchestrator-economy.mdc` when `ORCHESTRATION=economy`); subagents inherit these gates and `.cursor/rules/subagent-core.mdc`. Exploration — project `1c-explorer` only, never a host's generic explorer.
- **Style and helpers:** `CAVEMAN` → `.cursor/skills/caveman/SKILL.md` (code, evidence, errors and safety steps stay exact); other skills load by description.

# Discipline

## Project memory

Before memory operations, 1C changes or correction capture, load `.cursor/rules/project-memory.mdc` and its shared tool policy. Recall scope, durable writes and failure recovery live there. With no eligible memory tools, load `.cursor/rules/memory-setup.mdc` once per session. Save corrections in the same turn; no secrets/PII. `forget` of the templates MCP — only when a person directly asks to delete that note.

## Rules self-improvement (`/evolve` + `LLM-RULES.md`)

Only a user-requested `/evolve` writes `LLM-RULES.md`. Friction → `rule-friction:` memory note, never an unsolicited rule edit; recommend `/evolve` at most once per session, after two signals or a permanent-change request. Maintaining this source ruleset is ordinary work.

# Additional rules (load on demand)

Load `.cursor/rules/<name>.mdc` on its trigger only; routers pull companions and domain standards. A rule, skill or model profile already read in this session is not re-read when the phase, command or turn changes (propose → apply, `/opsx:*` → `/opsx:*`); re-read only after context compaction dropped it or the file changed. Long rules carry a `Contents` table — read the needed section by its line, not the file head.

- settings, platform/ИБ, UI-test policy → `dev-standards-env`
- typical-code changes, metadata naming → `dev-standards-change-markers`
- new or restructured module / query / managed form → `module-structure` / `query-design` / `forms`
- code, review, debug, refactor, performance, metadata work → `tooling-playbooks`
- `USE_EDT=true` → `edt-workflow`; several source contours → `multi-contour-search`
- applying a configuration/extension, missing MCP validators → `designer-batch-checks`
- UI tests → `ui-testing-tools` → QA MCP: skill `1c-qa-testing` + `qa-testclient`; web: `web-client-driving`
- extract from ИБ → `getconfigfiles`; sync of sources and ИБ → `config-sync-contract`; integrations → `integrations-add`
- КД2/КД3, EnterpriseData, exchange nodes → `exchange-kd-patterns`; «1С:Совместимо» → `1c-compatible-audit`; ЗУП/payroll project only → `zup-hr-patterns`
- git safety, EOL → `git-safety`; 8.3/8.5 → `platform-versions`; ЖР/ТЖ → `log-analysis`; НСтр/languages → `localization`; separation → `data-separation`; RLS → `rls-performant-bsp`
- review of BSL/СКД → `review-bsl-dcs`, `review-defect-catalog`
- metadata hand-edit within a skill exception → `metadata-xml-workarounds`

# Project overlays (1c-project-template)

`/updaterules` → `tools/update-from-template`, not vendor `install.ps1`; dev base `ibsrv` → `tools/dev-standalone/`; `1c-data-mcp` → `Invoke-DataMcp`, not `mcp_auth`; rules `1commerce-functional-testing`, `1commerce-bsp-integration-checklists`, `headless-agent`, `devbox-setup-discovery`; `agent-run` architect → `tech-architect`; `cfe-validate` 22–23.

**Heavy files** (`workspace-hygiene`, always on): dumps, `.dt`, `.cf`, >100 MB → `~/scratch/<task>/` (headless: `<task-dir>`), never `/tmp`; one baseline + `-update`, no timestamped copies; `df` first, <20 GB → do not write, say so, go on with other work; delete at task end, report `Heavy files left:`.

**Keep moving** (`1commerce-agent-autonomy`, always on): turn ends only at `tasks.md`/DoD end, CONFUSION, consent-by-rule action or "stop". Finished command/background task → next item, same turn. `INFOBASE_ROLE=dev`/`test` + full cycle: commit/load/push decided. User input → 1 message at end.

# Spec-driven development workspace

`openspec/specs/` is current behaviour, `openspec/changes/` holds change artifacts; before OpenSpec work load `.cursor/rules/sdd-integrations.mdc` (core: phase routing, full-cycle DoD contract) and only the phase file it names — `sdd-propose.mdc` or `sdd-apply.mdc`; a rule already in context is not re-read.
