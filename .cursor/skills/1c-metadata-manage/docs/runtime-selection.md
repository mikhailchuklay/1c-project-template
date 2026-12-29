# Runtime selection

The skill runs on Linux: developer workplaces and agent containers. Windows is not supported (`docs/linux-compat.md` of the template).

Every tool ships as a PowerShell 7 script. Run it as `pwsh -NoLogo -NonInteractive -File <script>.ps1 …`; the validators an edit tool launches after a write start under the same host. `pwsh` is part of the 1commerce container images (`onec-agent-cursor`, `onec-desktop`).

**Nine commands have a Python entry point.** These are the only shipped Python commands; `tools/_common/dev_env.py` and `tools/1c-web-ops/scripts/web_common.py` are shared helpers.

| Tool directory | PowerShell | Python | Notes |
|---|---|---|---|
| `1c-form-scaffold/scripts/` | `form-add.ps1` | `form-add.py` | creates a managed form (scalar registration + descriptor + `Ext/Form.xml` + module) |
| `1c-form-scaffold/scripts/` | `remove-form.ps1` | `remove-form.py` | `-DryRun` first, a real deletion needs `-Force`; references from other files need `-CleanReferences` too |
| `1c-form-compile/scripts/` | `form-compile.ps1` | `form-compile.py` | form DSL → `Form.xml` |
| `1c-meta-edit/scripts/` | `meta-edit.ps1` | `meta-edit.py` | `add-form` is refused in both runtimes — use `form-add` |
| `1c-meta-validate/scripts/` | `meta-validate.ps1` | `meta-validate.py` | also the mandatory post-edit check `meta-edit` runs |
| `1c-web-ops/scripts/` | — | `web-publish.py` | local Apache publication; requires a preinstalled compatible Apache and 1C web extension |
| `1c-web-ops/scripts/` | — | `web-info.py` | publication and managed-process status |
| `1c-web-ops/scripts/` | — | `web-stop.py` | stops only a verified managed Apache process |
| `1c-web-ops/scripts/` | — | `web-unpublish.py` | `-DryRun` first, `-Force` for removal; scoped publications only |
| every other tool under `tools/` | `*.ps1` | none | `pwsh` only |

Rules:

- The five metadata ports need `lxml`; the four web scripts use the standard library ([web-manage.md](web-manage.md)). `tools/tests/python-ports-regression.py` checks the metadata ports' parity and the command inventory, `tools/tests/web-python-regression.py` — the web operations with mocked process calls; it does not certify a live Apache/1C deployment.
- **Infobase operations and external processors have no script here**: [db-manage.md](db-manage.md), [epf-manage.md](epf-manage.md) name the Linux tools.
- The upstream package `Nikolay-Shirokov/cc-1c-skills` ships more Python variants. They are not covered by our tests and local fixes: do not install them automatically and do not copy them over the scripts here ([`NOTICE.md`](../NOTICE.md)).

**A missing runtime does not unlock hand-editing.** When `pwsh` is not available, that is a blocked task, not an exception to the Hard rule: say so in one line and stop, or install `pwsh`.
