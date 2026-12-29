# 1C Database Manage — Connection Parameters and Infobase Operations

How an agent creates, updates, dumps and loads an infobase on Linux. The template has no infobase scripts of its own in this skill: the vendor's `db-*` PowerShell scripts drive `1cv8.exe` on Windows and are not part of it (`docs/linux-compat.md` of the template).

| Need | Tool |
|---|---|
| Create, copy, drop, restore an infobase; clusters, sessions, web publications, configuration repositories | **Devbox MCP** (`infobase_*`, `cluster_*`, `session_*`, `web_*`, `storage_*`) |
| Files ↔ infobase for a **file** infobase | **`ibcmd`** (`{PLATFORM_PATH}/ibcmd`), no display needed |
| Files ↔ infobase for a **server** infobase; external processors | **vanessa-runner** — MCP `vrunner`, or the CLI under `xvfb-run -a` |
| Designer batch command that neither of them covers; a base bound to a repository | **`tools/designer-batch.sh -- /Команда …`** |

Order of preference, `VRUNNER_*` variables and known defects of each tool — `.cursor/rules/headless-agent.mdc` §2а and `docs/headless-agent.md → Инструменты базы и хранилища`. A direct `1cv8` call without the wrapper is forbidden: it takes the person's display and waits for dialogs.

## Integration with configuration synchronization

Read `.cursor/rules/config-sync-contract.mdc` for transfer scope, object lists vs file lists, baseline handling and failure boundaries. `/loadfrom1cbase` orchestrates directory refresh; `/update1cbase` orchestrates load, checks and database apply; `/deploy-and-test` inherits that sequence. When a database update is already requested, continue from a successful load through the required checks to the apply; do not stop to offer the already requested next stage. Keep load and apply separate, with one executor per stage and the same infobase, extension and source root throughout.

---

## Part 1: Connection parameters

**`.dev.env` is the single source of truth**: `PLATFORM_PATH`, `INFOBASE_KIND`, `INFOBASE_PATH`, `IB_USER`, `IB_PASSWORD`, `EXPORT_PATH`, `EXTENSIONS_PATH`, `EXTENSION_NAME`, `REPOSITORY_*`, `INFOBASE_ROLE`. The wrappers in `tools/` read it themselves; `ibcmd` gets the values as arguments from the calling command. The skill's own XML tools read from it `SUPPORT_GUARD`, `NEW_OBJECT_POSITION`, `EXPORT_PATH` and `V8_XSD_PATH`.

`.v8-project.json` is an optional fallback of the vendored XML tools, not created by the installer. Its live keys are the ones without a `.dev.env` counterpart:

| Key | Used by |
|---|---|
| `devPrefix` (string[]) | `cfe-transfer`: tells own objects from vendor ones, disambiguates transferred method names |
| `cfeTransfer` (object: `insertComment`, `deletion`, `addDevPrefix`, `createRegions`, `regions`, with optional `vendor` / `own` overrides) | formatting of `cfe-transfer -Mode transfer` |
| `editingAllowedCheck` | support-guard reaction when `SUPPORT_GUARD` is empty |

Rules for every launch:

- Pass **absolute** paths. `ibcmd` resolves a relative `--db-path` from its own data directory, not from the project.
- `ibcmd` works with a file infobase through `--db-path=<dir>`. For a server infobase it needs direct DBMS access, which an agent does not have: use vanessa-runner or the wrapper.
- Give each `ibcmd` run its own `--data=<task dir>` when several runs may overlap.
- One batch command per Designer launch: the platform executes only the last one and still reports success.
- `INFOBASE_ROLE` must be `dev` or `test` for anything that writes. The wrappers check it (`tools/lib/dev-env-guard.sh`); before a direct `ibcmd` write run `tools/dev-env-check.sh` and stop on a refusal.
- Never echo a password; mask `/P` and `--password` in reports.
- Dumps, `.dt` and `.cf` go to `~/scratch/<task>/`, not into the repository and not into `/tmp` (`workspace-hygiene`).

---

## Part 2: Operations

In the examples `$IBCMD` is `{PLATFORM_PATH}/ibcmd`, `$IB` the absolute path of a file infobase. Add `--user="$IB_USER"` (and `--password=…`) when the base has users, `--extension="<name>"` for an extension.

### 1. Create Infobase

A server or shared test base — Devbox MCP `infobase_create` / `infobase_deploy` (from a template or a `.dt`). A throwaway file base:

```bash
"$IBCMD" infobase create --db-path="$IB" --create-database
"$IBCMD" infobase create --db-path="$IB" --create-database --restore="$SCRATCH/base.dt"
"$IBCMD" infobase create --db-path="$IB" --create-database --load="$SCRATCH/config.cf" --apply --force
```

### 2. Run 1C:Enterprise

Managed forms — the test client of QA MCP (`.cursor/rules/qa-testclient.mdc`). Ordinary forms, printing, external processors — `tools/thick-client-check.sh` (skill `1c-thick-client-test`). Do not start a client by hand.

### 3. Update Database Configuration

