---
name: 1c-metadata-manage
description: "Create, edit, copy, rename, validate and remove 1C metadata XML, managed forms, SKD, MXL, roles, EPF/ERF, CFE, CF, databases, subsystems and templates."
---

# 1C Metadata Manage — Skill Dispatch

Use this skill when the task involves **1C metadata structure** (creating, editing, validating, or removing configuration objects, forms, reports, layouts, roles, extensions, or databases).

## Hard rule

The gate itself — every metadata-XML mutation and every infobase operation goes through this skill (dispatch below → domain doc → PowerShell tools) or the `1c-metadata-manager` subagent, hand-editing is a defect, repository-bound projects add the `1c-repository-manage` lock / commit discipline, EDT-format trees (`.mdo` / `.form`, never fed to these tools) route per `.cursor/rules/edt-workflow.mdc` — is owned by `AGENTS.md → Skills and Subagents`; this skill's own canon is only the exceptions:

- **Unambiguous one-line fix** of an existing value that cannot break structure — a synonym / comment typo, a boolean flag flip on an existing element. Anything that adds / removes / reorders elements, touches UUIDs, or spans more than one line of XML is not "one-line".
- **Existing role** — not a hand-edit case: `role-edit` changes its rights, RLS, templates and flags in place and keeps the UUID ([role-manage.md](docs/role-manage.md)); `role-compile` is only for a new role. A locked role of a configuration on vendor support is not hand-edited either — [support-manage.md](docs/support-manage.md).
- **Skill not available in the session** (files not installed / not exposed, or no shell tool available to invoke the skill's scripts) — state it once in one line, then hand-edit with `metadata-xml-workarounds.md` loaded and validate per `verification-gates.md → Gate 5`.
- **Read-only analysis** of metadata XML is not a mutation — reading files directly is fine (subject to `mcp-first-search.md` for locating them).

**Bracket-format binaries** (owner decision 25.12.2026). `Ext/Form.bin` of an ordinary form and `Ext/Interface.bin` of an interface (the platform's internal bracket format) are not created and not changed by an agent: not by hand, not by a script, not with the build tools (`build_ordinary_form`, `tools/ordinary-form.py build`), whatever the size of the change — the module stored inside `Form.bin` included. None of the exceptions above applies to them. A person creates or changes the object in Designer; the file enters the sources only by export from the infobase. In a task this is a step «создаёт владелец» (a `1c-change-package` for a person), never an agent assignment. Reading stays allowed: the `form-ordinary` skill, `unpack_ordinary_form`, `tools/ordinary-form.py unpack`. Any other `*.bin` of the export is not hand-built either; the one tool-owned file is `Ext/ParentConfigurations.bin` through `support-edit`.

**Exception — ordinary forms through the `form-ordinary` skill**, by the procedure of `.cursor/skills/form-ordinary/SKILL.md → Editing`: all its operations, new forms included, on a scratch copy with a backup, a read-back by the second codec, a load into a `dev` / `test` infobase, a thick-client check, an export compared with the built file and, in a repository-bound project, a separate commit. The agent runs all of it without a person. No test infobase → `1c-change-package`. `Ext/Interface.bin` has no exception: the skill does not know this format.

Why: an `Interface.bin` assembled by hand from exported samples passed load from files, the database update, the round-trip export and the release gate — and then crashed Designer (segfault, exit code 139) on every commit to the configuration repository until the object was removed. A successful load and a matching round trip do not prove a bracket file correct. Enforcement: `tools/release-gate.sh`, step `bin-files`, fails on an added or changed `Ext/Form.bin` / `Ext/Interface.bin` that is not listed in `--bin-exported` as exported from the infobase; the agent lists only `Form.bin` files that passed the `form-ordinary` procedure.

## Vendor support gate

Every mutating tool refuses to edit a locked ("на замке") object of a typical configuration on vendor support and refuses to delete one still on support — the run exits `1`, the refusal is the correct outcome (extension first, `support-edit` only as a stated decision): [support-manage.md](docs/support-manage.md).

## Plan unit — objects and operations

Plan a metadata change as the objects it touches and the tool operations on each, wiring included: subsystem content, role rights, forms, command interface, register records. The XML is the tools' output — a plan written as XML to produce invites the hand edit the hard rule forbids. For a generation or a batch edit the definition JSON (`meta-compile`, `form-compile`, `role-compile`, an `skd-edit` batch, `meta-edit -DefinitionFile`) is that plan: read it before the run and cite it. After the run Gate 5 checks the changed files against the plan (`.cursor/rules/verification-gates.mdc → Gate 5`).

## Path conventions

PowerShell examples in this skill (`SKILL.md` and every `docs/*.md`) use the prefix `skills/1c-metadata-manage/tools/...`. That prefix is **relative to the active tool's skills directory**, not to the repository root:

- After installation: the script lives under `<tool>/skills/1c-metadata-manage/tools/...` (e.g. `.cursor/skills/1c-metadata-manage/tools/...`, `.claude/skills/1c-metadata-manage/tools/...`, `.kilo/skills/1c-metadata-manage/tools/...`, `.ai-agent/skills/1c-metadata-manage/tools/...`). Active tools that load this skill resolve the prefix automatically.
- In the `1c-rules` source repository (when editing the skill itself): the same script lives under `.cursor/skills/1c-metadata-manage/tools/...`. Prepend `content/` when running the example outside of an installed project.

The same convention applies to `docs/*.md` references like `skills/1c-metadata-manage/tools/1c-skd-info/modes-reference.md`.

## Runtime selection — Windows / Linux / macOS

XML saving in `form-edit`, `form-add`, `remove-form`, `form-compile` registration, `meta-edit`, `meta-copy`, `meta-rename`, `cf-edit`, `cfe-borrow` registration/merge, `skd-edit`, `subsystem-edit`, `subsystem-compile` registration, `interface-edit`, `role-edit`, `add-template` and `add-help` retains the input CRLF/LF style and uses Configurator's compact empty tags (`<Tag/>`). Formatting-only changes should not be repaired by a global replacement that can alter literal XML in comments or CDATA.

On Windows run the shipped `.ps1` entry points with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <script>.ps1 …`: with the default Restricted policy Windows PowerShell 5.1 refuses a plain `-File` run ("running scripts is disabled on this system"), and the flag is a per-process fix that changes no machine setting. On Linux / macOS run the same `.ps1` with PowerShell 7 — `pwsh -NoLogo -NonInteractive -File <script.ps1> …`, same parameters (PowerShell 7 is in the 1commerce container images). [runtime-selection.md](docs/runtime-selection.md) lists the nine commands that also have a Python entry point and the Windows-only tools (`db-*`, `cfe-update-from-bin`, `epf-build` / `epf-dump`, `mxl-render`, `web-*.ps1`) with their Linux replacements. A missing runtime never permits hand-editing metadata XML.

## Logical addressing and optional preview

`tools/_common/Invoke-1CEdit.ps1` accepts logical addresses, emits a unified diff and can preview its own script writes. Before using the wrapper, read [edit-preview.md](docs/edit-preview.md) for arguments, rollback boundaries and `METADATA_PREVIEW` modes.

Default `auto`: preview only a `-Force` re-compile that replaces an existing artifact whole; every other write applies immediately, and a DSL generation is reviewed through its definition JSON (*Plan unit* above). Native deletion gates (`-DryRun`, then `-Force`) and validation always remain. Direct tool invocation is valid; name a preview on `Metadata tooling:` only when it ran. Do not stash or commit another person's changes to force a preview.

## Dispatch Strategy

Delegate to the **`1c-metadata-manager`** subagent (`.cursor/agents/metadata-manager.md`, or the installed agents directory of the active tool) by the countable criteria of `.cursor/rules/subagents.mdc → Delegation principle` alone; the active model profile tunes only how eagerly. Work on one object — a lookup, a validation, or a create → validate → fix run, however many steps — does not meet them by itself: identify its domain in the table below, read that doc and follow it. The brief carries the plan (*Plan unit* above), object names, types and the business context; the subagent reads the domain docs itself.

## Task Domain Table

**Single-doc discipline:** read **only** the one doc row matching the exact mutation you are about to run (for docs over 20 KB, read only the needed section). Never scan `docs/`, never load `docs/CHANGELOG.md`, **never** read skill script source code (`tools/**/*.ps1`, `tools/**/*.py` — they are CLI tools to invoke via shell, not reference docs; if shell is unavailable, skip running them and report unrun), and **never** load mutation docs (`cfe-manage.md`, `meta-manage.md`, `db-manage.md`, `form-compile-dsl.md`) for read-only analysis — use `1c-impact` / `1c-meta-info` / `extension-patterns.md` instead.

| Task domain | Read before the operation |
|---|---|
| Metadata objects — create, edit, copy, rename, analyze, decompile, remove, validate | [meta-manage.md](docs/meta-manage.md) |
| UUID integrity — duplicate identities in an XML dump | [uuid-check.md](docs/uuid-check.md) |
| Managed forms — design, create, edit, analyze, decompile, validate | [form-manage.md](docs/form-manage.md) |
| User-facing layout of a managed form, DCS report variant or MXL print form | `.cursor/skills/1c-form-design/SKILL.md` |
| Managed-form layout patterns — archetypes, naming conventions, advanced patterns | fetch `standards(name="form-patterns")` on `1C-docs-mcp` (server not exposed → `.cursor/rules/help-corpus-retrieval.mdc`) |
| Form-compile DSL reference — full JSON DSL spec for `1c-form-compile`, `--from-object` mode, presets | [form-compile-dsl.md](docs/form-compile-dsl.md) |
| Data Composition Schema (DCS/SKD) — create, edit, analyze, decompile, validate | [skd-manage.md](docs/skd-manage.md) |
| Spreadsheet documents (MXL) — create, decompile, analyze, validate | [mxl-manage.md](docs/mxl-manage.md) |
| Spreadsheet documents (MXL) — PNG sketch of a layout, A4 width estimate (Windows) | [mxl-render.md](docs/mxl-render.md) |
| Roles and access rights — create, edit, analyze, validate | [role-manage.md](docs/role-manage.md) |
| External processors/reports (EPF/ERF) — scaffold, build, dump, validate | [epf-manage.md](docs/epf-manage.md) |
| BSP/SSL registration and commands | [bsp-manage.md](docs/bsp-manage.md) |
| Configuration (CF) and complete dump integrity (CF/CFE) — create, edit, analyze, validate | [cf-manage.md](docs/cf-manage.md) |
| Extensions (CFE) — create, borrow, diff, patch, transfer, validate, update/import from binary `.cfe` (auto-name verified on `1cv8`; pass `-Extension` for `ibcmd`) | [cfe-manage.md](docs/cfe-manage.md) |
| Vendor support state — "на замке", editability, off-support | [support-manage.md](docs/support-manage.md) |
| XDTO packages — analyze, create from XSD, export, edit, validate | [xdto-manage.md](docs/xdto-manage.md) |
| Databases — create, run, load, dump, isolated `.build/` snapshot (`db-fetch`), DT backup, extensions in the infobase | [db-manage.md](docs/db-manage.md) |
| Subsystems — create, edit, analyze, validate | [subsystem-manage.md](docs/subsystem-manage.md) |
| Command interface — edit, validate | [interface-manage.md](docs/interface-manage.md) |
| Templates/layouts management — add, remove | [template-manage.md](docs/template-manage.md) |
| Help pages — add, manage | [help-manage.md](docs/help-manage.md) |
| SSL/BSP subsystems patterns | `standards(name="dev-standards-architecture") §4` + `.cursor/skills/mcp-1c-tools/docs/1c-ssl-mcp.md` |
| Query writing — compose new queries from scratch | [query-writing.md](docs/query-writing.md) |
| Query optimization | [query-optimization.md](docs/query-optimization.md) |
| Web publishing — publish, unpublish, status, smoke test | [web-manage.md](docs/web-manage.md) |
| Unpack / rebuild CF, CFE, EPF binaries and `.efd` distributions without 1C platform | [v8unpack-cf.md](docs/v8unpack-cf.md) → standalone skill `v8unpack-cf` |

**If the task spans multiple domains**, load only the exact doc(s) for the mutations in scope — never preload unrelated domain docs "to be safe".
