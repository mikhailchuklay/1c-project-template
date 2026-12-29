# 1C EPF/ERF Manage — Scaffold, Build, Dump, Validate

Comprehensive external data processor (EPF) and external report (ERF) management: create empty scaffold, compile from XML, disassemble to XML, validate correctness.

---

## 1. Scaffold EPF — Create Empty Data Processor

Generates the minimal set of XML source files for a 1C external data processor: root metadata file and the processor directory structure.

### Usage

```
1c-epf-scaffold <Name> [Synonym] [SrcDir]
```

| Parameter | Required | Default | Description |
|-----------|:--------:|---------|-------------|
| Name | yes | — | Processor name (Latin/Cyrillic) |
| Synonym | no | = Name | Synonym (display name) |
| SrcDir | no | `src` | Source directory relative to CWD |

### Command

```powershell
pwsh -NoLogo -NonInteractive -File skills/1c-metadata-manage/tools/1c-epf-scaffold/scripts/init.ps1 -Name "<Name>" [-Synonym "<Synonym>"] [-SrcDir "<SrcDir>"] [-FormatVersion "2.17"]
```

`-FormatVersion` (default `2.17`) is the dump format of the scaffold: a standalone EPF has no `Configuration.xml` to inherit it from, and the form / template / help tools read the version from this root file. Tested range `2.17`–`2.21`; outside it the scaffold is still emitted, with a warning on stderr; a malformed value exits 1. Use the version of the platform that will build it (`2.17` = 8.3.24, `2.21` = 8.5). The synonym is XML-escaped (`&`, `<`, `>`).

### What Gets Created

```
<SrcDir>/
├── <Name>.xml          # Root metadata file (4 UUIDs)
└── <Name>/
    └── Ext/
        └── ObjectModule.bsl  # Object module with 3 regions
```

- Root XML contains `MetaDataObject/ExternalDataProcessor` with empty `DefaultForm` and `ChildObjects`
- ClassId is fixed: `c3831ec8-d8d5-4f93-8a22-f9bfae07327f`
- File is created in UTF-8 with BOM

### Next Steps

After scaffolding, use these skills to build out the processor:

- **Add a form**: `1c-form-scaffold` skill
- **Add a template/layout**: `1c-template-manage` skill
- **Register with SSL (BSP)**: `bsp-manage.md` section 1 «Registration»
- **Build EPF**: section 3
- **Validate**: `1c-epf-validate` skill

---

## 2. Scaffold ERF — Create Empty External Report

Generates the minimal set of XML source files for a 1C external report: root metadata file, the report directory structure, and optionally an empty Data Composition Schema (DCS).

### Usage

```powershell
pwsh -NoLogo -NonInteractive -File skills/1c-metadata-manage/tools/1c-erf-scaffold/scripts/init.ps1 -Name "<Name>" [-Synonym "<Synonym>"] [-SrcDir "<SrcDir>"] [-WithSKD] [-BspForms] [-FormatVersion "2.17"]
```

| Parameter | Required | Default | Description |
|-----------|:--------:|---------|-------------|
| Name | yes | — | Report name (Latin/Cyrillic) |
| Synonym | no | = Name | Synonym (display name) |
| SrcDir | no | `src` | Source directory relative to CWD |
| WithSKD | no | — | Create empty DCS and bind to MainDataCompositionSchema |
| BspForms | no | — | Main, settings and variant forms = БСП common forms `CommonForm.ФормаОтчета` / `ФормаНастроекОтчета` / `ФормаВариантаОтчета` |
| FormatVersion | no | `2.17` | Dump format version, as for the EPF scaffold above |

### What Gets Created

```
<SrcDir>/
├── <Name>.xml          # Root metadata file (4 UUIDs)
└── <Name>/
    └── Ext/
        └── ObjectModule.bsl  # Object module with 3 regions
```

With `--WithSKD` additionally:

```
<SrcDir>/<Name>/
    Templates/
    ├── ОсновнаяСхемаКомпоновкиДанных.xml        # Template metadata
    └── ОсновнаяСхемаКомпоновкиДанных/
        └── Ext/
            └── Template.xml                      # Empty DCS
```