```bash
"$IBCMD" infobase config apply --db-path="$IB" --force                       # main configuration
"$IBCMD" infobase config apply --db-path="$IB" --force --extension="<name>"
xvfb-run -a vrunner infobase update [--target "<extension>"]                 # server infobase
```

- Without `--dynamic=…` the update needs exclusive access. `--session-terminate=force` ends open sessions: `dev` / `test` bases only. `prompt` waits for a person — never in an unattended run.
- Update extensions one by one, by name.
- **Exit code 0 is not proof.** Read the log: `Неверное свойство объекта метаданных`, `Неизвестное имя типа`, `Для работы с конфигурацией необходима версия платформы не меньше …` and `Ошибка [при] обновлени… конфигурации базы данных` mean the database configuration is not the one that was asked for.
- A successful update does not prove the extension is applicable: `/update1cbase` Step 2c (`/CheckModules`, then `/CheckCanApplyConfigurationExtensions`) runs between load and apply.

### 4. Dump Configuration to CF

```bash
"$IBCMD" infobase config save --db-path="$IB" [--extension="<name>"] "$SCRATCH/config.new.cf" \
  && test -s "$SCRATCH/config.new.cf" && mv "$SCRATCH/config.new.cf" "$SCRATCH/config.cf"
tools/designer-batch.sh --timeout 1800 -- /DumpCfg "$SCRATCH/config.cf" [-Extension "<name>"]   # server infobase
```

Delete a leftover `*.new.*` before the run: an old file must not pass for the result. The Designer wrapper does this check itself (`.cursor/rules/designer-batch-checks.mdc → The verdict is three signals`).

### 5. Load Configuration from CF

> Loading a CF **completely replaces** the configuration. Ask for confirmation, and take a rollback point first (section 9).

```bash
"$IBCMD" infobase config load --db-path="$IB" [--extension="<name>"] "$SCRATCH/config.cf"
```

Server infobase: `vrunner` `cf_load`, or `cfe_load` with the option that skips the database update and an explicit extension name. Then checks and section 3.

### 6. Dump Configuration to XML

| Mode | `ibcmd` | Designer |
|---|---|---|
| Full | `infobase config export --db-path="$IB" "$DIR"` | `/DumpConfigToFiles "$DIR"` |
| Changes since the last dump | `infobase config export --db-path="$IB" --sync "$DIR"` | `/DumpConfigToFiles "$DIR" -update` (never `-force`) |
| Selected objects | `infobase config export objects <Имя1> <Имя2> --out="$DIR" --db-path="$IB"` | `/DumpConfigToFiles "$DIR" -listFile "<list>"` |
| All extensions | `infobase config export all-extensions "$DIR" --db-path="$IB"` | one run per extension |

- Selected objects are **metadata names**, not file paths.
- "Changes" needs `ConfigDumpInfo.xml` in the directory. Without it make a deliberate full dump; a dump made by another platform version is a full re-dump too, so say it before running.
- `/DumpConfigToFiles … -configDumpInfoOnly` refreshes only the baseline and does not show that the files match the infobase.
- Check the destination for uncommitted edits before the run. For a read-only comparison dump into an isolated directory (section 12), never over `src/`.
- `-Format Plain` does not exist on platform 8.5.4+.

### 7. Load Configuration from XML

> A full load **replaces the entire configuration**. With `INFOBASE_ROLE=dev`/`test` the role is the confirmation (`dev-standards-env.mdc` §1) — do not ask again; `prod` is refused. First make sure the infobase has no changes absent from the sources (`config-sync-contract.mdc`); if it has, ask.

```bash
# full
"$IBCMD" infobase config import --db-path="$IB" [--extension="<name>"] "$SRC"
# listed files only: paths relative to --base-dir, one per line on stdin
"$IBCMD" infobase config import files --db-path="$IB" --base-dir="$SRC" [--extension="<name>"] <"$LIST"
```

Ready wrappers for a file infobase: `tools/load-objlist-config.sh`, `tools/load-objlist-extensions.sh`, `tools/deploy-extension.sh [--full | --list FILE]`. A base bound to a repository: `tools/designer-batch.sh --load --repository -- /LoadConfigFromFiles <src> -listFile <list> [-Extension <name>]`, captured objects only. The release gate builds the list itself: `tools/release-gate.sh --load`.

What a partial load does **not** do — resolve it before the run instead of reporting a complete deployment:

- **Support settings.** `Ext/ParentConfigurations.bin` and `Ext/ParentConfigurations/*` apply only in a full load. Keep them out of a partial list. `ConfigDumpInfo.xml` is not a source file either.
- **Deletions.** A deleted object description is applied only when its owner (`Configuration.xml` or the parent object) is in the list and no longer names it in `ChildObjects`. A deleted module or `Ext/` file stays in the base until a full load.
- **Silent rejections.** Scan the log after exit code 0 (section 3): the platform drops metadata it does not accept and still reports success.
- **`Configuration.xml` in the list** makes the platform read every object file of the directory, so one unlisted broken file fails the load. Run `cfe-validate` on an extension first.
- **Repository messages.** «текущая конфигурация помещена в хранилище» — a full load is impossible, capture the objects and load partially. «… не захвачен в хранилище» — capture that object (the root «Конфигурация» to add or remove a top-level object). «Соединение с хранилищем конфигурации не установлено» — `REPOSITORY_*` or the server.

