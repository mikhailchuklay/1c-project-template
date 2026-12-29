# repo-ops — Operation Reference

Every repository operation runs through the Designer wrapper, one batch command per launch:

```bash
tools/designer-batch.sh -- /ConfigurationRepository<Команда> [-Extension "<Имя>"] …
```

The wrapper takes the platform, the infobase and the repository connection from `.dev.env` (`PLATFORM_PATH`, `INFOBASE_*`, `REPOSITORY_PATH`, `REPOSITORY_USER`; the password — `~/.secrets/storage-password` or `REPOSITORY_PASSWORD`), hides passwords, runs on its own display, limits the time and gives the verdict. Never pass `/ConfigurationRepositoryF|N|P` in the arguments: the wrapper refuses them. A second repository — `--repository-path` / `--repository-user`, not an edit of `.dev.env`. `ibcmd` has no repository mode. Fallback — `xvfb-run -a vrunner …` (`.cursor/rules/headless-agent.mdc` §2а).

An **extension repository** needs `-Extension "<Имя>"` in every command.

## Object list

`lock`, `update`, `commit` and `unlock` take `-Objects <file>`: a UTF-8 XML file with exact full names in Russian. Without `-Objects` the platform applies the command to the **whole configuration** — never run it that way.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Objects xmlns="http://v8.1c.ru/8.3/config/objects" version="1.0">
  <Object fullName="Справочник.Номенклатура" includeChildObjects="false"/>
  <Object fullName="Документ.ЗаказКлиента.Форма.ФормаДокумента" includeChildObjects="false"/>
</Objects>
```

The root is its own element, `<Configuration includeChildObjects="false"/>`, and is listed alone when a top-level object is added. The root with `includeChildObjects="true"` is the whole configuration: forbidden. Write the file into the task directory. What to name:

| You change | Name in the object list |
|---|---|
| An attribute, tabular section, dimension, resource or module of an object | the object itself: `Справочник.Контрагенты` — a part of an object is not a repository object |
| An existing form, template or command | that object: `Справочник.Контрагенты.Форма.ФормаЭлемента` |
| A new form, template or command | its owner; at commit name the new object too |
| A new top-level object | the root alone: `Конфигурация` (the object does not exist yet, so it cannot be locked); at commit name the root and the new object |

`includeChildObjects="true"` extends an entry to its forms, templates and commands.

`INFOBASE_ROLE=prod`: only the reading commands (report, dump) run, the wrapper refuses the rest ([repo-sdlc.md → Boundaries](repo-sdlc.md#boundaries)).

## Operations

### status — connectivity check and latest version

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryReport "$TASK/head.txt" -NBegin -1 -ReportFormat txt
```

The cheapest full check of the chain platform → infobase → repository → credentials. Run it first in a session and after any failure before retrying.

### history — version report

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryReport "$TASK/history.txt" -NBegin 120 -NEnd 140 [-GroupByObject | -GroupByComment] -ReportFormat txt
```

Without bounds it reports the full history; on a long-lived repository prefer explicit bounds. Read the report file for targeted analysis instead of pulling it into the context.

### audit — history quality audit (offline)

```bash
pwsh -NoLogo -NonInteractive -File skills/1c-repository-manage/tools/1c-repo-ops/scripts/repo-history-audit.ps1 -ReportFile "$TASK/history.txt" [-TicketPattern "[A-Z][A-Z0-9]+-\d+"] [-ApprovedTasksFile "approved.txt"] [-Since "01.12.2026"] [-BeginVersion 10] [-EndVersion 50] [-MassThreshold 100] [-MarkdownOut "audit.md"] [-Json] [-FailOnFindings]
```

Needs neither the platform nor a repository connection, only a report with the default version grouping.

Parses **both** Russian `/ConfigurationRepositoryReport` formats — plain text (`-ReportFormat txt`, the `history` command above) and internal MXL spreadsheet text (`{"#","..."}`, produced when `-ReportFormat txt` is omitted). Unrecognized or truncated reports fail with exit `1` instead of silently reporting zero findings. When `-Since "dd.MM.yyyy"` is passed, versions whose `Дата создания` is missing or cannot be parsed stay in the audited set (fail-open) so unparseable entries are not silently dropped.

Checks:

- `empty_comment` — version committed with an empty comment.
- `missing_ticket` — non-empty comment without a task key matching `-TicketPattern` (default `[A-Z][A-Z0-9]+-\d+`; pass `-TicketPattern ""` to disable).
- `deleted_objects` — version deletes metadata objects (`Удалены`).
- `different_authors_consecutive` — same object touched by different authors in consecutive versions touching that object (e.g. `v4 Автор Б -> v6 Автор В`), flagging potential silent overwrites. Versions touching `>= -MassThreshold` objects (default `100`, e.g. initial repository creation or vendor update; `0` disables) are recorded as informational `mass_version` notices and excluded from author-collision checks.
- `unapproved_ticket` / `missing_approved_ticket` (optional, `-ApprovedTasksFile`) — compares committed ticket keys against a UTF-8 list of approved tasks (one per line, `#` comments ignored).

