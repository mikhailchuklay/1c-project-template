---
name: mcp-1c-tools
description: "Router for non-memory 1C MCP operations: server selection, operation skill and fallback. Load when 1C MCP is exposed; memory-only uses project-memory.md."
---

# MCP tools for 1C — router

Apply `.cursor/rules/tool-policy.mdc` before routing (`.dev.env` `TOOL_*` policy plus callable tools and verified scope). Obligations and typed-error recovery: `.cursor/rules/mcp-policy.mdc`; validator budgets: `.cursor/rules/verification-policy.mdc`; search: `.cursor/rules/mcp-first-search.mdc`; full-cycle playbooks (not quick-fix): `.cursor/rules/tooling-playbooks.mdc`.

**Project scope.** For extensions or a multi-project graph, resolve the base `project_id` / server selector per `.cursor/rules/multi-contour-search.mdc` and pass it on every scoped call; reuse a valid mapping until the workspace or server context changes.

## Need → operation skill

Load the skill for the operation, not this whole catalogue. Each skill lists the exact argument names of its tools and example calls; no schema fetch is needed for a tool it names.

| Need | Skill | Servers |
|---|---|---|
| Analysis search for BSL code (by behaviour, module layout, context members; literal text & exact declarations → `rg`) | `.cursor/skills/1c-code-search/SKILL.md` | graph, code |
| Facts about a metadata object: passport, attributes, tabular-part columns, objects by category or description | `.cursor/skills/1c-meta-info/SKILL.md` | graph, code |
| Callers, usages, event subscriptions, impact, register writers, extension layers | `.cursor/skills/1c-impact/SKILL.md` | graph, code |
| Read forms, form artifacts, XSD / format specs before a form change | `.cursor/skills/1c-form-inspect/SKILL.md` | code, graph, docs |
| Validate changed BSL and metadata XML (Gates 1–3, 5) | `.cursor/skills/1c-validate/SKILL.md` | syntax, checker, code |
| Platform reference, capability check, БСП API, routed standards, ITS, configuration docs | `.cursor/skills/1c-platform-help/SKILL.md` | docs, ssl, checker, code |
| Templates as the base | `.cursor/skills/1c-templates-memory/SKILL.md` | templates |
| Memory recall / save (independent entry point) | `.cursor/rules/project-memory.mdc` | cognee, openviking, templates |
| Run a query or fragment in the live infobase, last event-log error | `.cursor/skills/1c-live-ib/SKILL.md` | data |
| Check behaviour in the 1C interface (thin client): forms, fields, tables, commands, messages | `.cursor/skills/1c-qa-testing/SKILL.md` + `.cursor/rules/qa-testclient.mdc` | qa |
| Create / edit / remove metadata, forms, roles, DCS, MXL, infobases | `.cursor/skills/1c-metadata-manage/SKILL.md` | scripts, not MCP |
| Live 1C:EDT workspace (`USE_EDT=true` only) | `docs/edt-mcp.md`, `.cursor/rules/edt-workflow.mdc` | edt |

## Server catalog
| Server | Doc | Id |
|---|---|---|
| *Project overlay:* project index servers not exposed for the contour, `rlm_start` exposed — local dump search | `docs/rlm-tools-bsl.md` | rlm |
| *Project overlay:* BSLLS / ACC / EDT diagnostic codes or a snippet → development standard (adapted v8std.ru text) | `docs/v8std-mcp.md` | v8std |

The operation table above is sufficient for ordinary routing. Read [server-catalog.md](docs/server-catalog.md) only to identify an unfamiliar server/alias, find a server-specific reference, or select an optional pre-alpha integration. Do not load the whole catalog before a known operation.

## Fallback chain

**Project source** — `.cursor/rules/mcp-first-search.mdc`. Text and counts go to `rg`. For analysis use graph → mapped code → scoped files, skipping unavailable or uncovered routes. Without an eligible index use files immediately. Note the gap once. Multiple roots and selectors — `.cursor/rules/multi-contour-search.mdc`.

**External knowledge** has no interchangeable fallback chain. Select only the relevant eligible provider. Missing templates: disclose no template check; memory: `project-memory.md`; routed standards: `help-corpus-retrieval.md`; validators/live IB: `verification-gates.md`. An unavailable source never proves API absence or a passed check; block dependent design when authoritative facts are missing.

*Project overlays (1c-project-template):* `rlm-tools-bsl` is the availability substitute for the project-index lane only (`docs/rlm-tools-bsl.md`); `v8std` serves diagnostics and the text of development standards (`docs/v8std-mcp.md`); `its_help` counts as ITS only with non-empty `records` (`mcp-policy.md → A.6`); `1c-data-mcp` on a non-anonymous publication (`ibsrv`, Basic) is called through `tools/dev-standalone/Invoke-DataMcp.ps1` (`docs/1c-data-mcp.md`).

Open `docs/<server>.md` once per server per session and only for a mode or response shape the operation skill does not cover; the environment descriptor wins over any document here.