An empty list is an error, not a full load.

### 8. Load Changes from Git

Build the list from Git, look at it, then load it as in section 7:

```bash
git -c core.quotepath=off diff --no-renames --name-status <base>..HEAD -- src/cf     # what changed, deletions included
```

Drop deletions, `ConfigDumpInfo.xml` and support files from the list, add the XML description of the nearest object for files inside its `Ext/` (`tools/lib/load-list.sh` does it for the main configuration), make the paths relative to the source root. Uncommitted work: add `git diff --name-status` and `git ls-files --others --exclude-standard`. A change set that consists only of deletions cannot be loaded partially.

### 9. Dump Infobase to DT (backup / rollback point)

```bash
"$IBCMD" infobase dump --db-path="$IB" "$SCRATCH/base.new.dt" \
  && test -s "$SCRATCH/base.new.dt" && mv "$SCRATCH/base.new.dt" "$SCRATCH/base.dt"
tools/designer-batch.sh --timeout 3600 -- /DumpIB "$SCRATCH/base.dt"      # server infobase
```

A `.dt` holds the configuration **plus data**, settings and users. The rule of section 4 about old files applies here too. Take it before any irreversible operation: section 10, a CF load over an existing base, a risky update, a platform upgrade. Check `df` first.

### 10. Load Infobase from DT

> **Irreversible.** The infobase is completely overwritten — configuration *and* all data.

1. Offer a dump of the current state (section 9): without it there is nothing to roll back to.
2. Ask for **explicit confirmation** that data and configuration will be overwritten.
3. Only then run it.

```bash
"$IBCMD" infobase restore --db-path="$IB" "$SCRATCH/base.dt"
```

Server infobase: Devbox MCP `infobase_load-dump`. No update afterwards: the snapshot is already consistent. A busy base refuses the load — end the sessions (`dev` / `test` only) and retry. To change the configuration without data use sections 5 and 7.

### 11. Extensions in the Infobase

Extension **sources** are [cfe-manage.md](cfe-manage.md). In the infobase:

```bash
"$IBCMD" infobase config extension list --db-path="$IB"                                  # names and properties
"$IBCMD" infobase config extension update --db-path="$IB" --name="<name>" --safe-mode=no
tools/designer-batch.sh -- /CheckCanApplyConfigurationExtensions -Extension "<name>"
tools/designer-batch.sh -- /DeleteCfg -Extension "<name>"
```

- Properties of `extension update`: `--safe-mode`, `--active`, `--unsafe-action-protection`, `--used-in-distributed-infobase` (`yes` / `no`), `--scope=infobase|data-separation`, `--security-profile-name`. Read the list again afterwards: the exit code does not prove the value stuck. For a server infobase — Devbox MCP `infobase_extensions`, `infobase_extension-install`.
- **An extension that first reaches an infobase through a load comes up in safe mode**, and its interception of object modules is then refused silently. Check the property before testing.
- Any line in the applicability log is a refusal: some arrive with exit code 0.
- **Never pass an empty name.** `/DeleteCfg -Extension ""` exits 0 and deletes the **first** extension of the list (`.cursor/rules/designer-batch-checks.mdc → Never run these switches`); the wrapper refuses it.
- Deleting an extension deletes its data. Name the extension, get the confirmation, offer section 9 first.

### 12. Isolated Infobase Snapshot

To compare the infobase with the sources without touching them, dump into the ignored build directory:

```bash
mkdir -p .build/snapshots/cf && printf '*\n' > .build/.gitignore
"$IBCMD" infobase config export --db-path="$IB" "$PWD/.build/snapshots/cf"
diff -rq src/cf .build/snapshots/cf
```

An extension goes to `.build/snapshots/cfe/<name>`. Dump into an empty directory: objects deleted in the base would otherwise linger. A snapshot of a large configuration belongs in `~/scratch/<task>/` and is deleted with the task.

---

## Update retry discipline — mandatory for load / update operations

Failures of sections 3, 5, 7 and 8 are handled **iteratively**, mirroring `.cursor/commands/update1cbase.md → Update retry loop`:

1. **Log after every attempt, success or not.** A diagnostic line is a failed attempt even with exit code 0. Classify the platform's **success phrases first** (`Ошибок не обнаружено`, `Предупреждений: 0` contain the same word stems). Order and pattern list — `.cursor/rules/designer-batch-checks.mdc → The success-phrase trap`.
2. **Terminate a hung run before retrying.** A dead-but-alive Designer holds the configuration lock and every next attempt fails with `База данных заблокирована`. Stop only the process this run started; never kill all `1cv8` processes. A lock that survives your process is foreign — report it.
3. **Fix before retry.** Re-running against unchanged sources is forbidden. After a failed **load** restart from the load, not from the apply: the half-loaded state is not trustworthy.
4. **Budget per pass.** One initial attempt and up to `FIX_MAX_RETRIES` retries after a fix. On exhaustion report the last log fragment, the fixes made between attempts and the remaining error. A failed update is never reported as done.
