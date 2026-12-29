---
name: v8unpack-cf
description: "Read 1C binaries without the platform: unpack / rebuild a whole CF / CFE / EPF via the `v8unpack` CLI, read an external report ERF (`.erf`); extract a `.efd` distribution to `.cf` / `.cfu`. A single ordinary `Form.bin` uses form-ordinary. Use for `.efd` or a binary with no infobase / Designer / `ibcmd`."
---

# v8unpack-cf — 1C binary artifacts without the platform

Three workflows live here, and they are not variants of one thing:

| You have | Route | Section |
|---|---|---|
| One **ordinary form** — `.../Forms/<Форма>/Ext/Form.bin` | Skill `form-ordinary`. Fallback, **read only:** MCP `unpack_ordinary_form`; no such MCP for the project, or the server cannot see the file → local `tools/ordinary-form.py unpack` (same contract) | *Ordinary forms — `Form.bin`* |
| A **`.efd`** supply / update distribution archive (`1cv8.efd` → `.cf` / `.cfu`) | bundled `scripts/unpack_efd.py` (Python 3.8+ stdlib only, no `v8unpack` needed) | *Distribution archives — `.efd`* |
| A whole **CF / CFE / EPF** binary | `v8unpack` CLI (`-E` / `-B`) | *Whole binaries — CF / CFE / EPF / ERF* |
| An external report **`.erf`** | `v8unpack` CLI (`-E`), version 1.2.13+ | *Whole binaries — CF / CFE / EPF / ERF* |

Use this skill when the 1C:Enterprise platform is not at hand. When the configuration
lives in an infobase, extract it through the platform instead — see the
`getconfigfiles` rule. With platform 8.5.4+ installed, `ibcmd` converts CF / CFE to XML and back without
an infobase — `.cursor/rules/platform-versions.mdc → Batch Configuration Commands by Version`.

## Dependencies

- **`.efd` unpacking:** Python 3.8+ standard library only (`scripts/unpack_efd.py`); no `pip`, GUI or `v8unpack`.
- **CF / CFE / EPF and `Form.bin`:** the `v8unpack` Python package — `pip install "v8unpack>=1.2.6,<2"`. Verify with
  `python -m v8unpack --help`.
- **`.erf` needs `v8unpack` 1.2.13 or newer:** 1.2.6 stops with `Not supported type ExternalReport`. Install
  `"v8unpack>=1.2.13,<2"`.
- **No package and no `pip` in the system** (a workplace container without it): a private environment needs no root —
  `python3 -m venv ~/.venvs/v8unpack && ~/.venvs/v8unpack/bin/pip install "v8unpack>=1.2.13,<2"`, then run
  `~/.venvs/v8unpack/bin/python -m v8unpack …`.
- **Before reporting that the platform is absent, look at `/opt/1cv8/x86_64/<version>/`:** `1cv8` and `ibcmd` are
  normally not in `PATH`.
- Both MCP servers declare it in their own requirements, so the tools work in a
  built image. The agent image `onec-agent` ships it too, for `tools/ordinary-form.py`. When it is missing they answer `status="error"`,
  `error_code="dependency_missing"` with the install line in `hint` — that is the
  answer, not a crash.

## Distribution archives — `.efd`

To inspect or extract a 1C distribution / update `.efd` into `.cf` / `.cfu` headlessly (without the GUI installer), use `scripts/unpack_efd.py` and read [efd-distributions.md](docs/efd-distributions.md) for flags (`--list`, `--sha256`, `--tmp`, `--no-mtime`), exit codes (`0`/`1`/`2`/`3`), temp-space requirements and safety limits.

```bash
python3 .cursor/skills/v8unpack-cf/scripts/unpack_efd.py --list "<file.efd>"
python3 .cursor/skills/v8unpack-cf/scripts/unpack_efd.py --tmp "<scratch_dir>" "<file.efd>" "<output_dir>"
```

`unpack_efd.py` only extracts files; inspect an extracted `.cf` with `v8unpack -E` below or apply `.cf` / `.cfu` through the 1C platform (`1c-metadata-manage` / `.cursor/rules/designer-batch-checks.mdc`).

## Ordinary forms — `Form.bin`

> **Fallback route, read-only for the agent (owner decision 25.12.2026).** The primary route is `.cursor/skills/form-ordinary/SKILL.md`. An agent never puts a `Form.bin` rebuilt by this route into project sources, the module inside it included (`.cursor/skills/1c-metadata-manage/SKILL.md → Hard rule`). A form is changed by the agent through `.cursor/skills/form-ordinary/SKILL.md → Editing`; `build` of this route is not part of it. Of what follows the agent uses only the reading half (`unpack_ordinary_form`, `tools/ordinary-form.py unpack`); the `build` half describes the codec and is not a way to change a form.

