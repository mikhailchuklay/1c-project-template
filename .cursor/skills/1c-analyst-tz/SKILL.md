---
name: 1c-analyst-tz
description: "Draft a requirements document for 1C (ТЗ, ЧТЗ, PRD) checked against real metadata, rights and reports, with solution options. Use for «напиши ТЗ», «подготовь ЧТЗ», «постановка задачи для заказчика». For an internal development change use OpenSpec."
---

# 1c-analyst-tz — ТЗ, ЧТЗ, PRD for 1C

Prepares a requirements document that the customer can approve and a developer can implement, based on the actual configuration. Shared rules — [`analyst-conventions.md`](../1c-analyst-interview/docs/analyst-conventions.md), read first.

## Choose the format

- **ЧТЗ** — a local change: a report, a print form, a filling rule, an extension.
- **ТЗ** — a new document, a subsystem, an exchange, a changed process and rights.
- **PRD** — a product initiative with business metrics.

The work is internal and nobody signs a document → skip this skill, use `/opsx:propose`.

## Procedure

1. Read `elicitation.md` and `process.md` of the case if present, the Jira issue, and what was already agreed.
2. Reconcile every affected object (conventions §2). For this document the check covers, where the change touches them:
   - [ ] object, type, synonym, attributes, tabular sections;
   - [ ] rights, roles, RLS;
   - [ ] recorders and movements of the affected registers;
   - [ ] dependent reports and DCS schemas;
   - [ ] form items, attributes and commands;
   - [ ] subscriptions, predefined items, impact, extension layer.
3. Look for a standard way first: a setting, a БСП mechanism, a report variant.
4. Give 2–3 solution options (standard setting / extension / change of typical objects) with honest pros, cons, effect on updates of the standard configuration, and a recommendation. Only one is workable → say why the others fall away instead of inventing them. A change of typical objects is justified separately.
5. Write the requirements: priority (`Must` / `Should` / `Could` / `Won't`), observable criterion, source. Business rules — on concrete data examples, including empty, zero, repeated and forbidden cases. Forms — captions and behaviour the user sees.
6. Fill [`templates/tz-1c.md`](templates/tz-1c.md) and save `tz.md`. Section names follow the template; for a small ЧТЗ drop sections that do not apply rather than fill them with filler.
7. In the answer: checked objects, the recommended option, blocking questions, the file path. Then offer `humanizer-ru`, and after approval — `/opsx:propose` with this file as input.

## Do not

- put BSL code or query texts into the document;
- invent effort estimates, deadlines or names of approvers;
- hide an unchecked name among the facts;
- treat the draft as approved: implementation starts after the user's decision.

Acceptance is tied to the checklist from `1c-analyst-acceptance`. Attribution and licence: [`NOTICE.md`](../1c-analyst-interview/NOTICE.md).