- Root XML contains `MetaDataObject/ExternalReport` with empty `DefaultForm`, `MainDataCompositionSchema`, and `ChildObjects`
- With `--WithSKD` — `MainDataCompositionSchema` is filled with template reference, `ChildObjects` contains `<Template>`
- With `-BspForms` — `DefaultForm`, `DefaultSettingsForm`, `DefaultVariantForm` name the БСП common forms. External reports may reference common forms of the configuration (Designer: «Формы → Основные»); the reference resolves by name in the infobase the report is built in or opened from
- ClassId is fixed: `e41aff26-25cf-4bb6-b6c1-3f478a75f374`
- File is created in UTF-8 with BOM

### Next Steps

After scaffolding, use these skills to build out the report:

- **Add a form**: `1c-form-scaffold` skill
- **Add/edit DCS**: `1c-skd-compile` or `1c-skd-edit` skill
- **Add a template/layout**: `1c-template-manage` skill
- **Add help**: `1c-help-manage` skill
- **Build ERF**: section 3 (same for EPF and ERF)
- **Validate**: `1c-epf-validate` skill (auto-detects ERF)

---

## Target Configuration, Version and Source (EPF and ERF)

Before diagnosing an error, checking XML sources or building an external data processor (`EPF`) or external report (`ERF`), bind the external file to its target configuration, version and source dump:

1. **Determine configuration and version.** Read `<Name>`, `<Version>` and `<CompatibilityMode>` from the target dump's `Configuration.xml` (or check the configured infobase / user prompt). Inspect the EPF/ERF root XML (`format` version, `ExternalDataProcessor` vs `ExternalReport`, referenced metadata types, common modules, common forms and БСП `СведенияОВнешнейОбработке` if present) to spot compatibility clues.
2. **State source provenance for XML checks.** Report the exact configuration XML dump the sources were checked against and where its path came from (the user, `.dev.env` `EXPORT_PATH`).
3. **Resolve ambiguity before concluding.** If two or more configurations or versions are available in the workspace / MCP projects and binding is unknown, ask the user to choose the target configuration and version — never pick by list order or guess.
4. **Do not carry conclusions across configurations (A → B example).** Suppose common module `УчетКонтрольСервер` exists **only in Configuration A** (`КонфигурацияА` v2.1), and does **not** exist in **Configuration B** (`КонфигурацияБ` v3.0). When checking both an **EPF** (`ПодборЗаказов.epf`) and an **ERF** (`АнализОтгрузок.erf`) that call `УчетКонтрольСервер.ПроверитьОстатки(...)`:
   - Against **A** (`КонфигурацияА` v2.1): `УчетКонтрольСервер` is found in A's dump.
   - After switching to **B** (`КонфигурацияБ` v3.0): re-run resolution from scratch against B's dump — never reuse A's resolved modules or conclusions. Against B's complete dump, both EPF and ERF report `УчетКонтрольСервер` missing in B.
   - **Incomplete index or undetermined target:** never carry findings from A into B and never claim a module is absent on an incomplete dump/index — leave absence open and state which dump/index or target choice is missing.
5. **Build boundary.** A successful build only packs XML and modules, it compiles nothing: verify syntax and runtime in the actual target infobase.

---

## 3. Build — Compile from XML Sources

The platform builds EPF and ERF the same way. MCP `vrunner` — `epf_compile`; without it the Designer wrapper, which takes the platform and the infobase from `.dev.env`:

```bash
tools/designer-batch.sh -- /LoadExternalDataProcessorOrReportFromFiles "$PWD/src/МояОбработка.xml" "$PWD/build/МояОбработка.epf"
```

Build against an infobase with the **target configuration**: references to its types and common forms resolve there, and an empty base refuses them («Неизвестный объект метаданных - …»).

### Source Check Before the Build

The build compiles no module, so a broken one reaches the user and fails when the processor is opened. Before handing a file over:

1. `epf-validate` on the sources (section 5) and the BSL gates on every module (`syntaxcheck_file` → `check_1c_code`).
2. Open the built file in a test infobase and run its main scenario: managed forms — QA MCP, ordinary forms and printing — `tools/thick-client-check.sh`.

### Common Forms

`DefaultForm` / `DefaultSettingsForm` / `DefaultVariantForm` (and the auxiliary ones) may be `CommonForm.<Name>` — a common form of the configuration, as БСП reports use. The platform refuses the build in an infobase without that form. The reference is stored by name and resolves to the form of the configuration the report is opened in.

---

## 4. Dump — Disassemble to XML Sources

MCP `vrunner` — `epf_decompile`; or the Designer wrapper (hierarchical format, EPF and ERF alike):

