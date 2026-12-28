---
name: 1c-analyst-acceptance
description: "Build a checklist for manual functional acceptance of a 1C change by a person: roles, source data, steps, boundary cases, refusals, limitations; also the functional handoff after delivery. Use for «чек-лист приёмки», «как принять доработку», «передать на проверку аналитику/заказчику»."
---

# 1c-analyst-acceptance — manual functional acceptance

A document by which an analyst, tester or key user checks a change by hand: visible behaviour against the agreed requirements. Shared rules — [`analyst-conventions.md`](../1c-analyst-interview/docs/analyst-conventions.md), read first.

It is for people. Agent-run checks stay where they are — `.cursor/rules/1commerce-functional-testing.mdc`, `1c-business-tests`, `1c-ui-regression` — and this checklist neither replaces them nor counts as their result.

## Two situations

- **Before or during development** — the checklist is built from the requirements (`tz.md`, `process.md` or an OpenSpec change). State that the delivered version was not compared yet.
- **After delivery (functional handoff)** — compare the requirements with what was actually delivered and with the verification evidence. Describe the behaviour that shipped, name the revision, and list the differences from the agreed requirements. For a changed form refer to the agreed mockup if there is one.

## Procedure

1. Read the requirements and, after delivery, the actual change and its known limitations.
2. Check the names of screens, forms, reports, buttons and roles (conventions §2).
3. Fill [`templates/acceptance-1c.md`](templates/acceptance-1c.md) in the words the user sees on screen:
   - **context** — the business problem, what changed in the user's work, affected screens, what is outside the check;
   - **preconditions** — test infobase, users with the needed roles, settings, source data;
   - **scenarios** — action, expected result, an empty «Отметка» column.
4. Cover what applies to this change; the rows of the template are examples:
   - the main path from entry to the final report or print form;
   - boundaries: empty values, zero amounts, repeated posting, cancelled posting, another period;
   - refusals: insufficient rights, a business rule, invalid input — the user gets a clear message.
   Every `Must` requirement has at least one row; an expected result is observable («в колонке "Сумма" 1 200,00»), not «работает корректно».
5. Keep the checks already performed (by whom, on which version) apart from the steps the recipient still has to do. Never fill in the marks yourself.
6. List known limitations and what to collect when the result differs: user and role, infobase, document number and date, report variant, period and filters, exact message, screenshot.
7. Save `acceptance.md`. In the answer: the number of main, boundary and refusal checks, uncovered requirements, the file path.

Attribution and licence: [`NOTICE.md`](../1c-analyst-interview/NOTICE.md).
