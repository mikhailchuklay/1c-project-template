# MCP server catalog

| Server id | Purpose | Details |
|---|---|---|
| `1c-graph-metadata-mcp` | Neo4j graph: dossier, impact, call graph, usages, business search, extension layers | [1c-graph-metadata-mcp.md](1c-graph-metadata-mcp.md) |
| `1c-code-metadata-mcp` | Metadata and BSL search, navigation, forms, XSD, `verify_xml` | [1c-code-metadata-mcp.md](1c-code-metadata-mcp.md) |
| `1c-syntax-checker-mcp` | BSL Language Server: `syntaxcheck_file` (default), `syntaxcheck` (text fallback) | [1c-syntax-checker-mcp.md](1c-syntax-checker-mcp.md) |
| `1c-code-check-mcp` | 1С:Напарник: `check_1c_code`, `review_1c_code`, AI drafts, ITS, version docs | [1c-code-check-mcp.md](1c-code-check-mcp.md) |
| `1C-docs-mcp` | Platform reference (`docsearch`, `docinfo`), `standards`, `formatspec` | [1C-docs-mcp.md](1C-docs-mcp.md) |
| `1c-ssl-mcp` | БСП / SSL API search | [1c-ssl-mcp.md](1c-ssl-mcp.md) |
| `1c-templates-mcp` | Code templates, memory fallback | [1c-templates-mcp.md](1c-templates-mcp.md) |
| `cognee`, `openviking` *(optional)* | Memory providers | [memory-providers.md](memory-providers.md) |
| `1c-data-mcp` | Live-IB execution over `hs/mcp` | [1c-data-mcp.md](1c-data-mcp.md) |
| `1c-qa` | QA MCP: test manager driving a 1C test client — UI checks under `UI_TESTING` | `.cursor/skills/1c-qa-testing/SKILL.md` |
| `1c-kd20` *(conditional)* | «Конвертация данных» 2.0 exchange rules: matching, authoring, validation by the БСП runtime, registration rules, review of existing rules, optional sandbox checks; read-only EnterpriseData exchange manager checks; profiles and launch strings of the two exchange bases. Installed separately; only for exchange-rule tasks | [mcp-conversion-data20.md](mcp-conversion-data20.md) |
| `edt-mcp` *(conditional)* | Live EDT workspace | [edt-mcp.md](edt-mcp.md) |
| `rlm-tools-bsl` *(project overlay)* | Local SQLite index of a dump: module / object / method lookup, call graph, usages — substitute when the project graph / code servers are not exposed for the contour | [rlm-tools-bsl.md](rlm-tools-bsl.md) |
| `mcp-1c-platform-tools` *(project overlay)* | IPC to the «1C: Platform Tools» IDE extension; use it for `initializeProjectStructure` and for what the user runs from the IDE. **Not** a way to load, update or dump an infobase for the agent: it does not check `INFOBASE_ROLE` in this template — use `db-manage.md` tools | — |
| `v8std` *(project overlay)* | v8std.ru development standards, BSLLS / ACC / EDT diagnostic codes → standard text; not a verification gate | [v8std-mcp.md](v8std-mcp.md) |

### Optional pre-alpha servers

These are experimental projects, separate from the nine main servers above and not required by normal development gates. Client aliases vary; use the tools actually exposed in this session. Read their catalog only for a task that needs them; do not install, start a client, replay UI actions or write conversion files merely to check availability.

| Project / runtime server name | Purpose | Details |
|---|---|---|
| `MCP_Test` / `1C Visual UI Test` | Testing knowledge base, scenario preparation, test-client processes and UI replay | [mcp-test.md](mcp-test.md) |
