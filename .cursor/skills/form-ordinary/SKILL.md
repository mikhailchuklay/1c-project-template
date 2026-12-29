---
name: form-ordinary
description: "Ordinary 1C forms / обычные формы (Form.bin, form.frm): read, lint, check bindings, diff, render preview, edit, generate; edits go through the test infobase. Managed Form.xml -> 1c-metadata-manage."
---

## Use in this template

Vendored from `dreamadv81/form-ordinary` at `a0f5294` (MIT) through `comol/ai_rules_1c` at `54e4fe8`; local differences — [NOTICE.md](NOTICE.md). This section is ours and wins over everything below it, which is the author's text in Russian.

- **Scope.** Ordinary forms only: `Forms/<Имя>/Ext/Form.bin` with `<FormType>Ordinary</FormType>` in the sidecar. Managed `Form.xml` → `1c-metadata-manage`; a whole CF / CFE / EPF → `v8unpack-cf`. `Ext/Interface.bin` is not a form: this skill does not read it and never edits it.
- **Runtime.** Python ≥ 3.12, standard library only: `python3 .cursor/skills/form-ordinary/frm_json.py …`. Once per machine or image run `selftest`; a failure closes the skill there — report it and fall back to `tools/ordinary-form.py unpack` for reading. PNG needs `rsvg-convert` or ImageMagick; without them take SVG.
- **Platform pictures** (299 PNG and SVG files of 8.3.27) lie in `frm_codec/data/platform_pictures/`; the render uses them for standard icons. Their rights belong to «1С», the MIT licence does not cover them ([NOTICE.md](NOTICE.md)). To draw another set, point `FRM_PLATFORM_PICTURES` to a directory with the same file names.
- **Outputs go to a scratch directory** (`~/scratch/<task>/`, headless `<task-dir>`), never to `src/`: always pass `-o`. The default output of `brief` is a directory beside the form, and `unpack` writes `form.frm`, `form.bsl`, `info.txt` beside `Form.bin` — run it only on a scratch copy.

### Reading — allowed everywhere

`decode`, `validate`, `lint`, `describe`, `design`, `layout`, `render`, `diff`, `anchors-check`, `brief`, and two companions on top of the codec:

- `tools/bindings_lint.py <form> [--config <dir>] [--bsl <form.bsl> | --no-bsl] [--json] [--strict]` — data bindings against the object metadata, column types, events without a procedure. Exit `0` clean, `1` read error, `2` binding errors.
- `tools/browser_preview.py <form> -o <preview.html> [--before <old form>] [--config <dir>] [--sizes 100%,+25%,min,max]` — offline HTML preview with an element inspector.

`--config` accepts export formats 2.4 and 2.15–2.20 only and refuses others (`frm_codec/metadata.py`, `FORMAT_VERSIONS`). Then drop the key: the form is still read, but bindings to object metadata stay unchecked — say so, and verify a new binding in the thick client. Never change the version in the XML.

A picture is a model of the layout, not a screenshot. Warnings are hints to check, not defects by themselves.

### Editing — how an ordinary form is changed

Every operation and command of the skill is available: editing, removing, pages, re-layout, `add-field`, `generate`, `new`, `pack --create`, `epf-copyinfo`. What is adapted to this template is the way of working, because a successful load does not prove a bracket file correct (`.cursor/skills/1c-metadata-manage/SKILL.md → Hard rule`).

**Before the edit**

