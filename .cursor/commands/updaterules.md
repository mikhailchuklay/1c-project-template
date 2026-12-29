---
description: "Update agent rules from 1c-project-template (https://github.com/mikhailchuklay/1c-project-template)"
---

# /updaterules — sync rules from project template

**Source of truth for this command:** [mikhailchuklay/1c-project-template](https://github.com/mikhailchuklay/1c-project-template) (`master` by default).

Projects created from this template should **not** run `comol/ai_rules_1c` `install.ps1 update` as the primary path — that installer expects the `content/` layout of `ai_rules_1c` and will miss template overlays (1commerce rules, `rlm-tools-bsl`, `v8std`, `dev-standalone`, cfe-validate checks 22–23, section 2а/2c keys of `.dev.env.example`).

## What is synced

From the template clone into the **current project**:

- `.cursor/rules/**`
- `.cursor/skills/**` except `1c-platform-tools*` (those come from the IDE extension)
- `.cursor/agents/**`
- `.cursor/commands/**`
- `AGENTS.md`
- `.dev.env.example`
- `docs/headless-agent.md`
- `tools/update-from-template.ps1` (the script updates itself)
- `tools/deploy-extension.sh`, `tools/designer-batch.sh`, `tools/stand-load-guard.sh`, `tools/agent-monitor.sh` and `tools/dev-standalone/**` (extension load, Designer batch checks and the architect's agent monitor used by the rules)
- `tools/check-bsl-calls.py` and `tools/lists/bsl-global-names.txt` (fast call check required by `headless-agent.mdc` §5)
- `tools/mcp-code-check.py` (call of `check_1c_code` / `review_1c_code` with the module text, part-by-part coverage report; required by `mcp-policy.mdc` for a working copy the checker does not see and on a lost MCP session)
- `tools/ordinary-form.py` (local `Form.bin` unpack / verified build for projects without a code-index MCP, `v8unpack-cf` skill)
- `.gitattributes` — only when the project has none; an existing one is never overwritten, a difference is reported for a manual merge

Executable bit: for every synced file that is `100755` in the template (shell scripts in `tools/`, `qa-testclient.sh`), the script sets `+x` in the project git index (`update-index --chmod=+x`, new files — `git add --chmod=+x`). On Windows git records copied files as `100644`, and Linux agents/containers then cannot run them. Commit the resulting mode changes together with the sync.

Stamp file written: `.rules-template-sync.json` (protocol `template-sync/1.x`, URL, ref, commit, time; no local paths). A major protocol mismatch between the stamp and the script prints a warning.

## Check only (`--check`)

`bash tools/update-from-template.sh --check` (PowerShell: `-Check`) changes nothing: it compares `commit` in `.rules-template-sync.json` with the head of the template ref (`--ref`, else `RULES_TEMPLATE_REF`, else `ref` from the stamp, else `master`) via `git ls-remote` and a shallow fetch into a cache. Exit code 0 — up to date; 1 — behind (commit count and the `CHANGELOG-TEMPLATE.md` entries marked `[несовместимо]`/`[безопасность]` since the project's version); 2 — error. When and who syncs: `docs/headless-agent.md`, section «Обновление правил из шаблона» — feature-task agents never run the sync themselves.

`--report FILE` (`-Report`) writes `owned <path>` for every template-owned file and `skip <path> <reason>` for a local edit left in place; the template's auto-sync (`consumers.json`, `.github/workflows/template-sync.yml`) merges only when every changed path is owned and nothing was skipped.

## What is preserved

- `.dev.env`, `memory.md`, `USER-RULES.md`, `LLM-RULES.md` (project-owned; a project without `LLM-RULES.md` can copy the empty starter from the template root)
- `.cursor/mcp.json`
- `src/`, `build/`, `openspec/specs/`, `openspec/changes/` (except READMEs if you copy docs manually)

## Steps

1. Confirm the project root contains `.cursor/rules` (template-based project). If the project was installed only via `ai_rules_1c` `install.ps1 init` and never used this template, ask before overwriting.

2. Optional overrides in `.dev.env` (create keys if missing):

```env
RULES_TEMPLATE_URL=https://github.com/mikhailchuklay/1c-project-template.git
RULES_TEMPLATE_REF=master
```

3. From the project root run:

```powershell
# Prefer the script already in the project; if missing, fetch once from template:
if (-not (Test-Path .\tools\update-from-template.ps1)) {
    $tmp = Join-Path $env:TEMP '1c-project-template-bootstrap'
    if (-not (Test-Path (Join-Path $tmp '.git'))) {
        git clone --depth 1 https://github.com/mikhailchuklay/1c-project-template.git $tmp
    } else {
        git -C $tmp pull --ff-only
    }
    New-Item -ItemType Directory -Force -Path .\tools | Out-Null
    Copy-Item "$tmp\tools\update-from-template.ps1" .\tools\update-from-template.ps1 -Force
}

powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\update-from-template.ps1
```

On Linux / macOS use the POSIX twin (or `pwsh -NoLogo -NonInteractive -File tools/update-from-template.ps1` where PowerShell 7 is installed, as in the 1commerce container images) — same file set, same flags in `--kebab-case`:

```bash
[ -f tools/update-from-template.sh ] || {
    tmp="${TMPDIR:-/tmp}/1c-project-template-bootstrap"
    [ -d "$tmp/.git" ] && git -C "$tmp" pull --ff-only || git clone --depth 1 https://github.com/mikhailchuklay/1c-project-template.git "$tmp"
    mkdir -p tools && cp "$tmp/tools/update-from-template.sh" tools/
}
bash tools/update-from-template.sh            # --check, --dry-run, --skip-agents-md, --skip-dev-env-example, --report FILE
```

Dry-run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\update-from-template.ps1 -DryRun
```

Skip overwriting `AGENTS.md` / `.dev.env.example`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\update-from-template.ps1 -SkipAgentsMd -SkipDevEnvExample
```

4. After sync:

- Diff `AGENTS.md` if the project had local edits — merge back anything project-specific into `USER-RULES.md` or contribute to the template.
- If `.dev.env.example` gained new keys (the script lists them), copy them into `.dev.env`. Legacy `CONFIG_STORAGE_*` keys: `CONFIG_STORAGE_ENABLED=true` + `CONFIG_STORAGE_URL` → `REPOSITORY_PATH`, `CONFIG_STORAGE_USER` / `CONFIG_STORAGE_PASSWORD` → `REPOSITORY_USER` / `REPOSITORY_PASSWORD`; then delete the old keys. The repository question is asked once at project init only (`TEMPLATE.md` §2).
- Reload the Cursor window if slash commands look stale.

## Not in scope

Refreshing the template itself from `comol/ai_rules_1c` — that is a **template maintainer** task (`install.ps1` / export into the template repo), not a per-project `/updaterules`.
