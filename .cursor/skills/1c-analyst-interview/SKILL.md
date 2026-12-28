---
name: 1c-analyst-interview
description: "Break a meeting transcript, minutes or customer correspondence down into quoted facts, hypotheses, gaps, questions to the customer and risks. Use for «разбери интервью», «разбери встречу/переписку», «собери требования», «какие вопросы задать заказчику»."
---

# 1c-analyst-interview — interviews, minutes, correspondence

Turns raw customer material into a verifiable `elicitation.md`: facts with exact quotes are kept apart from hypotheses, gaps and open questions. Shared rules — [`docs/analyst-conventions.md`](docs/analyst-conventions.md), read first.

When the goal is a list of tasks after a call rather than requirements for one topic, use `meeting-to-tasks`.

## Inputs

- Ready text: a transcript exported from a conferencing service, minutes, letters, notes (`.md`, `.txt`, `.docx`), an Omnidesk thread or a Jira issue read through its MCP server. No API key is needed.
- Audio or video: the `transcribe` skill. It sends the recording to the external Gemini API — say so before the first run if the recording holds personal or confidential data. No key or `ffmpeg` → ask for a text transcript instead of stopping.
- An automatic transcript mishears names, numbers and 1C terms. A figure or term that decides a requirement is confirmed with the customer, not taken from the transcript alone.

## Procedure

1. Determine `<case>` and the output path (conventions §1). Read every listed source in full.
2. Fill the four tables without mixing layers:
   - **Факты с цитатой** — only what the source states directly; each row has a short exact quote, the file and a timecode or paragraph.
   - **Гипотезы** — interpretations of how it works in the business or in 1C; each with a way to verify it.
   - **Пробелы и вопросы заказчику** — what is missing, whom to ask, possible answers, whether it blocks the requirements document.
   - **Риски и ограничения** — deadlines, rights, updates of the standard configuration, integrations, personal data, organisation.
3. Check the 1C objects the customer mentioned (conventions §2) and fill the glossary: term as spoken → business meaning → 1C object with its status.
4. Answer with the number of facts, hypotheses, blocking questions and risks, the file path, and the list of questions ready to be sent. Do not design the solution before the gaps are recorded.

## Output — `elicitation.md`

```markdown
# Разбор интервью: <название>

- **Кейс:** `<case>`
- **Источники:** `<файлы и даты>`
- **Участники:** `<роли, без лишних персональных данных>`

## 1. Цель и контекст (3–5 строк)

## 2. Факты с цитатой

| ID | Факт | Цитата и источник (файл, таймкод / раздел) | Процесс или объект 1С |
|---|---|---|---|
| F-01 | ... | «...» (`2026-12-01-sales.md`, 04:12) | ... |

## 3. Гипотезы

| ID | Гипотеза | На чём основана | Способ проверки |
|---|---|---|---|
| H-01 | ... | F-01 | Проверить в метаданных / уточнить у заказчика |

## 4. Пробелы и вопросы заказчику

| ID | Вопрос | Кому | Варианты / пояснение | Блокирует ТЗ? |
|---|---|---|---|---|
| Q-01 | ... | Владелец процесса | Вариант А / Вариант Б | Да / Нет |

## 5. Риски и ограничения

| ID | Риск / ограничение | Категория | Влияние | Мера снижения |
|---|---|---|---|---|
| R-01 | ... | Права / Типовая / 152-ФЗ / Сроки | Высокое | ... |

## 6. Термины заказчика

| Термин в речи | Значение в бизнесе | Соответствие в 1С (статус проверки) |
|---|---|---|
| ... | ... | ... |
```

Attribution and licence: [`NOTICE.md`](NOTICE.md).