- The user asked for this change; its volume is the request, no more. A rebuild of the design (the author's list in [docs/workflow-reference.md](docs/workflow-reference.md)) needs an explicit request in the task.
- The object is not locked by vendor support (`1c-metadata-manage/docs/support-manage.md`) and is captured where the project uses a configuration repository (`1c-repository-manage`).
- The infobase is `dev` / `test` (`INFOBASE_ROLE`). Without a test infobase nothing proves the edit: the change is a manual package (`1c-change-package`).
- No approval or review by a person is part of this procedure: the agent runs it from start to end. The one exception is step 8: a commit into a shared configuration repository waits for the acceptance its own rules require.

**Where to be careful**

- `"unverified": true` / `--unverified` lifts a refusal of the author's own check. Use it when the task cannot be done otherwise; name the case in the report. If steps 5–7 do not confirm it → another way or a package.
- New elements in forms of layout version 10, 13 or 15 (`design` prints it) use templates reduced by statistics, not confirmed by the platform; the author confirms behaviour mostly on 8.3.27. On another build the thick-client check covers every changed element, not a sample.
- A panel with `auto_fill` takes the texts of its standard buttons from the platform: `set_button_text` on such a button (the «Действия» submenu) changes the file but not the screen. Add a button of your own instead.
- Changing an element type (`change_type`) or removing an element: common modules of the configuration may address it by properties of the old type, and the skill reads only the form module. Search the code that receives the form; step 6 opens it.
- Build with the commands of `frm_json.py`, not with a script over `frm_codec`: such a script once wrote a second BOM into the section, Designer loaded the form without a remark, and the client failed with «Ошибка формата потока». `validate` refuses such a file.
- A new form: its metadata (`Forms/<Имя>.xml`, registration in the object) is created through `1c-metadata-manage`, with an existing ordinary form of the same configuration as the sample; `new` / `generate` fill the content, `pack --create` makes the container.
- `epf-copyinfo` changes the `.epf` / `.erf` itself: `--dry-run` first, then `-o` to a new file; run it after an `ibcmd` build, Designer does not need it.

**Not used** — the parts that remove protection:

- editing the text of `form.frm` by hand, or `encode` of the raw tree (level 0): nothing checks the meaning. Edit the level 1 JSON instead: `encode` validates it;
- `--force` on a directory with an external builder, and `unpack --force` in the sources: they overwrite somebody's newer files. On a scratch copy `unpack --force` is fine.

**Procedure.** `S` — the form in the sources, `W` — a scratch directory.

1. Copy `S/Ext/Form.bin` to `W/orig/Form.bin` (the backup, never touched again) and to `W/work/Ext/Form.bin`; record sha256. Run `validate` and `lint` on the original: a fatal finding, or `raw` in `decode` for the element being changed → package. For a new form there is no original: start from `new`.
2. Write `W/ops.json`. Edit the copy:

   ```bash
   python3 .cursor/skills/form-ordinary/frm_json.py edit "$W/work/Ext" --ops "$W/ops.json" -o "$W/work/Ext/form.frm" --bsl "$W/work/Ext/form.bsl" --bsl-out "$W/work/Ext/form.bsl" --config "<каталог выгрузки>" --render "$W/cmp.png"
   ```

   Attribute on a form: `add-field`; a form from a description: `generate`; both with the same `-o`, `--config` and `--render`.
   Code at the end of an existing procedure: the operation `{"op": "insert_into_procedure", "name": "ПриОткрытии", "body": ["…;"]}`; a new procedure: `append_procedure`. Never look for a procedure end with a script of your own: a line often reads `КонецПроцедуры // ПриОткрытии()`, a search for the bare word skips it, and the code lands in the next procedure without any compile error.
   Other module edits: `unpack "$W/work/Ext"`, edit `form.bsl` (keep the UTF-8 BOM and CRLF), `pack "$W/work/Ext"`. BSL gates apply to `form.bsl`. Do not work around a refusal by another tool. A report line marked as not confirmed by the platform («шире проверенного», «не проверялось») is checked in steps 5–7 and named in the report.
   After `remove_element` / `rename_element` fix every module line named in the warning «модуль формы обращается к имени»: the form opens with the old name and fails later, when the line runs. To bind an already bound field to other data, `bind` refuses: remove the element, add it again and bind; carry over its handlers, anchors and look.
3. Read the result back with **the other codec** — this tool does not re-read the container it packed: `python3 tools/ordinary-form.py unpack "$W/work/Ext/Form.bin" "$W/check"`, then `cmp "$W/check/payload/form" "$W/work/Ext/form.frm"` and `cmp "$W/check/payload/module" "$W/work/Ext/form.bsl"`. Both must be identical.
4. `diff --meaning "$W/orig/Form.bin" "$W/work/Ext/Form.bin"` lists only the intended changes. It has two parts: the layout and the module («Модуль: изменений N», the changed, added and removed procedures with their lines). Compare the procedure names with the task: a changed procedure the task does not name is a defect, «Смысловых изменений разметки: 0» says nothing about the code. Put the module part into the report. No new `validate`, `lint` or `bindings_lint` findings; look at `cmp.png`.
5. **Load.** Put the built file into the working tree, uncommitted, and load it into the test infobase (`/update1cbase`), database update included. Run `/CheckModules` in the modes of the form (`-ThickClientOrdinaryApplication`). When a check of the whole main configuration is not agreed (`designer-batch-checks.mdc`), step 6 compiles the changed module: say so in the report.
6. **Open.** `1c-thick-client-test`, step `open_form`: on a filled document, not an empty one (an empty one may refuse to open or skip the changed branch); `expect_elements` names the elements the change must show, those added by code at opening included. The step is PASS, the form is on the screenshot, and the agent compares it with `cmp.png` — changed elements in place, captions not cut, nothing overlaps. The scenario cannot press form buttons: a new handler is checked through what the scenario can call; what it cannot is reported as «не проверено», not as passed.
7. **Export.** Export the form from the infobase (`/getconfigfiles`, partial) into scratch, unpack it with `tools/ordinary-form.py`, and compare with step 3: identical sections, or a `diff --meaning` where every line is explained. This exported file goes into the sources and is committed.
8. **Repository-bound project.** The commit waits for acceptance when `1c-repository-manage/docs/repo-sdlc.md` step 3 requires it. Commit the forms separately from the other objects; when the project has a test repository, there first (`tools/designer-batch.sh --repository-path …`). Exit code 139 or an empty `/Out` means Designer crashed on the form: restore `W/orig/Form.bin` in the sources and the infobase, release the lock, report. Do not repeat the same run.
9. **Release gate.** The agent writes the list for `--bin-exported` itself: only `Form.bin` files that passed steps 3–7, one path per line. Keep the evidence (sha256, screenshots, logs) in `out/form-ordinary/`, headless — `<task-dir>/evidence/`. `Interface.bin` is never put there by the agent.

Any failed step → restore `W/orig/Form.bin` in the sources and in the infobase, fix `ops.json` and start again from the backup; the attempt budget is `FIX_MAX_RETRIES`. Budget exhausted → `1c-change-package` and a report.

Report under `Metadata tooling:` — operations, sha256 before / built / exported, results of steps 3–9, and what was not confirmed.

### First use on a platform build — recommended, not a condition

Worth doing once per platform build on a disposable infobase with forms of the project (never put them into this repository):

1. **Round trip.** All ordinary forms of the export: text → JSON → text is byte-identical, and both codecs read the same sections.
2. **Edits.** About 10 forms of different kinds, sizes and layout versions, with the operations the project needs; include `unverified` cases if they are needed.
3. **Platform.** Load, module checks, open and save in Designer, export without unexplained differences; the thick client opens the form, the new elements work, the window is resized.
4. **Repository.** Commit to a test repository and a fresh checkout, no Designer crash.

What failed goes into `openspec/project.md` as a restriction of the project.

> **Досье формы с модулем:** `brief` → `code-task.md` и `docs/brief-code.md` → `brief --code-notes`; после сборки досье — два раздела `docs/brief.md`, «Порядок чтения» и «Обзор `brief.md`» (около 10 КБ вместе), остальное по нужде. Для этого остальной текст не нужен.

# form-ordinary

Навык работает с формами обычного приложения 1С 8.x — файлами `form.frm`, которые выгружает конфигуратор (выгрузка конфигурации или внешней обработки в файлы). Навык переводит файл в JSON и собирает его обратно байт в байт, **правит форму перечнем операций**, строит форму по описанию и рассчитывает раскладку элементов при заданном размере окна. Нужна только стандартная библиотека Python 3; команды запускаются из каталога навыка (`python3 frm_json.py …`; у нас — по пути `.cursor/skills/form-ordinary/frm_json.py`).

Карта формата (`FORMAT.md`) описывает каждую позицию файла: имя поля, вид значения и смысл. По имени поля из карты свойство называют в `set_property` и `diff --meaning`. Позиция, у которой в карте нет имени, называется `u<индекс>` и переносится без изменений.

**Родитель** — панель или форма, на которой лежит элемент. **Корпус** — набор настоящих форм из конфигураций, по которому проверялись карта и операции.

## Быстрый маршрут по справочникам навыка

Открывайте только раздел, нужный для текущей операции (весь справочник целиком читать не нужно):

| Задача | Файл |
|---|---|
| С чего начать (новая форма vs правка существующей, правило «править только по просьбе», порядок работы) | [docs/workflow-reference.md](docs/workflow-reference.md) |
| Работа с `Form.bin`, визуальный предпросмотр, растяжение в предприятии, вывод реквизита и полный список команд `frm_json.py` | [docs/commands-reference.md](docs/commands-reference.md) |
| Разбор формы, операции и правила правки (`edit`), ядро кодека | [docs/editing-reference.md](docs/editing-reference.md) |

## Тема → файл

| тема | файл |
|---|---|
| Кодек: формат JSON, карта позиций, смысловой дифф, чего кодек не делает. | `docs/codec-format.md` |
| Кодек: как устроены блоки — кнопки, элементы, родитель и блок координат, данные, список выбора, меню, колонки, шрифт. | `docs/codec-blocks.md` |
| Модуль формы, реквизиты, описатель типа: `append_procedure`, `insert_into_procedure`, `add_attribute`, `remove_attribute`, `bind`, `set_event`; набор «Выбор периода»: `add_period_choice`; сворачиваемая панель настроек: `add_collapsible_panel`. | `docs/edit-module-data.md` |
| Шрифт и кнопка-меню: `set_font`, `set_menu_mode`. | `docs/edit-font-menu.md` |
| Подменю и разделитель панели (`add_button` с `kind`, `parent`), место кнопки (`before`/`after`/`index`, `move_button`), нижняя панель формы, «Провести» и «Отмена проведения», стандартные действия по видам форм, картинка и сочетание клавиш кнопки: `set_button_picture`, `set_button_shortcut`. | `docs/edit-buttons.md` |
| Колонки: вложенный элемент (`set_column_control`, заведение и снятие), первая и последняя колонка, колонка списка значений, колонка таблицы формы списка. | `docs/edit-columns.md` |
| `set_property` — общая операция свойств по имени карты. | `docs/edit-setprop.md` |
| Свойства самой формы и перевёрнутые флаги (`"form": true`), размер формы и направляющие края (`normalize_guides`), обработчики событий формы, шрифт формы, «Сохраняемые значения». | `docs/edit-formprops.md` |
| Связь по типу (`set_type_link`), кнопки, элементы, колонки и страницы панели; что операции ведут сами; чего редактор не умеет. | `docs/edit-rules.md` |
| Привязки границ: `set_anchors`, `normalize_anchors`, `repair_anchors`, встречные записи, роли осей; формы, которые не растягиваются в предприятии. | `docs/anchors.md` |
| Страницы самой формы: `add_form_page`, `remove_form_page`; перестановка страниц панели и формы: `move_page`, `move_form_page`, место новой страницы (`before`/`after`/`index`). | `docs/form-pages.md` |
| Один дизайн формы: `set_view`, `design`. | `docs/design.md` |
| Раскладка при размере окна (`layout`, `relayout`), рендер (`render`) и его калибровка по снимкам. | `docs/layout.md` |
| Форма с нуля: `new`, `generate` без `--form`, `remove_attribute`; сквозной пример — обработка с парами, датой, флажком, переключателями, полем выбора, многострочным полем, таблицей, закладками и нижней панелью; входные форматы, о которые спотыкаются. | `docs/from-scratch.md` |
| Генерация формы по описанию (`generate`): блоки, поле выбора со списком, многострочное поле, переключатели, поле картинки, подвал под растянутой таблицей, «рядом» (ряд, блок справа, две области с разделителем), исходная форма, отказы, формы списков и обработок, чего генерация не делает. | `docs/generate.md` |
| Разбор формы для LLM: порядок чтения досье `brief`, вопросы дизайна, формат замечания с источником и важностью, отчёт человеку. | `docs/brief.md` |
| Разбор кода формы моделью до досье: порядок жизни формы, что искать в модуле, схема записей `code-notes.json`, что навык проверяет и что рисует. | `docs/brief-code.md` |
| Редкие случаи разбора кода: `Выполнить`, таймер, кнопки, созданные кодом, оформление строк, псевдонимы, свойства формы. Читать, только когда на раздел ссылается задание. | `docs/brief-code-rare.md` |
| Линтер ритма (`lint`): роды замечаний, показатели, диапазон большинства, исключения. | `docs/lint.md` |
| Описание по готовой форме (`describe`): блоки словаря `generate`, ключ `skipped`. | `docs/describe.md` |
| `Form.bin`: раскладка и сборка (`unpack`, `pack`), когда они выполняются, каталог с внешней сборкой, отказы. | `docs/formbin.md` |
| Внешняя обработка и отчёт `.epf`/`.erf`: таблица ссылок `copyinfo`, когда обработку, собранную `ibcmd`, надо дополнить (`epf-copyinfo`), что дописывается, отказы; форма внешней обработки или отчёта с привязками к реквизитам и табличным частям (`--root-xml`) от формы до сборки. | `docs/epf.md` |
