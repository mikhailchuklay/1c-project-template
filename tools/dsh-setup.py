#!/usr/bin/env -S python3 -I
"""Настройка проекта для DeepSeek Harness (DSH-1C) рядом с Cursor: Cursor остаётся как есть, DSH получает то же.

  python3 tools/dsh-setup.py [--apply] [--project-root DIR] [--import-only] [--no-import] [--no-workspace]

Без --apply только показывает, что будет записано (секреты маскируются). Запуск — от пользователя, который работает в
DSH (настройки DSH лежат в его $DSH_HOME, по умолчанию ~/.dsh). Повторный запуск переписывает только свои блоки и файлы.
Нет DSH на машине — шаги, которым нужен DSH (импорт правил), пропускаются; файлы проекта всё равно готовятся.

Что и куда (так DSH-1C читает выбранный проект):
  - .dev.env — блок между отметками: ONEC_MCP_CODE_URL / ONEC_MCP_GRAPH_URL (или =off, если их нет в .cursor/mcp.json),
    ONEC_MCP_DATA=on и ONEC_MCP_DATA_URL (1c-data-mcp; адрес {INFOBASE_PUBLISH_URL}/hs/mcp DSH выводит сам).
    Остальные строки .dev.env не трогаются, копия — .dev.env.bak-dsh-<время>.
  - .mcp.json — серверы .cursor/mcp.json и ~/.cursor/mcp.json, которых нет среди встроенных серверов DSH-1C
    (platform-tools, rlm, v8std, jira, omnidesk, …), и 1c-data-mcp с его Authorization. Свои серверы DSH
    (другой адрес или ключ, которых не должно быть в Cursor) — в .dsh/mcp.override.json (тот же формат
    {"mcpServers": {...}}): они дополняют и перекрывают перенесённые. Чужой прежний .mcp.json — в .bak-dsh-*.
  - .dsh/skills -> ../.cursor/skills — корень скиллов проекта у DSH (локальная ссылка, не в git: на Windows-клонах
    ссылки из git становятся файлами).
  - $DSH_HOME/onec-mcp-settings.json — общие серверы 1С (docs, templates, ssl, syntax, checker, qa) с адресами из
    .cursor/mcp.json и токен QA_HTTP_TOKEN из QA_MCP_TOKEN (~/.config/environment.d/50-qa-mcp.conf).
  - $DSH_HOME/storages/workspace.json — проект в списке рабочих областей DSH. Пока DSH запущен (он держит список
    в памяти и перезапишет файл), шаг пропускается с предупреждением.
  - Правила, команды и скиллы Cursor (.cursor/rules/*.mdc с alwaysApply/globs DSH сам не подключает) — штатным
    импортом DSH (dsh-1c-bundle/lib/context-import.js apply project --source=cursor --policy=replace-reviewed):
    снимок в хранилище DSH, не в проекте; повтор обновляет изменённые правила. После /updaterules его запускает
    tools/update-from-template.sh (--import-only). Откат — rollback project --tx=<id> того же скрипта DSH.
Каталог DSH: $DSH_ROOT, иначе /opt/dsh/current.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

BEGIN = "# >>> dsh-setup: MCP 1С для DSH (правки внутри блока затираются при повторном запуске)"
END = "# <<< dsh-setup"
OLD_MARKS = ("# >>> dsh-from-cursor:", "# <<< dsh-from-cursor")  # прежнее имя блока (перенос 1commerce-infra)
STAMP = time.strftime("%Y%m%dT%H%M%S")
# серверы Cursor, которые в DSH заменяют встроенные серверы бандла (адрес — в общие настройки, не в .mcp.json)
GLOBAL_MAP = {"1C-docs-mcp": "DOCS", "1c-templates-mcp": "TEMPLATES", "1c-ssl-mcp": "SSL",
              "1c-syntax-checker-mcp": "SYNTAX", "1c-code-check-mcp": "CHECKER", "1c-qa": "QA"}
PROJECT_MAP = {"1c-code-metadata-mcp": "CODE", "1c-graph-metadata-mcp": "GRAPH"}
DATA = "1c-data-mcp"
# {PROJECT_SLUG} и т. п. — незаполненная заготовка шаблона; {INFOBASE_PUBLISH_URL} у 1c-data-mcp DSH понимает сам
PLACEHOLDER = re.compile(r"\{(?!INFOBASE_PUBLISH_URL\})[A-Z_]+\}")
EXCLUDES = (".mcp.json", ".mcp.json.bak-dsh-*", ".dsh/", ".dev.env.bak-dsh-*")


def mask(v):
    return re.sub(r"([A-Za-z0-9_\-\.=+/]{6})[A-Za-z0-9_\-\.=+/]{8,}", r"\1…", str(v))


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f).get("mcpServers", {})
    except FileNotFoundError:
        return {}


def strip_block(text):
    out, skip = [], False
    for line in text.splitlines(keepends=True):
        s = line.rstrip("\r\n")
        if s == BEGIN or s.startswith(OLD_MARKS[0]):
            skip = True
            continue
        if skip and (s == END or s.startswith(OLD_MARKS[1])):
            skip = False
            continue
        if not skip:
            out.append(line)
    return "".join(out)


def write(path, text, apply, mode=None, backup=True):
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old == text:
        print(f"  = {path} без изменений")
        return
    print(f"  {'*' if old is not None else '+'} {path}")
    if not apply:
        return
    if old is not None and backup:
        shutil.copy2(path, f"{path}.bak-dsh-{STAMP}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def project_files(root, home, apply, warnings):
    """.dev.env, .mcp.json, .dsh/skills, .git/info/exclude; возвращает адреса общих серверов 1С."""
    own = load(os.path.join(root, ".cursor/mcp.json"))
    if not own:
        warnings.append("нет .cursor/mcp.json — MCP не переносятся (сначала /setupmcp)")
        return {}
    servers = dict(own)
    for key, desc in load(os.path.join(home, ".cursor/mcp.json")).items():
        servers.setdefault(key, desc)  # проектный сервер побеждает общий
    env, extra, glob_urls = [], {}, {}
    for key, var in PROJECT_MAP.items():
        url = servers.get(key, {}).get("url")
        if url and PLACEHOLDER.search(url):
            warnings.append(f"{key}: в адресе незаполненная заготовка ({url}) — в DSH выключен")
            url = None
        env.append(f"ONEC_MCP_{var}_URL={url}" if url else f"ONEC_MCP_{var}=off")
    data = servers.get(DATA)
    if data and data.get("url"):
        env.append("ONEC_MCP_DATA=on")
        if data["url"].startswith("{INFOBASE_PUBLISH_URL}"):
            env.append("# адрес данных DSH выводит из INFOBASE_PUBLISH_URL (+/hs/mcp), как Cursor")
        else:
            env.append(f"ONEC_MCP_DATA_URL={data['url']}")
            extra[DATA] = data  # ради Authorization: бандл переносит заголовок с дубля по адресу
    else:
        env.append("ONEC_MCP_DATA=off")
    for key, desc in servers.items():
        if key in GLOBAL_MAP:
            if desc.get("url"):
                glob_urls[GLOBAL_MAP[key]] = desc["url"]
            continue
        if key in PROJECT_MAP or key == DATA:
            continue
        if desc.get("url") and PLACEHOLDER.search(desc["url"]):
            warnings.append(f"{key}: в адресе незаполненная заготовка ({desc['url']}) — не перенесён")
            continue
        extra[key] = desc
    override = load(os.path.join(root, ".dsh/mcp.override.json"))
    extra.update(override)
    for key, desc in extra.items():
        if "${env:" in json.dumps(desc) and key not in override:
            warnings.append(f"{key}: ссылка ${{env:…}} перенесена как есть — DSH её не раскрывает (Cursor брал из окружения)")
    print("== файлы проекта")
    devenv = os.path.join(root, ".dev.env")
    cur = open(devenv, encoding="utf-8").read() if os.path.exists(devenv) else ""
    rest = strip_block(cur).rstrip("\n")
    for line in env:
        print("    .dev.env:", line)
    write(devenv, (rest + "\n\n" if rest else "") + BEGIN + "\n" + "\n".join(env) + "\n" + END + "\n", apply)
    mcp = os.path.join(root, ".mcp.json")
    doc = {"_comment": "dsh-setup: из .cursor/mcp.json, ~/.cursor/mcp.json и .dsh/mcp.override.json; "
                       "встроенные серверы 1С — в .dev.env и $DSH_HOME/onec-mcp-settings.json",
           "mcpServers": extra}
    for key, desc in extra.items():
        hdr = {k: mask(v) for k, v in (desc.get("headers") or {}).items()}
        print(f"    .mcp.json: {key}: {desc.get('url') or desc.get('command')} {hdr if hdr else ''}"
              + (" (override)" if key in override else ""))
    if os.path.exists(mcp):
        try:
            comment = json.load(open(mcp, encoding="utf-8-sig")).get("_comment", "")
        except ValueError:
            comment = ""
        if "dsh-setup" not in comment and "dsh-from-cursor" not in comment:
            print("    прежний .mcp.json не от dsh-setup — будет копия .bak-dsh-*")
    write(mcp, json.dumps(doc, ensure_ascii=False, indent=2) + "\n", apply, mode=0o600)
    skills = os.path.join(root, ".dsh/skills")
    if os.path.isdir(os.path.join(root, ".cursor/skills")) and not os.path.lexists(skills):
        print(f"  + {skills} -> ../.cursor/skills")
        if apply:
            os.makedirs(os.path.dirname(skills), exist_ok=True)
            os.symlink("../.cursor/skills", skills)
    excl = os.path.join(root, ".git/info/exclude")
    if os.path.isdir(os.path.join(root, ".git")):
        have = open(excl, encoding="utf-8").read().splitlines() if os.path.exists(excl) else []
        add = [p for p in EXCLUDES if p not in have]
        if add:
            print(f"  * {excl}: + {' '.join(add)}")
            if apply:
                with open(excl, "a", encoding="utf-8") as f:
                    f.write(("" if not have or have[-1] == "" else "\n") + "\n".join(add) + "\n")
    return glob_urls


def general_settings(dsh_home, urls, qa_env, apply, warnings):
    values = {f"ONEC_MCP_{var}_URL": url for var, url in sorted(urls.items())}
    token = ""
    if os.path.exists(qa_env):
        for line in open(qa_env, encoding="utf-8"):
            m = re.match(r"\s*QA_MCP_TOKEN\s*=\s*\"?([^\"\n]*)\"?", line)
            if m:
                token = m.group(1).strip()
    if "ONEC_MCP_QA_URL" in values:
        if token:
            values["QA_HTTP_TOKEN"] = token
        else:
            warnings.append(f"QA: токена QA_MCP_TOKEN в {qa_env} нет — onec_qa без авторизации")
    path = os.path.join(dsh_home, "onec-mcp-settings.json")
    print("== общие настройки MCP DSH")
    try:
        cur = json.load(open(path, encoding="utf-8-sig"))
    except FileNotFoundError:
        cur = {"schema": "onec-general-mcp/v1", "revision": 0, "values": {}, "servers": {}}
    merged = dict(cur.get("values", {}))
    for k, v in values.items():
        if merged.get(k) not in (None, v):
            warnings.append(f"{k}: в общих настройках DSH был другой адрес — заменён адресом этого проекта")
        merged[k] = v
        print(f"    {k}={mask(v) if 'TOKEN' in k else v}")
    if merged != cur.get("values"):
        doc = {"schema": "onec-general-mcp/v1", "revision": int(cur.get("revision", 0)) + 1,
               "values": merged, "servers": cur.get("servers", {})}
        write(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n", apply, mode=0o600)
    else:
        print(f"  = {path} без изменений")


def dsh_running(dsh_home):
    """Запущен ли DSH этого пользователя с этим DSH_HOME (node … @deepseek-ai/dsh/lib/bin.js)."""
    if not os.path.isdir("/proc"):
        return False
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            st = os.stat(f"/proc/{pid}")
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
        except OSError:
            continue
        if st.st_uid != os.getuid() or not any(c.endswith(b"@deepseek-ai/dsh/lib/bin.js") for c in cmd):
            continue
        try:
            env = dict(kv.split(b"=", 1) for kv in open(f"/proc/{pid}/environ", "rb").read().split(b"\0") if b"=" in kv)
        except OSError:
            return True
        home = env.get(b"DSH_HOME", os.path.join(os.path.expanduser("~"), ".dsh").encode()).decode(errors="replace")
        if os.path.realpath(home) == os.path.realpath(dsh_home):
            return True
    return False


def workspace(dsh_home, root, apply, warnings):
    """Проект — в рабочие области DSH (storages/workspace.json, unit workspace v2)."""
    path = os.path.join(dsh_home, "storages", "workspace.json")
    print("== рабочая область DSH")
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        doc = {"unit": {"name": "workspace", "version": 2},
               "global": {"initialized": True, "workspaceIds": [], "archivedSessionIds": [], "pinnedSessionIds": []},
               "tables": {"workspaces": {}}}
    if doc.get("unit", {}).get("version") != 2:
        warnings.append(f"{path}: неизвестная версия формата {doc.get('unit')} — рабочая область не добавлена")
        return
    g, table = doc["global"], doc["tables"].setdefault("workspaces", {})
    real = os.path.realpath(root)
    if any(os.path.realpath(w.get("path", "")) == real for w in table.values()):
        print(f"  = {real} уже в списке")
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + "000Z"
    wid = str(uuid.uuid4())
    table[wid] = {"path": real, "title": os.path.basename(real), "sessionIds": [], "createdAt": now, "updatedAt": now}
    g.setdefault("workspaceIds", []).append(wid)
    g.setdefault("defaultWorkspaceId", wid)
    print(f"  + {real}")
    if apply and dsh_running(dsh_home):
        warnings.append("DSH запущен — рабочая область не записана: закройте DSH и повторите")
        return
    write(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n", apply, mode=0o600)


def import_rules(root, dsh_home, apply, warnings):
    """Правила, команды и скиллы Cursor — штатным импортом DSH (снимок в хранилище DSH)."""
    print("== импорт правил Cursor в DSH")
    dsh = os.path.realpath(os.environ.get("DSH_ROOT") or "/opt/dsh/current")
    node = os.path.join(dsh, "runtime/node/bin/node")
    script = os.path.join(dsh, "dsh-1c-bundle/lib/context-import.js")
    if not (os.access(node, os.X_OK) and os.path.exists(script)):
        print(f"  - DSH не найден ({dsh}) — пропуск")
        return
    if not os.path.isdir(os.path.join(root, ".cursor")):
        print("  - нет .cursor — пропуск")
        return
    env = dict(os.environ, DSH_HOME=dsh_home,
               DSH1C_LOCALAPPDATA=os.environ.get("DSH1C_LOCALAPPDATA") or os.path.expanduser("~/.local/share"))
    os.makedirs(env["DSH1C_LOCALAPPDATA"], exist_ok=True)
    action = "apply" if apply else "preview"
    r = subprocess.run([node, script, action, "project", "--source=cursor", "--policy=replace-reviewed"],
                       cwd=root, env=env, capture_output=True, text=True, timeout=600)
    lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip() and "MDC_SCOPE_PRESERVED" not in l]
    for line in lines[:4]:
        print("   ", line.strip())
    if r.returncode != 0:
        warnings.append(f"импорт правил DSH завершился с кодом {r.returncode}")


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser(prog="dsh-setup", description="Настройка проекта для DSH рядом с Cursor")
    ap.add_argument("--apply", action="store_true", help="записать (без него — только показать)")
    ap.add_argument("--project-root", default=None, help="корень проекта (по умолчанию корень git текущего каталога)")
    ap.add_argument("--import-only", action="store_true", help="только обновить импорт правил Cursor в DSH")
    ap.add_argument("--no-import", action="store_true", help="не запускать импорт правил")
    ap.add_argument("--no-workspace", action="store_true", help="не добавлять проект в рабочие области DSH")
    ap.add_argument("--qa-env", default=os.path.join(home, ".config/environment.d/50-qa-mcp.conf"))
    a = ap.parse_args()
    root = a.project_root
    if not root:
        try:
            root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            root = os.getcwd()
    root = os.path.realpath(root)
    dsh_home = os.environ.get("DSH_HOME") or os.path.join(home, ".dsh")
    print(f"Проект: {root}; DSH_HOME: {dsh_home}")
    warnings = []
    if not a.import_only:
        urls = project_files(root, home, a.apply, warnings)
        general_settings(dsh_home, urls, a.qa_env, a.apply, warnings)
        if not a.no_workspace:
            workspace(dsh_home, root, a.apply, warnings)
    if not a.no_import:
        import_rules(root, dsh_home, a.apply, warnings)
    for w in warnings:
        print("ВНИМАНИЕ:", w)
    if not a.apply:
        print("(проверка без записи; для записи — --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