Exit codes: `0` = parsed and audited (or zero findings under `-FailOnFindings`); `1` = argument / file / parse error; `2` = findings detected (only with `-FailOnFindings`). `-Json` prints pure machine-readable JSON, `-MarkdownOut <file>` writes a Markdown report. Adapted from `vgtitov/bsl-ai-toolkit v2.10.0` (MIT; [NOTICE.md](../NOTICE.md)).

### diff — local main configuration vs repository version

```bash
tools/designer-batch.sh --repository -- /CompareCfg -FirstConfigurationType MainConfiguration -SecondConfigurationType ConfigurationRepository -SecondVersion <N> -ReportType Brief -IncludeChangedObjects -IncludeDeletedObjects -IncludeAddedObjects -ReportFormat txt -ReportFile "$TASK/diff.txt" [-Objects "$TASK/objects.xml"]
```

Use before `commit` to verify the change set matches the plan, and before `lock` to see whether local copies are stale. `-SecondVersion` is mandatory («Не указана версия хранилища»): take the head number from `status`. The infobase must be bound to this repository, otherwise the platform answers «Конфигурация 'Конфигурация хранилища' недоступна»; `status`, `history` and `dump` work from any infobase.

### lock — take objects for editing

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryLock -Objects "$TASK/objects.xml" -revised
```

`-revised` updates the objects to the repository head before locking (recommended: a stale copy invites a merge at commit). The lock is **not atomic** — read the log per object:

- «Объект захвачен для редактирования другим пользователем: …» — a conflict (Safety invariant 3). The other objects of the list **are** held by you.
- Nothing is printed for objects you already hold.
- Objects received from the repository — [Received objects](#received-objects).

### update — refresh local copies from the repository

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryUpdateCfg -Objects "$TASK/objects.xml" [-v 135] [-revised]
```

Without `-v` — the head. After an update that changed objects the database structure may need `/update1cbase`. A log without the repository operation block means the infobase is probably not bound; on an unbound infobase this command **replaces the whole configuration**, so check the binding with `diff` first.

A full configuration refresh (no `-Objects`) runs only at the user's explicit request: in the background, with `--timeout` sized for tens of minutes and the exit code written to a file.

