---
name: 1c-analyst-process
description: "Describe a business process in 1C as-is and to-be: passport, steps, roles, documents and registers, bottlenecks, diagram. Use for «опиши процесс», «as-is / to-be», «схема процесса», «кто что делает в 1С», before a requirements document that changes how people work."
---

# 1c-analyst-process — as-is / to-be process description

Records how the work goes now and how it should go, and which real 1C objects and roles take part in each step. Shared rules — [`analyst-conventions.md`](../1c-analyst-interview/docs/analyst-conventions.md), read first.

A change that does not touch the order of work or responsibilities (a report column, a print form) does not need this document: go straight to `1c-analyst-tz`.

## Procedure

1. Read `elicitation.md` of the case or the user's description; fix the process boundaries: what starts it, what it ends with, what stays outside.
2. Describe as-is: trigger, input, output, roles, manual operations, control points, bottlenecks. What nobody confirmed is an assumption.
3. Describe to-be: in the difference table show what changes and which problem it removes. A step whose effect is not known is an open question, not a promise.
4. Reconcile the objects, registers, roles and reports of every step (conventions §2) and fill the matrix.
5. Draw the diagram:
   - default — Mermaid inside the document by `mermaid-diagrams` (with its text sidecar);
   - for the customer, a presentation or a Word file — a self-contained HTML+SVG by [`docs/presentation-diagram.md`](docs/presentation-diagram.md);
   - no diagram if the table already shows the same thing.
6. Save `process.md`. In the answer: key changes, checked and unconfirmed objects, open questions, file paths.

## Output — `process.md`

```markdown
# Описание процесса: <название>

- **Кейс:** `<case>`
- **Источник проверки:** `<конфигурация и релиз / выгрузка>` или «Конфигурация не подключена»

## 1. Паспорт процесса

| Параметр | Значение |
|---|---|
| Владелец процесса | ... |
| Что запускает | ... |
| Входные данные | ... |
| Результат (документ / статус в 1С) | ... |
| Периодичность и объём | ... |
| Границы | ... |

## 2. Как сейчас (as-is) и узкие места

## 3. Как должно быть (to-be)

| Этап | Как сейчас | Как должно быть | Какую проблему снимает |
|---|---|---|---|

## 4. Шаги, роли и объекты 1С

| Шаг | Роль / подразделение | Действие | Объект 1С | Роль доступа в 1С | Статус проверки |
|---|---|---|---|---|---|

## 5. Схема процесса

## 6. Факты, предположения и открытые вопросы
```

Attribution and licence: [`NOTICE.md`](../1c-analyst-interview/NOTICE.md).
