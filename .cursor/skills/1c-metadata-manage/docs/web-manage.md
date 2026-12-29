# 1C Web Manage — Web Publishing for 1C Information Bases

Publish and operate a 1C information base over HTTP via Apache for thin web clients, OData, HTTP services and SOAP.

Four script-backed operations: **info / publish / stop / unpublish**. They form a stable workflow:

```
web-info → web-publish → (use the base) → web-unpublish   (or web-stop to keep the publication, just halt Apache)
```

Interactive web-client / UI testing of the published base is **not** part of this skill — it is delegated to the `1c-tester` subagent and the `/deploy-and-test` flow (see section 5).

In the company infrastructure infobases are published through **Devbox MCP** (`web_publish`, `web_update`, `web_unpublish`, `web_list`, `web_check`). The scripts below are for a local development Apache only.

## Runtime

The four commands are Python 3.9+ scripts (`web-publish.py`, `web-info.py`, `web-stop.py`, `web-unpublish.py`); they use the standard library and `web_common.py`.

- Provide a dedicated, already installed compatible Apache tree with
  `conf/httpd.conf` and a supported executable under `bin/` or `sbin/`.
  `-ApachePath` defaults to `tools/apache24` relative to the working directory;
  use an absolute path when running outside the project root. No download,
  service installation or elevation is performed. `-Manual` is accepted by
  publish for compatibility but does not turn it into a preview; use `-DryRun`.
- Supply the installed 1C web extension through `-WebExtension <file>` when
  discovery via `-V8Path` / `.dev.env` `PLATFORM_PATH` is insufficient. The
  module must match Apache, the platform and OS. Availability of Python alone
  does not establish Linux/macOS deployment support.
- Unset target and credential parameters come from `.dev.env`
  (`INFOBASE_KIND`, `INFOBASE_PATH`, `IB_USER`, `IB_PASSWORD`). Any explicit
  file/server target replaces the target defaults as a whole; explicit empty
  credentials remain empty. A relative infobase path — from `.dev.env` or from
  `-InfoBasePath` — resolves against the `.dev.env` directory (the working
  directory without one). Pass settings from a
  multi-base registry explicitly.
- Use a dedicated Apache configuration without external `Include` directives.
  The scripts bind it to `127.0.0.1`, restrict the publication to local requests
  and retain unrelated configuration outside its managed blocks. It is a
  local development publication workflow, not a general web-server manager.
- Only an Apache process started by these tools, with matching saved
  PID, executable and creation identity, can be stopped or restarted. An
  occupied port, foreign PID or process started by service tooling
  is not adopted. Stop that instance through its own authorized workflow first.
- `-DryRun` is available for publish, stop and unpublish and does not write or
  start/stop a server. Actual unpublish requires `-Force` and only removes
  selected managed publication directories; the infobase is untouched.
  Publish updates an existing managed publication and restarts its managed
  process. Failed updates restore previous configuration/publication files;
  failure to restart the previous server is reported separately.
- `web-info.py` reports managed process/publication state and the error-log
  path; it does not print connection strings or dump logs. Supplied credentials
  are still stored in the generated VRD; keep it outside
  version control and treat it as a local credential-bearing artifact.
- Exit codes: `0` successful operation/status, `1` dependency/execution/IO
  failure, `2` rejected parameters or safety boundary. A status command can
  successfully report that Apache is not installed or not running.

Example from the project root (substitute the verified paths for this project):

```sh
python3 skills/1c-metadata-manage/tools/1c-web-ops/scripts/web-publish.py -ApachePath /srv/dev-apache -WebExtension /opt/1c/web-module -InfoBasePath /srv/test-base -AppName demo -DryRun
python3 skills/1c-metadata-manage/tools/1c-web-ops/scripts/web-info.py -ApachePath /srv/dev-apache
python3 skills/1c-metadata-manage/tools/1c-web-ops/scripts/web-unpublish.py -ApachePath /srv/dev-apache -AppName demo -DryRun
```

Use the skill's installed path prefix in place of `skills/` (see its path
convention). Offline regression tests exercise files, refusal paths and mocked
process operations (`tools/tests/web-python-regression.py`); a real
Apache/1C deployment still needs verification in the target environment. Optional reusable UI suites live in
`.cursor/skills/1c-ui-regression/SKILL.md`, not in these publication scripts.

---

## Connection parameters

All operations resolve the target infobase from **`.dev.env`** (see [db-manage.md](db-manage.md) → Part 1): an explicit path / server from the user first, then `INFOBASE_KIND`, `INFOBASE_PATH`, `IB_USER`, `IB_PASSWORD`. If no infobase is configured — stop and ask the user to fill `INFOBASE_PATH` rather than guessing.

---

## 1. Web info — current state

`web-info.py [-ApachePath <path>]` reports whether the managed Apache is running, what is published and where the error log is. Default `-ApachePath` is `tools/apache24` relative to the working directory.

## 2. Web publish — register the infobase

```bash
python3 skills/1c-metadata-manage/tools/1c-web-ops/scripts/web-publish.py -ApachePath <path> [-WebExtension <file>] [-InfoBasePath <path> | -InfoBaseServer <name> -InfoBaseRef <name>] [-UserName <name>] [-Password <secret>] [-AppName <publication>] [-Port <port>] [-DryRun]
```

Repeated invocation with the same `-AppName` replaces the publication: use it to switch the embedded user or to start Apache after `web-stop`. For parallel publications of one base under different users give each a distinct `-AppName` (`bpdemo-ivanov`, `bpdemo-admin`).

After success report the URLs: the web client `http://127.0.0.1:<Port>/<AppName>`, OData `…/odata/standard.odata`, HTTP services `…/hs/<RootUrl>/…`, web services `…/ws/<Name>?wsdl`.

## 3. Web stop — halt without removing the publication

`web-stop.py [-ApachePath <path>] [-DryRun]` stops Apache and keeps the publications. Run `web-publish.py` with the same parameters to start it again.

## 4. Web unpublish — remove the publication

`web-unpublish.py -AppName <publication> [-ApachePath <path>] -DryRun`, then the same with `-Force`. Preview is mandatory in the workflow; the script refuses a real unpublish without `-Force` (exit `2`). `-All` covers every publication and is exclusive with `-AppName`. The infobase itself is **not** touched.

---

## 5. Web-client / UI testing — out of scope here

This skill stops at **publishing** the base. Interactive testing of the published web client (smoke checks, scripted UI scenarios, regression runs) is **not** bundled with `1c-metadata-manage` — it is handled by the dedicated **`1c-tester`** subagent and the `/deploy-and-test` slash command, which own the browser-automation tooling and read their parameters (`INFOBASE_PUBLISH_URL`, credentials) from `.dev.env`.

Typical hand-off after a successful `web-publish`:

1. Report the web-client URL (`http://localhost:<Port>/<AppName>`) and the OData / HTTP-service endpoints.
2. Delegate the actual UI verification to the `1c-tester` subagent (or run `/deploy-and-test`), passing that URL.

---

## When to delegate to `metadata-manager`

- Multiple operations chained (`publish → … → unpublish`).
- Configuration changes that require platform restart in between.
- Custom Apache layout or non-default port mapping.

For a single read-only `web-info` or a one-shot `web-publish`, run the script directly — delegation overhead is not worth it.

Scripts vendored from Nikolay-Shirokov/cc-1c-skills; sync history — `docs/CHANGELOG.md`.