### commit — put changes into the repository

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryCommit -Objects "$TASK/objects.xml" -comment "TASK-123: добавлен реквизит Артикул" [-keepLocked]
```

The comment is mandatory: task reference plus what changed. A multi-line comment is a repeated `-comment` key, one per line. `-keepLocked` keeps the lock for continued work. Commit only verified objects (`verification-gates.md`) — a commit is visible to the whole team at once, and only the ones that changed since the previous commit.

Check with `status` that a new version appeared: unchanged objects create none. A failed commit gets a bare «Ошибка помещения изменений объектов в хранилище», the same for every cause. Check: locked by you? held by someone else? commit right? repository moved?

### unlock — release locks

```bash
tools/designer-batch.sh -- /ConfigurationRepositoryUnLock -Objects "$TASK/objects.xml"
```

Releases **own** locks on unchanged objects. «Объект не захвачен для редактирования» is a no-op. Objects with local changes refuse the whole call («Объект '…' был изменен»): commit them, or discard them with `-force` under the gate below. Another user's lock is not released in batch mode, not even with `-force` by a repository administrator, although the platform reports success.

After a forced unlock the main configuration is rolled back but the **database configuration** still holds the discarded changes: run `/UpdateDBCfg` in a **separate** launch (combined with the unlock it is skipped on 8.3.27). If that update fails, the unlock has already succeeded — do not repeat it. Source files — [repo-sdlc.md → Git checkpoints around repository operations](repo-sdlc.md#git-checkpoints-around-repository-operations).

### dump — export a repository version to CF/CFE

```bash
tools/designer-batch.sh --timeout 1800 -- /ConfigurationRepositoryDumpCfg "$TASK/1.2.3.cf" [-v 135]
```

`.cf` for the main configuration, `.cfe` with `-Extension`. Use for release builds from a fixed repository version instead of the local working copy.

Binding and unbinding are **not** operations of this skill — canon [SKILL.md → Safety invariants](../SKILL.md).

### Received objects

`lock -revised`, `update` and a forced `unlock` bring newer versions into the infobase; the log names the received objects. Export them into the source tree **before** editing those files — `/getconfigfiles` with that list — and stop first if a file to refresh carries local edits ([repo-sdlc.md → Source files follow the infobase](repo-sdlc.md#source-files-follow-the-infobase)). A received root is not exportable by name: use the incremental `/loadfrom1cbase changes`.

## Force variants — user-approved maintenance only

| Key | Effect |
|---|---|
| `/ConfigurationRepositoryUpdateCfg … -force` | Overwrites locally changed objects with the repository version |
| `/ConfigurationRepositoryCommit … -force` | Commits despite warnings the platform would otherwise stop on |
| `/ConfigurationRepositoryUnLock … -force` | Releases **own** locks **discarding uncommitted changes** |

Both conditions are the user's decision: `REPOSITORY_ALLOW_FORCE=true` in `.dev.env` (never edit it yourself) **and** explicit approval of that specific operation. The wrapper does not check this gate — you do.

## Verdict

Success = wrapper exit code `0` **and** the log confirms the requested objects one by one. Hidden failures arrive with a clean platform exit: «Ошибка работы с хранилищем конфигурации», «Соединение с хранилищем конфигурации не установлено», «Загруженный список объектов пуст», authentication errors. «Объекты, отсутствующие в обеих конфигурациях» — a typo, an infobase behind the repository (`update` first), or a part of an object instead of its owner.

After a timeout of `commit` check `history` before repeating it.

## Failure handling — retry discipline

Same iterative discipline as DB updates (`.cursor/skills/1c-metadata-manage/docs/db-manage.md → Update retry discipline`): read the log → classify → fix the cause → re-run. Typical classes:

| Log evidence | Cause | Action |
|---|---|---|
| «Объект захвачен для редактирования другим пользователем» | Lock conflict | Report the holder to the user; do **not** force-unlock. Objects of the list locked by you stay yours |
| Bare commit failure | Usually objects that were never locked | `lock` the missing objects, re-commit |
| «Конфигурация 'Конфигурация хранилища' недоступна» on `diff` | The infobase is not bound to this repository | Compare from a bound infobase, or `dump` the version and compare the files |
| «Неправильное имя или пароль…» | Wrong repository or infobase credentials | Re-ask the user once, per the `dev-standards-env.md` credential policy |
| «Соединение с хранилищем конфигурации не установлено» | Missing credentials, server down, wrong port (default 1542), server version ≠ platform | Check `REPOSITORY_USER`, then the server and address |
| «Не удалось подключиться к хранилищу» | Wrong `REPOSITORY_PATH` or the path is unavailable | Verify the address with the user |
| Non-zero exit, empty log | License, or another Configurator session holds the infobase | Close your own competing sessions |
| Timeout | Dead network or a stuck run | `status` first, then retry once with a larger `--timeout` |

Two identical failures in a row = stop and report; never loop the same failing call.
