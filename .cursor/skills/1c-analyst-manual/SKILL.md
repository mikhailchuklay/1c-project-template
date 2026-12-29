---
name: 1c-analyst-manual
description: "Write a 1C user manual or work procedure with the real captions of forms, buttons and access roles. Use for «инструкция пользователя», «памятка», «регламент работы в 1С», «как пользователю сделать…». Screenshots — skill instruction-screenshots."
---

# 1c-analyst-manual — user manual and work procedure

Writes a step-by-step text for an accountant, HR officer, manager or administrator. Shared rules — [`analyst-conventions.md`](../1c-analyst-interview/docs/analyst-conventions.md), read first. Division of work: this skill owns the text and its check against the configuration, `instruction-screenshots` owns capturing and marking up the images.

## Principles

1. **Screen language.** «Провести и закрыть», «Подразделение», the «Зарплата» section — exact captions and synonyms from the form. System names only in a separate note for the administrator.
2. **Checked names.** Sections, forms, fields, buttons and roles are checked by `get_form_structure`, `search_forms`, `get_object_dossier`, `get_access_rights` or by `Form.xml` / `Rights.xml`. Captions can also be changed by code, functional options and user settings, so the running client is the final evidence. What was not checked goes to section 7 of the template.
3. **One action — one step.** Numbered, short, with an example of filling the field.
4. **Rights first.** The manual starts with the role and settings without which the section or button is not visible.

## Procedure

1. Read `tz.md` and `process.md` of the case if present; determine the reader and the operation. Several operations → several manuals or operations in one file, each with its own result.
2. Check the captions and roles (principle 2).
3. Fill [`templates/manual-1c.md`](templates/manual-1c.md): purpose, preconditions, steps, fields, typical errors, questions. Drop sections that would be empty; include only errors and questions known from the configuration, the requirements or support, not invented ones.
4. Screenshots needed («со скриншотами», a new employee, an unfamiliar form) → take them by `.cursor/skills/instruction-screenshots/SKILL.md` on a test infobase: one action — one image, numbers on the image equal step numbers. Walking through the steps for the capture is also the check of the text: correct the step where the screen differs. No client available → list the places for screenshots in section 7.
5. Save `manual.md` (images next to it in `img/`). Section 7 is internal: remove it from the copy for users.
6. In the answer: the file path, confirmed and unconfirmed captions, missing screenshots. Finishing and Word — conventions §5–6.

## Do not

- include BSL code or describe how modules work inside;
- invent menu sections, buttons or messages when the form was not checked.

Attribution and licence: [`NOTICE.md`](../1c-analyst-interview/NOTICE.md).