Before any ordinary-form tool call, read [ordinary-forms.md](docs/ordinary-forms.md): exact contract, workspace, workflow and warnings.

Pick the route by what the project has, not by habit:

- **The project's code-index MCP publishes `unpack_ordinary_form` and the server sees the file** → the MCP tool.
- **No such MCP** (no code index for the project — e.g. a «только хранилище» project on an old configuration whose forms are almost all ordinary), **or the server cannot see the file** (it lives in the agent container, not in the indexed export) → the local script, same contract and workspace:
  `python3 tools/ordinary-form.py unpack "<Form.bin>" "<workspace>"`. It prints the same JSON result.
  A missing `v8unpack` is `error_code="dependency_missing"` — report it, do not hand-parse the container.

## Whole binaries — CF / CFE / EPF / ERF

**`-E` deletes the destination and `--temp` folders with everything in them before it writes.** Give it two new
folders of their own, never `src/` or another folder with files in it.

Before whole-binary extraction, build, indexing or Python API use, read [whole-binaries.md](docs/whole-binaries.md). Use `--processes 1` unless parallel processing is validated for the artifact. A rebuilt current-configuration `.cf` is not a loadable substitute for a platform-written file; the limitations below apply.

## Limitations

Of the CLI route:

- Object properties and form layout are stored in `header` / `raw` as raw arrays.
- Files larger than 1 MB (layouts, HTML) are stored as `.bin` without decoding.
- Encrypted modules are kept in binary form.
- With `--auto_include`, nested objects are sorted alphabetically.

Of ordinary forms specifically — measured on a real extraction (`1C-Gitter`
1.1.0.8, 170 form artifacts, v8unpack 1.2.6), not assumed:

- **`*.elem.json` is populated for managed forms and empty for ordinary ones.**
  23 of 23 managed forms (`Тип формы` = `1`) came back with a named `tree`;
  147 of 147 ordinary forms (`Тип формы` = `0`, element version `''` or `0-5-1`)
  came back empty, because neither version is in v8unpack's
  `FormCore.supported_form_versions` (`0-26`, `0-27`, `1`). So for the ordinary
  forms of a modern configuration the CLI route yields no named elements, and the
  layout has to be read from `Form.bin` — positionally.
- **`v8unpack` 1.2.6 cannot write a container with compressed entries through
  `Container.build(nested=False)`** — it raises `struct.error`, because
  `Document.compress` returns no table-of-contents offset. Irrelevant for a
  `Form.bin`: its entries must be plain anyway (see [ordinary-form warnings](docs/ordinary-forms.md#warnings--read-before-the-first-call)), and the MCP codec and
  `tools/ordinary-form.py` write them plain with verbatim (`nested=True`) container records. Relevant only
  if you drive the library directly for a whole CF / CFE / EPF.
- **A `.cf` rebuilt with `-B` from a current configuration is not the
  configuration** — see [whole-binary build](docs/whole-binaries.md#build--b). Observed metadata degradation on
  8.3.27; the platform is the only writer of a loadable configuration file.
- A rebuilt binary's SHA-256 always differs from its source (write timestamps).
  Compare logical payload, not the container hash (see [ordinary-form warnings](docs/ordinary-forms.md#warnings--read-before-the-first-call)).

## Relationship to other rules

- `getconfigfiles` — extracts configuration objects from a running infobase through the
  platform. Prefer it when an infobase is available; use `v8unpack-cf` when you only have
  a binary artifact and no platform.
- `1c-metadata-manage` — MCP-based skill for operating on the metadata structure once the
  sources are unpacked. It owns **managed** forms (`Ext/Form.xml`); ordinary forms
  are `form-ordinary`'s, because there is no XML for it to edit.
- `forms.md` — the router for managed-form work. It sends ordinary forms to `form-ordinary`.
- `mcp-1c-tools` — the MCP catalog. `unpack_ordinary_form` / `build_ordinary_form`
  are listed there under both `1c-code-metadata-mcp` and `1c-graph-metadata-mcp`;
  [ordinary-forms.md](docs/ordinary-forms.md) is the contract they share with `tools/ordinary-form.py`.
- `form-ordinary` — ordinary forms: reading, checks, preview, editing and generation.
- `verification-delivery.mdc` → *Ordinary form* — what is delivered as a manual package.

Third-party attributions and licences: [NOTICE.md](NOTICE.md).
