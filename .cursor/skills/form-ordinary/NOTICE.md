# Third-party notices — `form-ordinary`

This skill is vendored from a third-party project. The notice below is
reproduced as the licence requires; it applies to every file of this directory
except this notice and the platform pictures (see below), and travels with every copy of the skill, including installed
ones (`<tool>/skills/form-ordinary/NOTICE.md`).

## dreamadv81/form-ordinary

- Upstream: <https://github.com/dreamadv81/form-ordinary>
- Pinned commit: `a0f52949cb98217a9e6416ee2a007307b48af816` (2026-11-16,
  «перестановка страниц панели и формы»)
- Licence: MIT
- Received through `comol/ai_rules_1c` at `54e4fe8` (2026-12-28), directory
  `content/skills/form-ordinary/`

Vendored: the upstream `form-ordinary/` directory, byte for byte from the pinned
commit (`git archive <commit> form-ordinary`). Not vendored: the upstream
`README.md` (installation for a bare Claude Code setup; the installer of this
ruleset places the skill), `.gitignore`, and `LICENSE` (its text is reproduced
below). Upstream does not publish its test suite (it runs on forms of real
configurations); `frm_json.py selftest` is the shipped self-check.

**Differences of this template (`1c-project-template`) from `comol/ai_rules_1c`:**

- in `SKILL.md`, the section *Ruleset integration* is replaced by *Use in this
  template*: all operations stay available, edits go through a scratch copy, a
  read-back by the second codec, and the test infobase, run by the agent;
- paths point to `.cursor/skills/form-ordinary/`.

Code changes of this template (re-apply after a re-sync; checked by `selftest`):

- `frm_codec/edit/module.py`: `append_procedure` puts the procedure before the
  module body statements (`body_place`) — upstream appended it to the end of the
  file, and a form whose module ends with statements stopped opening;
- `frm_codec/edit/module.py`, `frm_json.py`: `edit` warns when the form module
  still uses the name of a removed or renamed element (`stale_name_lines`);
- `frm_codec/edit/module.py`, `frm_codec/edit/ops.py`: operation
  `insert_into_procedure` — code lines at the end of an existing procedure found by
  name, with `КонецПроцедуры // Имя()` recognised as its end;
- `frm_codec/edit/module.py`, `frm_codec/formsource.py` (`read_module`),
  `frm_json.py`: `diff` and `diff --meaning` also compare the form modules and list
  the changed procedures — upstream compares the layout only; the totals read
  «Изменений разметки» / «Смысловых изменений разметки»;
- the matching export, self-check and wording in `frm_codec/edit/__init__.py`,
  `frm_codec/selftest.py`, `frm_codec/brief/editing.py`, `docs/edit-rules.md`,
  `docs/edit-module-data.md`, `docs/editing-reference.md`,
  `docs/commands-reference.md`.

**Changes made by `comol/ai_rules_1c` — `SKILL.md` and companion `tools/` only:**

- in `SKILL.md`, the frontmatter `description` is replaced by a short English
  trigger description (the ruleset caps skill descriptions; upstream's Russian
  one is several times longer), and a section *Ruleset integration* is inserted
  after the frontmatter (replaced here, see above); bulky reference sections moved
  to `docs/workflow-reference.md`, `docs/commands-reference.md` and
  `docs/editing-reference.md`;
- under `tools/`, two read-only ruleset companion scripts built on top of
  upstream `frm_codec` without editing upstream's modules:
  - `tools/bindings_lint.py` — data-binding and BSL event-handler linter
    (`BindingList` integrity, metadata UUID & tabular/list column resolution,
    `TableBox` value-type check, control-vs-type mismatch, unbound controls,
    and missing `form.bsl` handler procedures);
  - `tools/browser_preview.py` — standalone offline HTML browser preview with
    interactive element inspector, guides and `TabOrder` overlays, resize
    presets (`100%`, `+25%`, `+50%`, `min`, `max`), multi-page tab switching,
    integrated diagnostics, and `--before` visual diff.

Apart from the changes listed above, everything else — the rest of `SKILL.md`, `FORMAT.md`, `docs/`, `schema/`,
`frm_json.py`, `frm_codec/` — is upstream's and stays in Russian, as upstream
wrote it; do not translate or edit it here, so that a re-sync stays a clean copy.

**Platform pictures are not under the MIT licence.** Upstream takes the 299 images
of `frm_codec/data/platform_pictures/` from the 1C:Enterprise 8.3.27 platform;
their rights belong to 1C (фирма «1С»), as upstream states. They are included
here by the template owner's decision of 2026-12-29, unchanged, only to draw
form previews.

### Re-sync

1. Take the new `content/skills/form-ordinary/` of `comol/ai_rules_1c`.
2. Replace this directory's files, keeping *Use in this template* of `SKILL.md`
   and this notice.
3. Check that the companion `tools/` still match the private `frm_codec` helpers
   they call (`metadata._object`, `br_facts._Names`, `ed_columns._column_base`,
   `dp._id_of`, `dp._type_guid`, `guides._all_guides`).
4. In the CI queue: `frm_json.py selftest` ends with «Самопроверка пройдена», and
   the companion-tools regression test passes.
5. Update the pinned commits here and in `References.md`. A new version of the
   codec is a reason to repeat the first-use run (`SKILL.md`).

### MIT License

```text
MIT License

Copyright (c) 2026 dreamadv81

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Additional references for `tools/`

### mussolene/1c_hbk_bsl

- Upstream: <https://github.com/mussolene/1c_hbk_bsl>
- Reference release: `v0.8.74` (2026-12-04, ordinary form visual preview)
- Licence: MIT

Concept reference for interactive visual ordinary-form preview in
`tools/browser_preview.py` (clean-room Python/HTML implementation over
`frm_codec.render`; no TypeScript code or binary assets copied).

```text
MIT License

Copyright (c) 2024 1C HBK BSL Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Functional reviews (ideas only, no code copied)

- Infostart publication <https://infostart.ru/1c/tools/2838728/> and Habr digest
  <https://habr.com/ru/companies/infostart/articles/1115096/> — functional
  ideas for browser-based ordinary-form inspection (guides, tab-order overlay,
  resize presets, before/after visual diff) and data/event binding linting.