```bash
tools/designer-batch.sh -- /DumpExternalDataProcessorOrReportToFiles "$PWD/src/МояОбработка.xml" "$PWD/build/МояОбработка.epf" -Format Hierarchical
```

Dump in an infobase with the configuration the file was made for: in a foreign or empty base reference types are lost. On platform 8.5.4+ omit `-Format`.

### Hierarchical Format Output

```
<OutDir>/
├── <Name>.xml                    # Root file
└── <Name>/
    ├── Ext/
    │   └── ObjectModule.bsl      # Object module (if exists)
    ├── Forms/
    │   ├── <FormName>.xml
    │   └── <FormName>/
    │       └── Ext/
    │           ├── Form.xml
    │           └── Form/
    │               └── Module.bsl
    └── Templates/
        ├── <TemplateName>.xml
        └── <TemplateName>/
            └── Ext/
                └── Template.<ext>
```

---

## 5. Validate — Check Correctness

Checks structural correctness of XML sources for external data processors (EPF) and external reports (ERF): root structure, InternalInfo, properties, ChildObjects, attributes, tabular sections, name uniqueness, form/template file existence.

The script auto-detects the type (ExternalDataProcessor or ExternalReport).

### Usage

```powershell
pwsh -NoLogo -NonInteractive -File skills/1c-metadata-manage/tools/1c-epf-validate/scripts/epf-validate.ps1 -ObjectPath "<path>"
```

| Parameter | Required | Default | Description |
|-----------|:--------:|---------|-------------|
| ObjectPath | yes | — | Path to root XML or processor/report directory |
| MaxErrors | no | 30 | Stop after N errors |
| OutFile | no | — | Write result to file (UTF-8 BOM) |

`ObjectPath` auto-resolve: if a directory is given — looks for `<dirName>/<dirName>.xml`. Check 5 accepts `CommonForm.<Name>` in `DefaultForm` (a configuration common form, resolved by name in the build infobase).

### Checks Performed

| # | Check | Severity |
|---|-------|----------|
| 1 | Root structure: MetaDataObject/ExternalDataProcessor or ExternalReport | ERROR |
| 2 | InternalInfo: ClassId, ContainedObject, GeneratedType | ERROR / WARN |
| 3 | Properties: Name (identifier), Synonym, DefaultForm, MainDataCompositionSchema (ERF) | ERROR / WARN |
| 4 | ChildObjects: allowed types, order; a `Command` is an error (external objects have no object commands — the platform drops it on build) | ERROR / WARN |
| 5 | Cross-references: DefaultForm → Form, MainDCS → Template (ERF) | ERROR / WARN |
| 6 | Attributes: UUID, Name, Type | ERROR |
| 7 | TabularSections: UUID, Name, GeneratedType, Attributes | ERROR / WARN |
| 8 | Name uniqueness (Attribute, TS, Form, Template, Command) | ERROR |
| 9 | Files: forms (.xml + Ext/Form.xml), templates; `Ext/ManagerModule.bsl` is an error (no manager module — the platform drops it silently) | ERROR |
| 10 | Form descriptors: root structure, uuid, Name, FormType | ERROR / WARN |
| 11 | Format version: a stamped body (`Ext/Form.xml`, `Ext/Template.xml`, `Ext/Help.xml`) in another version than its descriptor is an error (the platform refuses the build); a form or template in another version than the root is a warning | ERROR / WARN |

Exit code: 0 = all checks passed, 1 = errors found.

### When to Use

- **After scaffolding**: verify the scaffold
- **After adding form/template**: ensure ChildObjects, files, and references are correct
- **After manual XML editing**: detect structural errors before building
- **When debugging builds**: find the cause of Designer errors (bind the target configuration, version and dump source first — see *Target Configuration, Version and Source (EPF and ERF)* above)

---

## Typical Workflow

### Data Processor

```
1c-epf-scaffold <Name>                — create processor
1c-epf-validate src/<Name>.xml        — check result
section 3                             — build EPF
```

### Report

```
1c-erf-scaffold <Name> --with-skd    — create report with DCS
1c-epf-validate src/<Name>.xml        — check result (same script)
section 3                             — build ERF
```

### Fix a Bug in a Data Processor

1. Dump: section 4
2. Edit BSL files
3. Build: section 3
4. Test: open the built file in the test infobase (section 3, *Source Check*)

---

Scripts vendored from Nikolay-Shirokov/cc-1c-skills; sync history — `docs/CHANGELOG.md`.
