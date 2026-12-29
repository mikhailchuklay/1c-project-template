# Отчёт `out/thick-client-check.json`

Контракт стабилен: шаг гейта `thick-client:<сценарий>` (`tools/release-gate.sh --thick-client-scenarios`, иначе `RELEASE_GATE_THICK_CLIENT_SCENARIOS`) читает поля ниже.

Коды процесса обёртки: `0` все шаги PASS, `1` FAIL или тайм-аут, `2` отказ запуска, `3` нет Xvfb.

Поля корня:

- `command` — командная строка, пароль заменён на `***`
- `platform` — сборка платформы, как её вернул сеанс (если сеанс не дошёл до отчёта обработки — каталог платформы из запуска)
- `infobase_kind`, `infobase` — база этого прогона, с учётом `--infobase`
- `user` — пользователь; пустая строка значит вход без `/N`
- `mode` — `Обычное приложение`, когда обработка успела записать отчёт
- `started`, `finished`
- `process_exit` — код процесса `1cv8`
- `timeout` — сработал общий тайм-аут
- `blocked_modal` — заголовок неизвестного модального окна, из‑за которого прогон остановлен
- `verdict` — `PASS` или `FAIL`
- `steps[]` — `index`, `action`, `status`, `seconds`, `error`, `rows`, `nonempty`, `pdf_error`, `ref`, `layout_key`, `print_path` (`method`, `external`, `form`, `print_form`), `print_path_note`, `call`, `log_errors[]` (ошибки журнала из модулей объекта шага, из-за них шаг FAIL), `known_log_errors[]` (те же, но названные в сценарии), `files[]` (`path`, `size`, `sha256`)
- `startup_dialogs[]` — снимок и, если есть, `note` (кнопка или щелчок по доле окна)
- `out_log_tail`
- `event_log` — файл журнала, `extract`, `error`; `checked` — журнал прочитан; `not_checked_reason`; `other_errors` — число ошибок этого сеанса из других модулей (на итог не влияют)

Рядом пишется `out/thick-client-check.txt` с теми же фактами. В сдачу кладут JSON и PDF/PNG в `<task-dir>/evidence/`.
