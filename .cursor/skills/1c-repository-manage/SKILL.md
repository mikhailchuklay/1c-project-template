---
name: 1c-repository-manage
description: "1C configuration repository (хранилище): status, history, diff, lock, update, commit, unlock, dump. Use when REPOSITORY_PATH is set or repository is mentioned."
---

# 1C Repository Manage — Configuration Repository Skill

Use this skill when the project's configuration is **bound to a 1C configuration repository (хранилище конфигурации)** or the task explicitly concerns one.

## Activation — the master switch

`.dev.env` `REPOSITORY_PATH` is the explicit project statement "we work with a configuration repository":

- **`REPOSITORY_PATH` is set** → repository mode is ON for the whole SDLC. Load [docs/repo-sdlc.md](docs/repo-sdlc.md) before the first mutation of configuration objects in the session: metadata edits, config loads and DB updates are constrained by repository locks, and finished work must be committed. Ignoring the binding is a defect — the local edit will either fail to save or diverge from the team's repository. Disconnecting the configuration from the repository is **forbidden** for as long as this mode is on (Safety invariant 5).
- **`REPOSITORY_PATH` is empty** and the user asks to **read** a repository (`status`, `history`, `audit`, `dump`, `diff`) → ask once for the address and credentials, pass them for that call (`--repository-path`, `--repository-user`, the password through the `REPOSITORY_PASSWORD` environment variable) and leave `.dev.env` alone: one history lookup must not switch the whole project to lock-before-edit. The offline report audit (`repo-history-audit.ps1`) does not need a repository connection or 1C platform at all.
- **`REPOSITORY_PATH` is empty** and the user asks for `lock` / `update` / `commit` / `unlock` → ask once for the address and whether the project is developed through this repository. On «да» write `REPOSITORY_PATH` (repository mode is ON from now on) and proceed; otherwise report that these operations belong to repository mode and stop.
- **`REPOSITORY_PATH` is empty** and nothing in the task mentions a repository → this skill does not apply; never ask about it up front.

Parameter canon (classes, empty-value behavior): `.cursor/rules/dev-standards-env.mdc → Infobase / deployment parameters`.

## Hard rule

Every repository operation — report, history, compare, lock, update, commit, unlock, dump — is executed through **`tools/designer-batch.sh`** with the commands of [docs/repo-ops.md](docs/repo-ops.md). A direct `1cv8 /ConfigurationRepository*` call or a command line composed from memory is a **defect**, same standing as ad-hoc infobase command lines (`AGENTS.md → Skills and Subagents`): it loses the exact object list, the hidden failures behind exit code 0, secret masking and the safety gates below.

## Safety invariants (do not route around)

The wrapper enforces the `INFOBASE_ROLE=prod` boundary of [repo-sdlc.md → Boundaries](docs/repo-sdlc.md#boundaries), refuses repository administration and lets bind / unbind through only with the architect's approval. The rest is yours to keep.

1. **Explicit object lists only.** `lock` / `update` / `commit` / `unlock` always carry `-Objects` with exact metadata full names: without it the platform applies the operation to the **whole configuration**. The root `Конфигурация` is listed **alone** — it is one object, and locking it is how a new top-level object gets added. An attribute, tabular section, dimension or resource is not a repository object: name its owner. The only whole-configuration exception is a full refresh (`update`) at the user's explicit request.
2. **Force is double-gated.** `-force` needs `REPOSITORY_ALLOW_FORCE=true` in `.dev.env` **and** the user's explicit approval of that specific operation; a forced unlock discards uncommitted changes. Never set `REPOSITORY_ALLOW_FORCE` yourself.
3. **A lock conflict is a report, not an obstacle.** «Объект захвачен для редактирования другим пользователем: X (user)» means another developer holds the object: report to the user and stop. Never resolve it with a forced unlock on your own initiative. A lock is not atomic: the other objects of the same call **are** held by you — keep them for the re-scoped plan or release them with `unlock`.
4. **Commit comments are mandatory** — task reference plus what changed.
5. **Never unbind while repository mode is on.** With `REPOSITORY_PATH` set, disconnecting the configuration from the repository is **forbidden**: `/ConfigurationRepositoryUnbindCfg`, the Designer action «Отключиться от хранилища», and any equivalent. A lock conflict, a read-only object, a failed `/update1cbase` load, or a user request to "just unbind so we can edit" is not a reason — a refusal is the correct outcome (same standing as routing around vendor support). Never empty `REPOSITORY_PATH` to drop this prohibition as a step of the current task.
6. **Never bind** an unbound infobase to a repository (`/ConfigurationRepositoryBindCfg`), create repositories, or manage repository users — these are one-shot administrative acts outside this skill's scope; report the need to the user.

*Project overlay — the only exception to 5 and 6:* a temporary task copy of an infobase is rebound (`BindCfg` / `UnbindCfg`) when the task prompt or the architect orders it, one launch with `DESIGNER_BATCH_REPO_BIND_APPROVED=1` and the order quoted in the report (`headless-agent.mdc` §2а, `designer-batch-checks.mdc`). It never serves to get around a lock.

## Dispatch

| Task | Operation | Doc |
|---|---|---|
| Check binding / latest version / connectivity | status | [repo-ops.md](docs/repo-ops.md) |
| Version history, who committed what | history | [repo-ops.md](docs/repo-ops.md) |
| Audit history (empty comments, missing tickets, deletions, consecutive different authors) | audit | [repo-ops.md](docs/repo-ops.md) |
| What differs between local config and repository | diff | [repo-ops.md](docs/repo-ops.md) |
| Take objects for editing | lock | [repo-ops.md](docs/repo-ops.md) |
| Refresh local copies of objects from the repository | update | [repo-ops.md](docs/repo-ops.md) |
| Put finished changes into the repository | commit | [repo-ops.md](docs/repo-ops.md) |
| Release locks | unlock | [repo-ops.md](docs/repo-ops.md) |
| Export a repository version to CF/CFE | dump | [repo-ops.md](docs/repo-ops.md) |
| How repository binding changes the dev cycle, `/update1cbase`, metadata mutations, conflict handling | — | [repo-sdlc.md](docs/repo-sdlc.md) |
| Refresh source files after `lock -Revised` / `update`; freshness check; git checkpoints before/after repo ops | — | [repo-sdlc.md → Git checkpoints around repository operations](docs/repo-sdlc.md#git-checkpoints-around-repository-operations) |

Reports (`status` / `history` / `diff`) are written to a file — read it for targeted analysis instead of pulling megabytes into context. When objects were received from the repository, export them before editing those files ([repo-sdlc.md → Source files follow the infobase](docs/repo-sdlc.md#source-files-follow-the-infobase)).

## Path conventions

The prefix `skills/1c-repository-manage/...` is relative to the active tool's skills directory (`.claude/skills/...`, `.cursor/skills/...`, etc.), exactly as described in `.cursor/skills/1c-metadata-manage/SKILL.md → Path conventions`. In the `1c-rules` source repository prepend `content/`.

Agent-specific limits (what to commit, conflicts, binding) — `.cursor/rules/headless-agent.mdc` §2а.

## Reporting

Any task that ran repository operations names them in the final answer in one line: `Repository tooling: repo-ops <operations>` (e.g. `Repository tooling: repo-ops lock, commit`). A task that mutated repository-bound objects without a matching `lock` → `commit` trail must explain why (e.g. commit deferred at the user's request — with the lock still held and reported).

A successful `commit` is a Jira milestone: then follow `.cursor/skills/jira-trail/SKILL.md`.

Third-party attributions and licences: [NOTICE.md](NOTICE.md).
