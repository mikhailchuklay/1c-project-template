#!/usr/bin/env bash
# Гейт релиза: агент-разработчик запускает его перед сдачей в review (headless-agent.mdc п. 5).
#
# Командные строки проверок зафиксированы здесь — агент их не собирает и не пересказывает.
# Два режима (--mode; по умолчанию выбирается по .dev.env):
#
# extension — правка расширения (задан EXTENSION_NAME). Шаги по порядку:
#   clean-tree        в каталоге расширения нет незакоммиченных правок (отчёт привязан к SHA HEAD);
#   contains-main     ветка содержит origin/<основная> (как tools/stand-load-guard.sh) либо основная ветка
#                     ушла вперёд только нейтральными путями (документация — tools/merge-slot.sh);
#                     без удалённого репозитория origin — локальная main/master;
#   conflict-markers  в отслеживаемых текстовых файлах HEAD нет маркеров конфликта слияния;
#   version           <Version> в Configuration.xml выше последнего релиза, тега с этим номером нет;
#   check-bsl-calls   tools/check-bsl-calls.py по каталогу расширения;
#   bin-files         в разнице с базой (--base, иначе merge-base с основной веткой) нет добавленных и изменённых
#                     Ext/Form.bin и Ext/Interface.bin, кроме перечисленных в --bin-exported (см. main-config);
#   check-1c-standards
#                     tools/check-1c-standards.py по каталогу расширения: стандарты разработки и требования
#                     «1С:Совместимо» (см. main-config); сравнение с той же базой, что у bin-files, без базы —
#                     все находки каталога;
#   load              (только с --load) двухшаговая загрузка исходников HEAD в базу из .dev.env;
#   check-modules     /CheckModules … -Extension <имя> через tools/designer-batch.sh; с настройкой
#                     RELEASE_GATE_SKIP_UNCHANGED_EXTENSION=1 (или --skip-unchanged-extension) шаг не выполняется,
#                     когда в <база>..HEAD нет изменений в каталоге расширения: запись «пропущен: расширение
#                     не менялось» (status SKIPPED, skip_ok), а не PASS; без базы пропуска нет;
#   check-can-apply   /CheckCanApplyConfigurationExtensions -Extension <имя> через designer-batch.sh;
#   Расширение в хранилище (REPOSITORY_PATH задан — это хранилище расширения) или явный --base:
#   сравнение с базой. База — --base, по умолчанию merge-base с основной веткой;
#   (--baseline, до правок) check-modules и check-can-apply на базовом состоянии → out/release-gate-baseline/;
#   check-bsl-calls   по HEAD и по базе: валят только новые находки;
#   load              /LoadConfigFromFiles <каталог расширения> -Extension <имя> -listFile <файлы base..HEAD>
#                     с параметрами хранилища (designer-batch.sh --repository) + vrunner infobase update;
#                     XML объектов-владельцев в список не добавляются: загрузка модуля формы не требует
#                     захвата документа (MVKT-7298); без хранилища — прежняя загрузка vrunner;
#   check-modules, check-can-apply
#                     новых замечаний к базовой линии нет (без базовой линии — все замечания ⊆ --accepted);
#                     параметры хранилища этим шагам не нужны: строка «Соединение с хранилищем
#                     конфигурации не установлено» в /Out информационная.
#   build-cfe         /DumpCfg <файл> -Extension <имя> через designer-batch.sh (или --cfe готовый файл);
#   sha256            контрольная сумма собранного .cfe;
#   demo:<база>       (только с --demo-bases) проверка на демо-базах актуальных версий БП;
#   thick-client:<файл>
#                     (с --thick-client-scenarios или RELEASE_GATE_THICK_CLIENT_SCENARIOS)
#                     обычные формы через tools/thick-client-check.sh, после demo:*.
#
# main-config — правка основной конфигурации в проекте «только хранилище 1С» (EXTENSION_NAME пуст,
# REPOSITORY_PATH задан; или явно --mode main-config). Типовая на поддержке несёт сотни своих
# замечаний, поэтому проверки сравниваются с базовой линией, а не с нулём:
#   (--full-check --baseline, до правок) check-modules и check-config на базовом состоянии → out/release-gate-baseline/;
#   clean-tree        в рабочем дереве нет незакоммиченных и неотслеживаемых файлов;
#   base              базовый коммит (--base) — предок HEAD и не равен ему;
#   conflict-markers  в отслеживаемых текстовых файлах HEAD нет маркеров конфликта слияния;
#   diff-scope        git diff base..HEAD содержит только файлы задачи (--files / --files-from);
#   patch             git apply --check патча на индексе базового коммита, и патч воспроизводит HEAD;
#   check-bsl-calls   tools/check-bsl-calls.py по HEAD и по базе: новых находок нет;
#   bin-files         в разнице base..HEAD нет добавленных и изменённых Ext/Form.bin (обычные формы) и
#                     Ext/Interface.bin (интерфейсы), кроме перечисленных в --bin-exported: такие файлы не собирают
#                     и не правят вручную, объект создаёт человек в Конфигураторе, в исходники — только выгрузкой;
#   check-1c-standards
#                     tools/check-1c-standards.py --base <база>: в файлах, изменённых в base..HEAD, нет НОВЫХ
#                     блокирующих находок по стандартам разработки и требованиям «1С:Совместимо» (длина строки,
#                     описание экспортных методов, закомментированный код, Перейти, пустое Исключение, Сообщить,
#                     модальные вызовы, Выполнить без безопасного режима, ВЫБРАТЬ *, имена и синонимы объектов,
#                     префикс расширения); находки базы и типового кода не в счёт, предупреждения — в логе шага;
#                     подавление — «// check-1c:ignore <код> — причина» или файл .1c-standards-accepted.txt;
#   load              (только с --load) /LoadConfigFromFiles -listFile <изменённые файлы и XML ближайшего объекта,
#                     без XML владельцев выше по пути — tools/lib/load-list.sh>
#                     с параметрами хранилища (designer-batch.sh --repository) + vrunner infobase update;
#                     платформа 8.3.14 и ниже путь внутри формы в списке не принимает — два запуска: описания
#                     объектов и формы целиком (Forms/<Имя>.xml), затем остальные файлы Ext/;
#                     --load-root добавляет Configuration.xml (первое появление объектов);
#   (только с --full-check) полная проверка всей конфигурации — часы на типовой, для локальной правки не запускается:
#   check-modules     /CheckModules <режимы из RELEASE_GATE_CHECK_MODES>: новых ошибок к базовой линии нет;
#   check-config      /CheckConfig … <те же режимы>: новых замечаний к базовой линии нет;
#   build-cf, sha256  (только с --build-cf или --cf, после помещения в хранилище) .cf базы и его sha256;
#   thick-client:<файл>
#                     тот же необязательный шаг, что в режиме extension: обычные формы бывают в обоих.
#
# Отчёт: out/release-gate.json (машиночитаемый) и out/release-gate.txt; логи шагов — out/release-gate/.
# В отчёте: SHA HEAD, sha256 сборки, по каждому шагу команда, код возврата, хвост лога, итог PASS/FAIL.
# У шага thick-client:* ещё путь и sha256 сценария и отчёта, verdict, код обёртки и причина;
# в корне — thick_client_scenarios. Формат записи шага расширен дополнительными полями: gate_version 3.
# gate_version 4: в режиме extension со сравнением с базой — base_sha, repository, baseline_dir, baseline, baseline_run.
# gate_version 5: в режиме main-config полная проверка типовой (check-modules, check-config, базовая линия) — только
# с --full-check или RELEASE_GATE_FULL_CHECK=1; по умолчанию шагов нет, в отчёте full_check.
# gate_version 6: в корне — timeout_s, timeout_source, bin_exported, bin_exported_sha256; у шага, снятого по пределу, —
# timeout_exceeded_s («превышен предел N с»); у шага load в main-config — platform_version, forms_whole, load_lists;
# у шага bin-files — bin_files. Режим main-config без --files / --files-from не запускается (код 2).
# gate_version 7: результат привязан к каталогу продукта, а не только к голове: в корне — product_dir, product_tree
# (git rev-parse HEAD:<каталог расширения или основной конфигурации>) и reused_from. Если прежний отчёт — PASS с тем же
# product_tree, тяжёлые шаги (загрузка, проверки Конфигуратора, сборка, демо-базы, толстый клиент) не повторяются:
# их записи переносятся из прежнего отчёта с отметкой reused и reused_from_sha, быстрые шаги (git) выполняются
# заново на новой голове. Коммит вне каталога продукта (tasks.md, документация) не стоит повторного прогона.
# --force — выполнить все шаги заново.
# gate_version 8 (#196): промежуточный прогон --quick, сверка отчёта --verify-report и пропуск проверки модулей
# неизменённого расширения. В корне — quick (true у промежуточного отчёта), quick_check_modes, not_run (шаги полного
# гейта, которые промежуточный прогон не выполнял), skip_unchanged_extension, skipped_steps; у шага, пропущенного
# по правилу, — status SKIPPED, skip_ok и skip_reason. Отчёты gate_version 7 остаются годными: формат дополнен полями.
#
# Промежуточный прогон (--quick) — для проверок в ходе работы, до ревью кода. Выполняются быстрые шаги, загрузка
# (с --load) и /CheckModules расширения в сокращённом составе режимов (RELEASE_GATE_QUICK_CHECK_MODES, по умолчанию
# «-ThinClient -Server»). Не выполняются: contains-main, version, check-can-apply, сборка и контрольная сумма, демо-базы,
# толстый клиент; в main-config — полная проверка типовой и сборка .cf. Отчёт пишется отдельно —
# out/release-gate-quick.json и .txt, логи — out/release-gate-quick/ — и отчёт полного гейта не затрагивает.
# Для сдачи в review, слияния и релиза промежуточный отчёт не принимается: --verify-report его отклоняет.
#
# Сверка отчёта (--verify-report [файл] [--head REV]) — единственная проверка «отчёт годится для сдачи»: отчёт
# полного гейта, PASS, а каталог продукта (product_dir) в проверяемой голове — то же дерево, что в отчёте
# (product_tree). Коммиты после гейта, которые каталог продукта не меняли (документация, tasks.md), отчёт
# не обесценивают; изменился хоть один файл каталога — отчёт недействителен. База 1С и .dev.env сверке не нужны.
# Код возврата: 0 — PASS (сверка: отчёт действителен); 1 — FAIL (отчёт недействителен); 2 — ошибка запуска.
#
# gate_version 9 (#198): гейт по изменению (--delta) и строгая сверка для релиза (--verify-report --release).
# В корне — delta: null у обычного прогона; у прогона по изменению — reduced (состав режимов сокращён), full_gate
# (коммит, дерево каталога продукта и время последнего ПОЛНОГО гейта), previous (отчёт, на который прогон опирался),
# changed (изменённые файлы с определённым видом и режимами), check_modes, full_check_modes, reason, table_version.
#
# Гейт по изменению (--delta, режим extension) — повторная проверка после пройденного полного гейта. Вход — отчёт
# out/release-gate.json: полный гейт PASS либо предыдущий прогон по изменению. Скрипт считает изменения каталога
# продукта от коммита последнего ПОЛНОГО гейта до головы (объединение всех правок после него) и по таблице
# tools/lib/gate_delta.py выбирает режимы /CheckModules: изменены только модули, которые в тонком и веб-клиенте
# не компилируются, — режимы -ThinClient и -WebClient не запускаются; изменён модуль с клиентским контекстом или вид
# не подтверждён — все пять режимов, и это обычный полный гейт; изменены метаданные, добавлен или удалён файл —
# отказ «нужен полный гейт» (код 2). Остальные шаги — как в полном гейте, на итоговой голове. Состав режимов вручную
# не задаётся. Для релиза отчёт с сокращённым составом не принимается: --verify-report --release.
#
# Архитектор шаги не перезапускает, а сверяет отчёт (docs/headless-agent.md, «Приёмка по существу»).
set -uo pipefail

GATE_VERSION=9
# Режимы /CheckModules полного гейта расширения. Состав не настраивается.
EXT_FULL_MODES="-ThinClient -WebClient -Server -ExternalConnection -ThickClientManagedApplication"

usage() {
	cat <<'EOF'
Использование: tools/release-gate.sh [параметры]

Общие:
  --mode MODE          extension | main-config; по умолчанию extension при заданном EXTENSION_NAME,
                       main-config при пустом EXTENSION_NAME и заданном REPOSITORY_PATH
  --main-config        то же, что --mode main-config
  --load               сначала загрузить исходники HEAD в тестовую базу из .dev.env
                       (extension: vrunner cfe load + infobase update, а у расширения в хранилище —
                       загрузка по списку изменённых файлов base..HEAD с параметрами хранилища;
                       main-config: загрузка по списку изменённых файлов base..HEAD с параметрами
                       хранилища + infobase update);
                       без него проверяется то, что уже загружено в базу, и отчёт это отмечает
  --timeout SEC        предел каждого запуска Конфигуратора, с. По умолчанию — RELEASE_GATE_TIMEOUT,
                       а без него 5400 (90 минут; /CheckModules расширения большой типовой в пяти
                       режимах клиента идёт дольше получаса); в main-config — 21600: проверка всей
                       типовой. Шаг, снятый по пределу, в отчёте отмечен «превышен предел N с»
  --quick              промежуточный прогон в ходе работы (до ревью кода): быстрые шаги, загрузка
                       (с --load) и /CheckModules расширения в сокращённом составе режимов
                       (RELEASE_GATE_QUICK_CHECK_MODES); check-can-apply, сборка, контрольная сумма,
                       contains-main, version, демо-базы и толстый клиент не выполняются, в main-config —
                       полная проверка типовой и сборка .cf. Отчёт — out/release-gate-quick.json и .txt,
                       помечен как промежуточный; для сдачи в review, слияния и релиза не принимается.
                       Не совмещается с --baseline, --import-baseline, --full-check, --build-cf, --cf,
                       --cfe, --demo-bases, --thick-client-scenarios
  --delta              гейт по изменению (режим extension): повторная проверка после пройденного полного
                       гейта. Нужен out/release-gate.json — полный гейт PASS или предыдущий прогон
                       по изменению. Состав режимов /CheckModules скрипт выбирает сам по изменениям
                       каталога продукта от коммита последнего ПОЛНОГО гейта (tools/lib/gate_delta.py):
                       изменены только серверные модули — без -ThinClient и -WebClient; модуль
                       с клиентским контекстом или неподтверждённый вид — все пять режимов (обычный
                       полный гейт); метаданные, добавленный или удалённый файл — отказ «нужен полный
                       гейт», код 2. Остальные шаги — как в полном гейте. Вручную состав не задаётся.
                       Для релиза такой отчёт не принимается. Не совмещается с --quick, --baseline,
                       --import-baseline
  --verify-report [FILE]
                       ничего не запускать, а сверить готовый отчёт (по умолчанию out/release-gate.json):
                       PASS, каталог продукта в голове — то же дерево, что в отчёте.
                       Коммиты документации после гейта отчёт не обесценивают, правка исходников —
                       обесценивает. Код 0 — отчёт действителен, 1 — нет, 2 — отчёт не прочитать.
                       Отчёт прогона по изменению (--delta) принимается, только если проект объявил,
                       что приёмка задачи — не релиз (RELEASE_GATE_ACCEPTANCE=task); состав режимов
                       при этом пересчитывается по git и сверяется с отчётом
  --release            с --verify-report: строгая сверка для релиза (сборка заказчику, сертификация) —
                       только полный гейт во всех режимах на итоговом дереве; отчёт прогона
                       по изменению и отчёт с пропущенным шагом (расширение не менялось) отклоняются
                       при любой настройке проекта
  --head REV           с --verify-report: сверять с этим коммитом (например с головой PR), а не с HEAD;
                       незакоммиченные правки рабочего каталога тогда не проверяются
  --keep-going         выполнять тяжёлые шаги, даже если упали быстрые
  --force              выполнить все шаги заново. Без него тяжёлые шаги (загрузка, проверки
                       Конфигуратора, сборка, демо-базы, толстый клиент) берутся из прежнего отчёта,
                       если он PASS, а каталог продукта (расширения или основной конфигурации) с того
                       прогона не менялся (product_tree в отчёте): коммит документации или tasks.md
                       не требует повторного прогона. Быстрые шаги выполняются всегда
  --bin-exported FILE  файлы Ext/Form.bin и Ext/Interface.bin, выгруженные из базы: пути от корня
                       репозитория построчно (шаблоны как в --files; пустые строки и «#…»
                       пропускаются). Обычную форму меняет агент навыком form-ordinary или человек
                       в Конфигураторе, интерфейс — только человек.
                       Без него шаг bin-files отклоняет любой добавленный или изменённый такой файл:
                       собранный файл в исходники не идёт, только выгрузка из базы.
                       Form.bin после проверок навыка вносит сам агент, Interface.bin — архитектор
                       или владелец; путь и sha256 списка — в отчёте
  --thick-client-scenarios LIST
                       через запятую: JSON-сценарии шага thick-client:<имя файла>
                       (tools/thick-client-check.sh; каталог отчёта свой на сценарий).
                       Разрешён в режимах extension и main-config. Важнее переменной
                       RELEASE_GATE_THICK_CLIENT_SCENARIOS. Нет файла, файл не читается
                       или два сценария с одним именем файла — код 2.
                       --timeout гейта на обёртку не передаётся
  -h, --help           эта справка

Режим extension:
  --cfe PATH           не собирать .cfe, а взять готовый файл (sha256 считается по нему)
  --demo-bases LIST    через запятую: демо-базы актуальных версий БП для шага demo:<база>;
                       команда шага — RELEASE_GATE_DEMO_CMD (см. ниже)
  Сравнение с базой (включается заданным REPOSITORY_PATH — расширение в своём хранилище —
  или любым из ключей ниже; без него шаги проверяются «с нуля», как раньше):
  --base REV           базовый коммит «было»; по умолчанию merge-base HEAD с основной веткой
  --baseline           снять базовую линию check-modules и check-can-apply: дерево расширения и база
                       в состоянии --base (до первой загрузки правок); отчёт — <каталог>/baseline.txt
  --import-baseline CM CA
                       принять как базовую линию готовые /Out прежних прогонов /CheckModules (CM)
                       и /CheckCanApplyConfigurationExtensions (CA) на состоянии --base
  --baseline-dir DIR   каталог базовой линии (по умолчанию out/release-gate-baseline)
  --accepted FILE      новые замечания, принятые архитектором (см. main-config); без базовой линии —
                       шаг проходит, если все строки /Out есть в файле
  --skip-unchanged-extension
                       не запускать check-modules (и загрузку по списку), когда в <база>..HEAD нет
                       изменений в каталоге расширения — правка только основной конфигурации в проекте
                       с двумя контурами. Шаг в отчёте — «пропущен: расширение не менялось», не PASS.
                       То же — RELEASE_GATE_SKIP_UNCHANGED_EXTENSION=1; с --quick действует всегда.
                       База — --base, иначе общий предок с основной веткой; без базы пропуска нет.
                       Включает проект, у которого расширение не зависит от правок основной конфигурации

Режим main-config:
  --base REV           базовый коммит «было» (стартовая выгрузка версии хранилища); обязателен,
                       кроме --baseline (там по умолчанию HEAD)
  --files LIST         через запятую: файлы задачи; шаблоны в стиле bash, «*» захватывает и «/»
                       (например src/cf/Configuration.xml,src/cf/CommonModules/Модуль/*)
  --files-from FILE    то же построчно (пустые строки и «#…» пропускаются).
                       Перечень обязателен (--files или --files-from), кроме --baseline и
                       --import-baseline: без него гейт не запускается (код 2) — иначе шаг diff-scope
                       падал, а загрузка и остальные тяжёлые шаги молча пропускались
  --load-root          с --load: добавить в список загрузки Configuration.xml из рабочего каталога —
                       первое появление объектов (корень конфигурации захвачен в хранилище
                       нерекурсивно); нужен, когда Configuration.xml не под git и в разницу не попадает
  --patch FILE         сданный патч (по умолчанию гейт пишет out/change.patch = git diff --binary base HEAD -- <src>)
  --baseline           снять базовую линию: дерево и база — в состоянии --base (до правок);
                       check-modules и check-config пишутся в каталог базовой линии, отчёт —
                       <каталог>/baseline.txt; запускается один раз на задачу до первой загрузки правок
  --import-baseline CM CC
                       принять как базовую линию готовые логи /Out прежних прогонов /CheckModules (CM)
                       и /CheckConfig (CC) на состоянии --base; в отчёте отмечается «импортирована»,
                       командные строки тех прогонов гейт не проверяет
  --baseline-dir DIR   каталог базовой линии (по умолчанию out/release-gate-baseline)
  --full-check         включить полную проверку типовой: /CheckModules и /CheckConfig против базовой
                       линии (и --baseline / --import-baseline). По умолчанию выключена: на типовой
                       это часы на каждую локальную правку; включает архитектор для крупных правок
  --build-cf           после помещения в хранилище: /DumpCfg основной конфигурации базы
                       в out/<проект>-<sha>.cf и sha256
  --cf PATH            не собирать .cf, а взять готовый файл (sha256 считается по нему)
  --accepted FILE      новые замечания CheckModules/CheckConfig, которые архитектор принял
                       (в режиме extension — известные замечания /CheckModules по модулям основной
                       конфигурации: шаг проходит, если все строки /Out есть в файле)
                       (строка /Out как в отчёте гейта, без «(стр,кол)»; «#…» — комментарий);
                       файл даёт архитектор в промпте или ответе, путь и sha256 идут в отчёт

Переменные (.dev.env или окружение):
  EXTENSION_NAME, EXTENSIONS_PATH   расширение и каталог исходников (src/cfe по умолчанию)
  REPOSITORY_PATH                   хранилище 1С: при пустом EXTENSION_NAME включает main-config;
                                    в режиме extension — хранилище расширения: включает сравнение
                                    с базой и загрузку по списку с параметрами хранилища
  EXPORT_PATH                       исходники основной конфигурации (src/cf по умолчанию)
  VRUNNER_DBUSER, VRUNNER_DBPWD     учётка загрузки (vrunner); пусто — DESIGNER_IB_USER (при
                                    DESIGNER_IB_USER_SET=1) или IB_USER/IB_PASSWORD, как у designer-batch.sh;
                                    источник — в отчёте (ib_user_source), пароль в отчёт не пишется
  RELEASE_GATE_FULL_CHECK           main-config: 1 — то же, что --full-check
  RELEASE_GATE_CHECK_MODES          main-config с --full-check: режимы /CheckModules и /CheckConfig, например
                                    «-ThickClientOrdinaryApplication -Server -ExternalConnection»
                                    (обычные формы) или «-ThinClient -Server -ExternalConnection»
  RELEASE_GATE_QUICK_CHECK_MODES    extension с --quick: режимы /CheckModules промежуточного прогона — подмножество
                                    пяти режимов полного гейта; по умолчанию «-ThinClient -Server»
  RELEASE_GATE_SKIP_UNCHANGED_EXTENSION
                                    extension: 1 — то же, что --skip-unchanged-extension
  RELEASE_GATE_ACCEPTANCE           что проект считает приёмкой задачи для --verify-report: release (по умолчанию) —
                                    каждая приёмка есть релиз, принимается только полный гейт; task — приёмка
                                    задачи не релиз, принимается и прогон по изменению (--delta), а перед
                                    релизом сверка идёт с ключом --release
  RELEASE_GATE_TIMEOUT              предел запуска Конфигуратора, с, если ключ --timeout не задан
                                    (настройка контура: большая типовая, медленный стенд)
  PLATFORM_PATH, PLATFORM_VERSION   main-config с --load: версия платформы (из пути, затем из
                                    PLATFORM_VERSION, затем VRUNNER_V8VERSION). 8.3.14 и ниже —
                                    форма грузится целиком, файлы Ext/ вторым запуском
  RELEASE_GATE_LOAD_FORMS_WHOLE     1 или 0 — задать этот порядок загрузки явно, поверх версии
  RELEASE_GATE_DEMO_CMD             шаблон команды проверки на демо-базе; подстановки
                                    {base} и {cfe}; задаёт проект, а не агент. Пока в Devbox
                                    нет инструментов обновления демо-баз, шаг выключен.
  RELEASE_GATE_THICK_CLIENT_SCENARIOS
                                    сценарии шага thick-client:<файл> через запятую,
                                    если ключ --thick-client-scenarios не задан

Шаги и их командные строки фиксированы; другой набор проверок — правка этого скрипта PR'ом.
EOF
}

MODE=""
LOAD=0
CFE_GIVEN=""
DEMO_BASES=""
TIMEOUT=""
KEEP_GOING=0
BASE_REV=""
FILES_ARG=""
FILES_FROM=""
PATCH_GIVEN=""
BASELINE_RUN=0
IMPORT_CM=""
IMPORT_CC=""
BASELINE_DIR_ARG=""
BUILD_CF=0
FULL_CHECK=0
CF_GIVEN=""
ACCEPTED=""
LOAD_ROOT=0
BIN_EXPORTED=""
FORCE=0
QUICK=0
VERIFY=0
VERIFY_FILE=""
VERIFY_HEAD=""
SKIP_UNCHANGED=0
DELTA=0
VERIFY_RELEASE=0
THICK_FLAG_SET=0
THICK_SCENARIOS=()
need() { [[ $# -ge 2 && -n "$2" ]] || { echo "$1: нужно значение" >&2; exit 2; }; }
# Путь сценария — realpath -m (как у остальных файловых ключей). Нет файла, не читается
# или совпало имя файла — код 2 до любых шагов: иначе у шагов совпадут имена и каталоги.
append_thick_scenario() {
	local p="$1" base seen
	p="$(realpath -m "$p")"
	if [[ ! -f "$p" || ! -r "$p" ]]; then
		echo "Сценарий толстого клиента: нет файла или он не читается: $p" >&2
		exit 2
	fi
	base="$(basename "$p")"
	for seen in "${THICK_SCENARIOS[@]+"${THICK_SCENARIOS[@]}"}"; do
		if [[ "$(basename "$seen")" == "$base" ]]; then
			echo "Два сценария с одинаковым именем файла «$base»: шаги и каталоги отчётов совпадут" >&2
			exit 2
		fi
	done
	THICK_SCENARIOS+=("$p")
}
thick_scenarios_from_list() {
	local raw="$1" p
	local -a parts=()
	IFS=',' read -r -a parts <<<"$raw"
	for p in "${parts[@]}"; do
		p="${p#"${p%%[![:space:]]*}"}"
		p="${p%"${p##*[![:space:]]}"}"
		[[ -n "$p" ]] && append_thick_scenario "$p"
	done
}
while [[ $# -gt 0 ]]; do
	case "$1" in
		--mode) need "$@"; MODE="$2"; shift 2 ;;
		--main-config) MODE=main-config; shift ;;
		--load) LOAD=1; shift ;;
		--cfe) need "$@"; CFE_GIVEN="$(realpath -m "$2")"; shift 2 ;;
		--demo-bases) need "$@"; DEMO_BASES="$2"; shift 2 ;;
		--timeout) need "$@"; TIMEOUT="$2"; shift 2 ;;
		--keep-going) KEEP_GOING=1; shift ;;
		--force) FORCE=1; shift ;;
		--quick) QUICK=1; shift ;;
		--delta) DELTA=1; shift ;;
		--release) VERIFY_RELEASE=1; shift ;;
		--verify-report)
			VERIFY=1; shift
			if [[ $# -gt 0 && "$1" != -* ]]; then VERIFY_FILE="$(realpath -m "$1")"; shift; fi ;;
		--head) need "$@"; VERIFY_HEAD="$2"; shift 2 ;;
		--skip-unchanged-extension) SKIP_UNCHANGED=1; shift ;;
		--thick-client-scenarios) need "$@"; THICK_FLAG_SET=1; thick_scenarios_from_list "$2"; shift 2 ;;
		--base) need "$@"; BASE_REV="$2"; shift 2 ;;
		--files) need "$@"; FILES_ARG="$2"; shift 2 ;;
		--files-from) need "$@"; FILES_FROM="$(realpath -m "$2")"; shift 2 ;;
		--patch) need "$@"; PATCH_GIVEN="$(realpath -m "$2")"; shift 2 ;;
		--baseline) BASELINE_RUN=1; shift ;;
		--import-baseline)
			[[ $# -ge 3 && -n "$2" && -n "$3" ]] || { echo "--import-baseline: нужны два файла (CheckModules, CheckConfig)" >&2; exit 2; }
			IMPORT_CM="$(realpath -m "$2")"; IMPORT_CC="$(realpath -m "$3")"; shift 3 ;;
		--baseline-dir) need "$@"; BASELINE_DIR_ARG="$(realpath -m "$2")"; shift 2 ;;
		--build-cf) BUILD_CF=1; shift ;;
		--full-check) FULL_CHECK=1; shift ;;
		--cf) need "$@"; CF_GIVEN="$(realpath -m "$2")"; BUILD_CF=1; shift 2 ;;
		--accepted) need "$@"; ACCEPTED="$(realpath -m "$2")"; shift 2 ;;
		--load-root) LOAD_ROOT=1; shift ;;
		--bin-exported) need "$@"; BIN_EXPORTED="$(realpath -m "$2")"; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Неизвестный аргумент: $1" >&2; usage >&2; exit 2 ;;
	esac
done
command -v python3 >/dev/null 2>&1 || { echo "Нужен python3 (отчёт и check-bsl-calls)" >&2; exit 2; }

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "Не git-репозиторий" >&2; exit 2; }
cd "$ROOT" || exit 2
TOOLS="$ROOT/tools"
GIT=(git -c core.quotePath=false)

dev_env_value() {
	[[ -f .dev.env ]] || return 0
	sed -n "s/^$1=//p" .dev.env | tail -n1 | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

# ---------------------------------------------------------------------------
# --verify-report: сверка готового отчёта с головой (#196). Ничего не запускает и не пишет; база 1С, .dev.env
# и блокировка гейта не нужны — архитектор сверяет отчёт агента в своём клоне (--head <голова PR>).
# Критерий тот же, что у переноса тяжёлых шагов (gate_reuse_init): дерево каталога продукта.
# ---------------------------------------------------------------------------
if ((VERIFY)); then
	if [[ -z "$VERIFY_FILE" ]]; then
		VERIFY_FILE="$ROOT/out/release-gate.json"
		if [[ ! -f "$VERIFY_FILE" && -f "$ROOT/out/release-gate-quick.json" ]]; then
			echo "Отчёта полного гейта нет ($VERIFY_FILE). Есть только промежуточный out/release-gate-quick.json (--quick):" \
				"для сдачи в review, слияния и релиза он не принимается — запустите полный гейт без --quick." >&2
			exit 2
		fi
	fi
	[[ -f "$VERIFY_FILE" ]] || { echo "Нет отчёта гейта: $VERIFY_FILE" >&2; exit 2; }
	VERIFY_SHA="$(git rev-parse -q --verify "${VERIFY_HEAD:-HEAD}^{commit}")" || { echo "--head ${VERIFY_HEAD:-HEAD}: нет такого коммита" >&2; exit 2; }
	# Уровень сверки (#198): release — только полный гейт; task — принимается и прогон по изменению. Строгий — по умолчанию
	# и всегда с ключом --release; мягкий включает только проект настройкой RELEASE_GATE_ACCEPTANCE=task.
	VERIFY_ACCEPTANCE="${RELEASE_GATE_ACCEPTANCE:-$(dev_env_value RELEASE_GATE_ACCEPTANCE)}"
	case "$VERIFY_ACCEPTANCE" in
		""|release) VERIFY_LEVEL=release; VERIFY_LEVEL_SOURCE="RELEASE_GATE_ACCEPTANCE=release (по умолчанию)" ;;
		task) VERIFY_LEVEL=task; VERIFY_LEVEL_SOURCE="RELEASE_GATE_ACCEPTANCE=task" ;;
		*) echo "RELEASE_GATE_ACCEPTANCE: release или task, а не «$VERIFY_ACCEPTANCE»" >&2; exit 2 ;;
	esac
	if ((VERIFY_RELEASE)); then VERIFY_LEVEL=release; VERIFY_LEVEL_SOURCE="--release"; fi
	python3 -I - "$VERIFY_FILE" "$VERIFY_SHA" "$( [[ -n "$VERIFY_HEAD" ]] && echo 0 || echo 1)" \
		"$VERIFY_LEVEL" "$VERIFY_LEVEL_SOURCE" "$TOOLS/lib/gate_delta.py" "$EXT_FULL_MODES" <<'PY'
import json, os, subprocess, sys
path, head, check_worktree = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
level, level_source, helper, ext_full_modes = sys.argv[4], sys.argv[5], sys.argv[6], sys.argv[7].split()

def git(*args):
    res = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, text=True, encoding="utf-8")
    return res.returncode, res.stdout.strip()

try:
    r = json.load(open(path, encoding="utf-8"))
    if not isinstance(r, dict):
        raise ValueError("не объект JSON")
except (OSError, ValueError) as err:
    print(f"Отчёт гейта не прочитать: {path}: {err}", file=sys.stderr)
    sys.exit(2)

bad = []
if r.get("quick"):
    bad.append("отчёт промежуточный (--quick): для сдачи в review, слияния и релиза не принимается — "
               "нужен полный гейт без --quick на итоговой голове")
if r.get("baseline_run"):
    bad.append("это отчёт снятия базовой линии (--baseline), а не гейта")
if r.get("result") != "PASS":
    bad.append(f"итог гейта — {r.get('result') or 'нет'}, а не PASS")
steps = r.get("steps") or []
wrong = [s.get("name", "?") for s in steps if s.get("status") != "PASS" and not s.get("skip_ok")]
if wrong:
    bad.append("шаги без PASS: " + ", ".join(wrong))
pdir, tree, sha = r.get("product_dir") or "", r.get("product_tree") or "", r.get("sha_head") or ""
delta = r.get("delta") if isinstance(r.get("delta"), dict) else None
reduced = bool(delta and delta.get("reduced"))
tree_ok = False
if not pdir or not tree:
    bad.append("в отчёте нет отпечатка исходников (product_dir и product_tree, gate_version 7 и выше): перезапустите гейт")
else:
    rc, now = git("rev-parse", "-q", "--verify", f"{head}:{pdir}")
    if rc != 0 or now != tree:
        bad.append(f"каталог {pdir} менялся после гейта: в отчёте дерево {tree} (гейт шёл на {sha or '—'}), "
                   f"у {head} — {now or 'каталога нет'}. Отчёт недействителен: нужен полный гейт на этой голове")
        if sha and git("cat-file", "-e", sha + "^{commit}")[0] == 0:
            changed = git("diff", "--name-only", "--no-renames", sha, head, "--", pdir)[1].splitlines()
            bad.extend("  изменён: " + f for f in changed[:20])
            if len(changed) > 20:
                bad.append(f"  … и ещё {len(changed) - 20}")
    else:
        tree_ok = True
        if check_worktree:
            dirty = git("status", "--porcelain", "--untracked-files=all", "--", pdir)[1]
            if dirty:
                bad.append(f"в каталоге {pdir} есть незакоммиченные правки — отчёт им не соответствует:")
                bad.extend("  " + l for l in dirty.splitlines()[:20])

check_modules = next((s for s in steps if s.get("name") == "check-modules"), None)

def modes_in_command(step):
    return (step or {}).get("command", "").split()

# Гейт по изменению (#198). Строгая сверка его не принимает; мягкая пересчитывает состав режимов по git и сверяет.
if reduced and level == "release":
    bad.append("отчёт прогона по изменению (--delta): состав режимов /CheckModules сокращён до "
               f"«{delta.get('check_modes') or '—'}». Сверка строгая ({level_source}): нужен полный гейт во всех режимах "
               "на итоговой голове — tools/release-gate.sh без --delta")
    if level_source.startswith("RELEASE_GATE_ACCEPTANCE"):
        bad.append("  проект, где приёмка задачи — не релиз, объявляет это настройкой RELEASE_GATE_ACCEPTANCE=task; "
                   "перед релизом сверка всё равно идёт с ключом --release")
elif reduced and tree_ok:
    fg = delta.get("full_gate") or {}
    a_sha, a_tree = fg.get("sha_head") or "", fg.get("product_tree") or ""
    if not a_sha or not a_tree:
        bad.append("в отчёте прогона по изменению нет коммита и дерева полного гейта (delta.full_gate)")
    elif git("cat-file", "-e", a_sha + "^{commit}")[0] != 0:
        bad.append(f"коммита полного гейта {a_sha} в этом клоне нет: состав режимов не пересчитать")
    elif git("rev-parse", "-q", "--verify", f"{a_sha}:{pdir}")[1] != a_tree:
        bad.append(f"дерево каталога {pdir} в коммите полного гейта {a_sha} не совпадает с записанным в отчёте ({a_tree})")
    elif git("merge-base", "--is-ancestor", a_sha, head)[0] != 0:
        bad.append(f"коммит полного гейта {a_sha} — не предок {head}: история переписана, нужен полный гейт")
    elif not os.path.isfile(helper):
        bad.append(f"нет {helper}: состав режимов не пересчитать (обновите инструменты из шаблона)")
    else:
        res = subprocess.run([sys.executable, "-I", helper, "--dir", pdir, "--from", a_sha, "--to", head,
                              "--modes", " ".join(ext_full_modes)], capture_output=True, text=True, encoding="utf-8")
        try:
            want = json.loads(res.stdout) if res.returncode == 0 else None
        except ValueError:
            want = None
        if not want:
            bad.append("состав режимов не пересчитать: " + (res.stderr.strip() or "tools/lib/gate_delta.py не ответил"))
        elif want["decision"] != "reduced":
            bad.append(f"по изменениям {a_sha[:12]}..{head[:12]} сокращённый состав режимов недопустим: {want['reason']}")
            bad.extend(f"  {x['path']}" for x in (want["refusals"] or want["changed"])[:20])
        else:
            have = modes_in_command(check_modules)
            missing = [m for m in want["modes"] if m not in have or m not in (delta.get("check_modes") or "").split()]
            if not check_modules or check_modules.get("status") != "PASS":
                bad.append("шаг check-modules в отчёте прогона по изменению не выполнен")
            elif missing:
                bad.append("по изменениям после полного гейта нужны режимы " + " ".join(want["modes"])
                           + ", а в отчёте нет: " + " ".join(missing))
# Ключ --release строже настройки проекта: гейт, в котором выполнены все шаги и все режимы. Без ключа отчёт полного
# гейта сверяется как раньше (пропущенный по правилу шаг — «не выполнялся», а не отказ).
if level_source == "--release":
    skipped = [s.get("name", "?") for s in steps if s.get("skip_ok")]
    if skipped:
        bad.append(f"строгая сверка ({level_source}): шаги не выполнялись — " + ", ".join(skipped)
                   + "; для релиза нужен гейт, в котором выполнены все шаги")
    if r.get("mode") == "extension" and check_modules and check_modules.get("status") == "PASS" and not reduced:
        lost = [m for m in ext_full_modes if m not in modes_in_command(check_modules)]
        if lost:
            bad.append("шаг check-modules шёл не во всех режимах полного гейта: нет " + " ".join(lost))

print(f"release-gate --verify-report: {path}")
if bad:
    print("Отчёт гейта НЕДЕЙСТВИТЕЛЕН для " + head + ":")
    print("\n".join("- " + b if not b.startswith("  ") else b for b in bad))
    sys.exit(1)
if reduced:
    fg = delta.get("full_gate") or {}
    print(f"Отчёт гейта действителен для {head}: прогон по изменению (--delta), PASS, каталог {pdir} (дерево {tree}) "
          "с прогона не менялся")
    print(f"Полный гейт шёл на {fg.get('sha_head')}; после него изменены только модули, которые в остальных режимах "
          f"не компилируются; /CheckModules повторён в режимах {delta.get('check_modes')} — состав пересчитан по git и совпал")
    print(f"Принят для приёмки задачи ({level_source}). Для релиза НЕ годится: перед релизом — полный гейт "
          "на итоговой голове и tools/release-gate.sh --verify-report --release")
else:
    print(f"Отчёт гейта действителен для {head}: полный гейт, PASS, каталог {pdir} (дерево {tree}) с прогона не менялся")
    if level_source == "--release":
        print("Сверка строгая (--release): отчёт годится для релиза — все шаги выполнены, /CheckModules во всех режимах")
if sha and sha != head:
    rc, count = git("rev-list", "--count", f"{sha}..{head}")
    after = f"после него коммитов: {count}" if rc == 0 else "его коммита в этом клоне нет"
    print(f"Гейт шёл на {sha}; {after} — каталог продукта они не меняли (документация, tasks.md и подобное)")
for s in steps:
    if s.get("skip_ok"):
        print(f"Шаг {s.get('name')} не выполнялся: {s.get('skip_reason')}")
PY
	exit $?
fi
[[ -z "$VERIFY_HEAD" ]] || { echo "--head действует только с --verify-report" >&2; exit 2; }
((VERIFY_RELEASE == 0)) || { echo "--release действует только с --verify-report" >&2; exit 2; }
if ((DELTA)); then
	for pair in "--quick:$QUICK" "--baseline:$BASELINE_RUN" "--import-baseline:${IMPORT_CM:+1}"; do
		[[ "${pair##*:}" == 1 ]] || continue
		echo "--delta не совмещается с ${pair%:*}: гейт по изменению — повторная проверка после полного гейта" >&2
		exit 2
	done
fi
if ((QUICK)); then
	for pair in "--baseline:$BASELINE_RUN" "--import-baseline:${IMPORT_CM:+1}" "--full-check:$FULL_CHECK" "--build-cf (--cf):$BUILD_CF" \
		"--cfe:${CFE_GIVEN:+1}" "--demo-bases:${DEMO_BASES:+1}" "--thick-client-scenarios:$THICK_FLAG_SET"; do
		[[ "${pair##*:}" == 1 ]] || continue
		echo "--quick не совмещается с ${pair%:*}: промежуточный прогон этих шагов не выполняет — уберите --quick (полный гейт) или этот ключ" >&2
		exit 2
	done
fi

EXT="${EXTENSION_NAME:-$(dev_env_value EXTENSION_NAME)}"
REPO="${REPOSITORY_PATH:-$(dev_env_value REPOSITORY_PATH)}"
# Ключ уже разобран выше (пути от cwd запуска). Переменная — только если ключа не было.
if ((THICK_FLAG_SET == 0)); then
	thick_raw="${RELEASE_GATE_THICK_CLIENT_SCENARIOS:-$(dev_env_value RELEASE_GATE_THICK_CLIENT_SCENARIOS)}"
	[[ -z "$thick_raw" ]] || thick_scenarios_from_list "$thick_raw"
fi
if [[ -z "$MODE" ]]; then
	if [[ -n "${EXT// /}" ]]; then MODE=extension
	elif [[ -n "${REPO// /}" ]]; then MODE=main-config
	else echo "EXTENSION_NAME не задан, REPOSITORY_PATH тоже (окружение или .dev.env): режим гейта не определить, укажите --mode" >&2; exit 2
	fi
fi
case "$MODE" in
	extension|main-config) ;;
	*) echo "--mode: extension или main-config, а не «$MODE»" >&2; exit 2 ;;
esac
if ((DELTA)) && [[ "$MODE" != extension ]]; then
	# В main-config /CheckModules идёт только с --full-check, в режимах проекта и вместе с /CheckConfig против базовой
	# линии, снятой той же командой: сокращать там нечего, а без --full-check проверки модулей нет вовсе.
	echo "--delta — ключ режима extension. В режиме main-config правило не действует: проверка модулей типовой" \
		"включается только --full-check и идёт в режимах RELEASE_GATE_CHECK_MODES — запускайте гейт как обычно" >&2
	exit 2
fi
if [[ "$MODE" == extension ]]; then
	for opt in "$FILES_ARG" "$FILES_FROM" "$PATCH_GIVEN" "$CF_GIVEN"; do
		[[ -z "$opt" ]] || { echo "--files/--files-from/--patch/--cf — ключи режима main-config" >&2; exit 2; }
	done
	((LOAD_ROOT == 0)) || { echo "--load-root — ключ режима main-config" >&2; exit 2; }
	((BUILD_CF == 0)) || { echo "--build-cf — ключ режима main-config" >&2; exit 2; }
	[[ "$BASELINE_RUN" == 0 || ( -z "$CFE_GIVEN" && -z "$DEMO_BASES" ) ]] || { echo "--baseline не совмещается с --cfe и --demo-bases" >&2; exit 2; }
else
	[[ -z "$CFE_GIVEN" && -z "$DEMO_BASES" ]] || { echo "--cfe и --demo-bases — ключи режима extension" >&2; exit 2; }
fi
[[ "$BASELINE_RUN" == 0 || -z "$IMPORT_CM" ]] || { echo "--baseline и --import-baseline не совмещаются" >&2; exit 2; }
[[ "$BASELINE_RUN" == 0 || "$LOAD" == 0 ]] || { echo "--baseline без --load: базу приводят к версии хранилища «было» обновлением из хранилища, гейт её не загружает" >&2; exit 2; }
((LOAD_ROOT == 0 || LOAD)) || { echo "--load-root действует только с --load" >&2; exit 2; }
[[ -z "$BIN_EXPORTED" || -s "$BIN_EXPORTED" ]] || { echo "--bin-exported: нет файла или он пуст: $BIN_EXPORTED" >&2; exit 2; }
# Предел запуска Конфигуратора: ключ, затем настройка контура, затем значение по умолчанию. 30 минут расширению
# большой типовой мало: /CheckModules в пяти режимах клиента шёл 37 минут и снимался без результата (#157).
TIMEOUT_SOURCE="--timeout"
if [[ -z "$TIMEOUT" ]]; then
	TIMEOUT="${RELEASE_GATE_TIMEOUT:-$(dev_env_value RELEASE_GATE_TIMEOUT)}"; TIMEOUT_SOURCE="RELEASE_GATE_TIMEOUT"
fi
if [[ -z "$TIMEOUT" ]]; then
	[[ "$MODE" == extension ]] && TIMEOUT=5400 || TIMEOUT=21600
	TIMEOUT_SOURCE="по умолчанию"
fi
[[ "$TIMEOUT" =~ ^[1-9][0-9]*$ ]] || { echo "Предел запуска ($TIMEOUT_SOURCE): нужно положительное число секунд, а не «$TIMEOUT»" >&2; exit 2; }

# ---------------------------------------------------------------------------
# Целевая база: одна на все шаги. Загрузка (vrunner) читает VRUNNER_IBCONNECTION, проверки
# (designer-batch.sh) — INFOBASE_PATH из .dev.env или DESIGNER_INFOBASE_PATH. Если они разошлись,
# гейт загрузил бы одну базу, а проверил другую; вне agent-run VRUNNER_IBCONNECTION бывает
# пустым или унаследованным. Поэтому гейт сам выводит строку vrunner из того же источника,
# что и designer-batch.sh, и отказывает, если цель — запрещённая база (стенд заказчика, prod).
# ---------------------------------------------------------------------------
gate_norm_target() {
	# сервер:порт/база | сервер:порт\база | /Sсервер:порт\база | /S"…" | /Fпуть → сравнимая форма
	local t="$1"
	t="${t//\"/}"
	case "$t" in /S*|/s*) t="${t:2}" ;; /F*|/f*) t="file:${t:2}" ;; esac
	t="${t//\\//}"
	printf '%s' "${t,,}"
}
if [[ -n "${DESIGNER_INFOBASE_PATH:-}" ]]; then
	GATE_IB_PATH="$DESIGNER_INFOBASE_PATH"; GATE_IB_KIND="${DESIGNER_INFOBASE_KIND:-server}"
else
	GATE_IB_PATH="$(dev_env_value INFOBASE_PATH)"; GATE_IB_KIND="$(dev_env_value INFOBASE_KIND)"
fi
GATE_CONN=""
if [[ -n "$GATE_IB_PATH" ]]; then
	case "$GATE_IB_PATH" in
		/F*|/S*) GATE_CONN="$GATE_IB_PATH" ;;
		*) if [[ "${GATE_IB_KIND:-file}" == server ]]; then GATE_CONN="/S${GATE_IB_PATH/\//\\}"; else GATE_CONN="/F$GATE_IB_PATH"; fi ;;
	esac
elif [[ -n "${VRUNNER_IBCONNECTION:-}" ]]; then
	GATE_CONN="$VRUNNER_IBCONNECTION"
fi
[[ -n "$GATE_CONN" ]] || { echo "Не задана база гейта: INFOBASE_PATH в .dev.env (или DESIGNER_INFOBASE_PATH)" >&2; exit 2; }
GATE_TARGET="$(gate_norm_target "$GATE_CONN")"
if [[ -n "${VRUNNER_IBCONNECTION:-}" && "$(gate_norm_target "$VRUNNER_IBCONNECTION")" != "$GATE_TARGET" ]]; then
	echo "release-gate: VRUNNER_IBCONNECTION=$VRUNNER_IBCONNECTION расходится с базой проверок ($GATE_CONN) — загрузка пойдёт в базу проверок" >&2
fi
export VRUNNER_IBCONNECTION="$GATE_CONN"
# Учётка загрузки (vrunner): agent-run выставляет VRUNNER_DBUSER сам; вне agent-run (архитектор, координатор)
# она пуста, и шаг load падает «Пользователь ИБ не идентифицирован». Тогда пользователь берётся в том же порядке,
# что в designer-batch.sh: DESIGNER_IB_USER при DESIGNER_IB_USER_SET=1, IB_USER из .dev.env, IB_USER из окружения.
# Пустой пароль допустим; пользователь не найден — переменные vrunner не трогаем (база без пользователей).
gate_ib_value() {
	# Тот же разбор .dev.env, что в designer-batch.sh: ключ файла важнее переменной окружения. В подоболочке —
	# остальные ключи .dev.env в окружение гейта не попадают.
	(
		# shellcheck source=dev-standalone/_DevEnv.sh
		source "$TOOLS/dev-standalone/_DevEnv.sh"
		[[ ! -f .dev.env ]] || dev_env_parse .dev.env
		printf '%s' "${!1:-}"
	)
}
GATE_DBUSER_SOURCE="не задан"
if [[ -n "${VRUNNER_DBUSER:-}" ]]; then
	GATE_DBUSER_SOURCE="VRUNNER_DBUSER"
else
	if [[ "${DESIGNER_IB_USER_SET:-}" == 1 ]]; then
		gate_dbuser="${DESIGNER_IB_USER:-}"; gate_dbpwd="${DESIGNER_IB_PASSWORD:-}"; gate_dbsource="DESIGNER_IB_USER"
	else
		gate_dbuser="$(gate_ib_value IB_USER)"; gate_dbpwd="$(gate_ib_value IB_PASSWORD)"; gate_dbsource="IB_USER"
		gate_dbpwd="${gate_dbpwd:-${VRUNNER_DBPWD:-}}"
	fi
	if [[ -n "$gate_dbuser" ]]; then
		export VRUNNER_DBUSER="$gate_dbuser" VRUNNER_DBPWD="$gate_dbpwd"
		GATE_DBUSER_SOURCE="$gate_dbsource"
	fi
fi
export GATE_DBUSER_SOURCE
gate_forbidden="${GATE_FORBIDDEN_TARGETS:-},$(dev_env_value GATE_FORBIDDEN_TARGETS)"
IFS=',' read -r -a gate_forbidden_list <<<"$gate_forbidden"
for f in "${gate_forbidden_list[@]}"; do
	f="${f#"${f%%[![:space:]]*}"}"; f="${f%"${f##*[![:space:]]}"}"
	[[ -n "$f" ]] || continue
	if [[ "$(gate_norm_target "$f")" == "$GATE_TARGET" ]]; then
		echo "Отказ: база гейта $GATE_CONN в GATE_FORBIDDEN_TARGETS (стенд/prod). Гейт идёт только во временной копии." >&2
		exit 2
	fi
done
# Защита окружения (docs/dev-env-guard.md): роль базы обязательна, адрес data-MCP не смотрит в рабочую
# базу; с --load — prod не пишется (как и раньше, при любой базе гейта). Хранилище http(s) — предупреждение.
# shellcheck source=lib/dev-env-guard.sh
source "$TOOLS/lib/dev-env-guard.sh"
GUARD_ARGS=(--env-file "$ROOT/.dev.env")
((LOAD == 0)) || GUARD_ARGS+=(--write)
[[ -z "${REPO// /}" ]] || GUARD_ARGS+=(--repository)
dev_env_guard "${GUARD_ARGS[@]}" || exit 2
# Два гейта на одну базу (повторный запуск поверх незавершённого) дают ложный FAIL: занятый
# Конфигуратор, загрузка поверх проверки. Блокировка по базе, а не по рабочему дереву.
if command -v flock >/dev/null 2>&1; then
	GATE_LOCK="${TMPDIR:-/tmp}/release-gate-$(printf '%s' "$GATE_TARGET" | tr -c 'A-Za-z0-9._-' '_').lock"
	exec 9>"$GATE_LOCK"
	if ! flock -n 9; then
		echo "Гейт на базу $GATE_CONN уже идёт (блокировка $GATE_LOCK). Дождитесь его или остановите; второй запуск не начинаю." >&2
		exit 2
	fi
fi

OUT="$ROOT/out"
# Промежуточный прогон пишет свои отчёт и логи: отчёт и логи полного гейта он не трогает.
GATE_NAME="release-gate"; ((QUICK)) && GATE_NAME="release-gate-quick"
LOGS="$OUT/$GATE_NAME"
LOGS_REL="out/$GATE_NAME"
mkdir -p "$LOGS" || exit 2
STARTED="$(date -Is)"
HEAD_SHA="$(git rev-parse HEAD)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
xml_version() { { grep -m1 -o '<Version>[^<]*' || true; } | sed 's/<Version>//'; }
q() { printf '%q ' "$@"; }
FAILED_FAST=0

# Отчёт пишется в REPORT_JSON / REPORT_TXT (в режиме --baseline — в каталог базовой линии).
REPORT_JSON="$OUT/$GATE_NAME.json"
REPORT_TXT="$OUT/$GATE_NAME.txt"
STEPS="$LOGS/steps.jsonl"

# run_step <имя> <тяжёлый 0|1> <команда для отчёта> -- <команда> [аргументы…]
# Команда шага может записать $LOGS/<имя, где : / \ и пробел заменены на _>.extra.json —
# объект с дополнительными полями. run_step вливает их в запись steps.jsonl.
# Общие поля (name, command, rc, status, log, duration_s, tail) не перезаписываются.
# Шаг без такого файла остаётся в прежнем формате.
# Маркеры конфликта слияния во всём репозитории (HEAD, только текстовые отслеживаемые файлы).
# Ловит недоразрешённый merge origin/main: BSL, XML метаданных, openspec, коллекции API-проверок.
step_conflict_markers() {
	local hits
	hits="$(git grep -I -n -E '^(<{7}|>{7})( |$)|^={7}$' HEAD -- . 2>/dev/null || true)"
	if [[ -n "$hits" ]]; then
		echo "Маркеры конфликта слияния в HEAD:"
		printf '%s\n' "$hits" | head -n 50
		return 1
	fi
	echo "Маркеров конфликта нет"
}

# Привязка результата к каталогу продукта (#158). gate_reuse_init <каталог продукта> вызывается до очистки логов:
# считает product_tree и решает, можно ли брать тяжёлые шаги из прежнего отчёта (REUSE=1). Условия: нет --force,
# прежний отчёт той же версии и режима — PASS, загружался так же (--load), product_tree, база сравнения и файл
# --accepted совпадают, в каталоге продукта нет незакоммиченных правок. Сборка переносится, только если файл на месте и его sha256 прежний.
PRODUCT_DIR=""
PRODUCT_TREE=""
DELTA_REDUCED=0   # 1 — гейт по изменению с сокращённым составом режимов (#198)
DELTA_JSON=""
REUSE=0
REUSE_BUILD=0
PRIOR_REPORT=""
gate_reuse_init() {
	PRODUCT_DIR="$1"
	PRODUCT_TREE="$(git rev-parse -q --verify "HEAD:$PRODUCT_DIR" 2>/dev/null || true)"
	REUSE=0; REUSE_BUILD=0
	PRIOR_REPORT="$LOGS/prior-report.json"
	rm -f "$PRIOR_REPORT"
	((FORCE == 0)) && [[ -n "$PRODUCT_TREE" && -f "$REPORT_JSON" ]] || return 0
	[[ -z "$(git status --porcelain --untracked-files=all -- "$PRODUCT_DIR")" ]] || return 0
	cp "$REPORT_JSON" "$PRIOR_REPORT" || return 0
	case "$(GATE_VERSION="$GATE_VERSION" MODE="$MODE" LOAD="$LOAD" PRODUCT_TREE="$PRODUCT_TREE" BASE_SHA="${BASE_SHA:-}" QUICK="$QUICK" \
		DELTA_REDUCED="$DELTA_REDUCED" ACCEPTED_SHA="$( [[ -n "$ACCEPTED" ]] && sha256sum "$ACCEPTED" | cut -d' ' -f1)" python3 -I - "$PRIOR_REPORT" <<'PY'
import hashlib, json, os, sys
e = os.environ
try:
    r = json.load(open(sys.argv[1], encoding="utf-8"))
except (OSError, ValueError):
    sys.exit(0)
if not isinstance(r, dict) or r.get("baseline_run"):
    sys.exit(0)
if (r.get("result"), r.get("mode"), r.get("product_tree"), r.get("loaded_by_gate")) != (
        "PASS", e["MODE"], e["PRODUCT_TREE"], e["LOAD"] == "1"):
    sys.exit(0)
# gate_version 8 и 9 только дополнили формат полями: отчёты версий 7 и 8 остаются источником переноса.
if r.get("gate_version") not in (7, 8, int(e["GATE_VERSION"])):
    sys.exit(0)
# Отчёт прогона по изменению (сокращённый состав режимов) — источник только для такого же прогона.
if bool((r.get("delta") or {}).get("reduced")) != (e["DELTA_REDUCED"] == "1"):
    sys.exit(0)
# Промежуточный отчёт — источник только для промежуточного прогона, полный — только для полного.
if bool(r.get("quick")) != (e["QUICK"] == "1"):
    sys.exit(0)
# Сравнение с базой и принятые замечания входят в вердикт проверок: другая база или другой файл — прогон заново.
if (r.get("base_sha") or "") != e["BASE_SHA"] or (r.get("accepted_findings_sha256") or "") != e["ACCEPTED_SHA"]:
    sys.exit(0)
build = "no"
path, want = (r.get("cfe_path") or r.get("cf_path") or ""), (r.get("cfe_sha256") or r.get("cf_sha256") or "")
if path and want and os.path.isfile(path):
    if hashlib.sha256(open(path, "rb").read()).hexdigest() == want:
        build = "yes"
print("reuse build=" + build)
PY
	)" in
		"reuse build=yes") REUSE=1; REUSE_BUILD=1 ;;
		"reuse build=no") REUSE=1 ;;
	esac
	if ((REUSE)); then
		echo "Каталог продукта $PRODUCT_DIR не менялся с прежнего прогона (дерево $PRODUCT_TREE): тяжёлые шаги берутся из прежнего отчёта; --force — выполнить заново"
	fi
}

run_step() {
	local name="$1" heavy="$2" shown="$3"; shift 4
	local safe="${name//[:\/ ]/_}"
	local log="$LOGS/${safe}.log" extra="$LOGS/${safe}.extra.json" rc status t0 t1
	# Тяжёлый шаг с той же командой, прошедший в прежнем прогоне на том же каталоге продукта, не повторяется.
	# Первый тяжёлый шаг, которого в прежнем отчёте нет (другая команда, новый сценарий), выполняется, и перенос
	# для следующих шагов выключается: они могли зависеть от него (загрузка → проверки). Контрольная сумма сборки
	# считается всегда.
	if ((heavy && REUSE)) && ! ((FAILED_FAST && !KEEP_GOING)) && [[ "$name" != sha256 ]]; then
		if [[ "$name" == build-* ]] && ((!REUSE_BUILD)); then
			REUSE=0   # сборки прежнего прогона нет или она другая: собираем заново, дальше — без переноса
		elif python3 -I - "$PRIOR_REPORT" "$name" "$shown" >>"$STEPS" <<'PY'
import json, sys
report, name, cmd = sys.argv[1:4]
r = json.load(open(report, encoding="utf-8"))
for s in r.get("steps", []):
    if s.get("name") == name and s.get("command") == cmd and s.get("status") == "PASS":
        s.setdefault("reused_from_sha", r.get("sha_head"))
        s.setdefault("reused_from_finished_at", r.get("finished_at"))
        s["reused"] = True
        print(json.dumps(s, ensure_ascii=False))
        sys.exit(0)
sys.exit(1)
PY
		then
			printf '%-16s %-7s %s\n' "$name" "PASS" "из прежнего прогона (каталог продукта не менялся)  $shown"
			return 0
		else
			REUSE=0
		fi
	fi
	rm -f "$extra"
	if ((heavy && FAILED_FAST && !KEEP_GOING)); then
		echo "пропущен: упал быстрый шаг (--keep-going — выполнить всё равно)" >"$log"
		rc=-1; status=SKIPPED; t0=$(date +%s); t1=$t0
	else
		t0=$(date +%s)
		"$@" >"$log" 2>&1
		rc=$?
		t1=$(date +%s)
		if ((rc == 0)); then status=PASS; else status=FAIL; ((heavy)) || FAILED_FAST=1; fi
	fi
	printf '%-16s %-7s rc=%-3s %ss  %s\n' "$name" "$status" "$rc" "$((t1 - t0))" "$shown"
	python3 -I - "$name" "$shown" "$rc" "$status" "$log" "$((t1 - t0))" "$extra" >>"$STEPS" <<'PY'
import json, os, sys
name, cmd, rc, status, log, dur, extra_path = sys.argv[1:8]
try:
    lines = open(log, encoding="utf-8", errors="replace").read().splitlines()
except OSError:
    lines = []
rec = {"name": name, "command": cmd, "rc": int(rc), "status": status,
       "log": log, "duration_s": int(dur), "tail": lines[-30:]}
# Строку пишет designer-batch.sh при срабатывании тайм-аута: шаг снят, результата нет.
import re
if status == "FAIL":
    hit = [m for m in (re.search(r"превышен предел (\d+) с", l) for l in lines) if m]
    if hit:
        rec["timeout_exceeded_s"] = int(hit[-1].group(1))
if extra_path and os.path.isfile(extra_path):
    try:
        extra = json.load(open(extra_path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        extra = None
    if isinstance(extra, dict):
        for key, value in extra.items():
            if key not in rec:
                rec[key] = value
print(json.dumps(rec, ensure_ascii=False))
PY
}

# skip_step <имя> <команда для отчёта> <причина>: шаг не выполняется по правилу гейта (#196), а не из-за отказа.
# В отчёте — status SKIPPED с skip_ok и skip_reason: «пропущен», а не «пройден»; итог гейта такой шаг не валит.
skip_step() {
	local name="$1" shown="$2" reason="$3"
	local log="$LOGS/${name//[:\/ ]/_}.log"
	echo "пропущен: $reason" >"$log"
	printf '%-16s %-7s %s\n' "$name" "SKIPPED" "пропущен: $reason"
	python3 -I - "$name" "$shown" "$log" "$reason" >>"$STEPS" <<'PY'
import json, sys
name, cmd, log, reason = sys.argv[1:5]
print(json.dumps({"name": name, "command": cmd, "rc": -1, "status": "SKIPPED", "log": log, "duration_s": 0,
                  "tail": ["пропущен: " + reason], "skip_ok": True, "skip_reason": reason}, ensure_ascii=False))
PY
}

# thick-client:<имя файла>. Тяжёлый шаг: свой каталог отчёта, таймаут обёртки — её собственный.
# --timeout гейта сюда не передаётся (это таймаут Конфигуратора).
step_thick_client() {
	local scenario="$1" filebase stem out_rel dir report step_name extra wrapper_rc=0
	filebase="$(basename "$scenario")"
	stem="${filebase%.json}"
	[[ "$filebase" == *.json && -n "$stem" ]] || stem="$filebase"
	out_rel="out/release-gate/thick-client/$stem"
	dir="$ROOT/$out_rel"
	report="$dir/thick-client-check.json"
	step_name="thick-client:$filebase"
	extra="$LOGS/${step_name//[:\/ ]/_}.extra.json"
	rm -rf "$dir"
	mkdir -p "$dir"
	"$TOOLS/thick-client-check.sh" scenario --params "$scenario" --out-dir "$out_rel" || wrapper_rc=$?
	python3 -I - "$scenario" "$report" "$extra" "$wrapper_rc" <<'PY'
import hashlib, json, os, sys
scenario, report, extra_path, wrapper_rc_s = sys.argv[1:5]
wrapper_rc = int(wrapper_rc_s)

def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

scenario_sha = sha256_file(scenario)
report_exists = os.path.isfile(report)
report_sha = sha256_file(report) if report_exists else ""
verdict = ""
report_readable = False
if report_exists:
    try:
        data = json.load(open(report, encoding="utf-8-sig"))
        report_readable = isinstance(data, dict)
        raw = data.get("verdict") if report_readable else None
        verdict = raw if isinstance(raw, str) else ""
    except (OSError, json.JSONDecodeError, UnicodeError, AttributeError):
        verdict = ""
        report_readable = False
reason = ""
ok = False
if wrapper_rc == 0:
    if report_exists and report_readable and verdict == "PASS":
        ok = True
    elif not report_exists:
        reason = "код 0, но отчёт thick-client-check.json отсутствует"
    elif not report_readable:
        reason = "код 0, но отчёт не читается"
    else:
        shown = verdict if verdict else "пусто"
        reason = "код 0, но отчёт verdict=%s" % shown
elif wrapper_rc == 1:
    reason = "FAIL"
elif wrapper_rc == 2:
    reason = "отказ запуска"
elif wrapper_rc == 3:
    reason = "нет Xvfb"
else:
    reason = "код %s" % wrapper_rc
extra = {
    "scenario": os.path.abspath(scenario),
    "scenario_sha256": scenario_sha,
    "thick_client_report": os.path.abspath(report) if report_exists else "",
    "thick_client_report_sha256": report_sha,
    "thick_client_verdict": verdict,
    "wrapper_rc": wrapper_rc,
    "reason": "" if ok else reason,
}
with open(extra_path, "w", encoding="utf-8") as handle:
    json.dump(extra, handle, ensure_ascii=False)
    handle.write("\n")
if not ok:
    print(reason)
sys.exit(0 if ok else 1)
PY
}

run_thick_client_steps() {
	local scenario filebase stem shown
	if ((${#THICK_SCENARIOS[@]})); then
		R_THICK_SCENARIOS="$(printf '%s\n' "${THICK_SCENARIOS[@]}")"
	else
		R_THICK_SCENARIOS=""
	fi
	export R_THICK_SCENARIOS
	for scenario in "${THICK_SCENARIOS[@]+"${THICK_SCENARIOS[@]}"}"; do
		filebase="$(basename "$scenario")"
		stem="${filebase%.json}"
		[[ "$filebase" == *.json && -n "$stem" ]] || stem="$filebase"
		shown="tools/thick-client-check.sh scenario --params $(printf '%q' "$scenario") --out-dir $(printf '%q' "out/release-gate/thick-client/$stem")"
		run_step "thick-client:$filebase" 1 "$shown" -- step_thick_client "$scenario"
	done
}

# ---------------------------------------------------------------------------
# Сравнение лога /Out пакетной проверки с базовой линией (режим main-config).
# Находка — непустая строка /Out без фраз успеха; позиция «(стр,кол)» отбрасывается,
# потому что правка сдвигает строки модуля. Сравниваются мультимножества строк.
# ---------------------------------------------------------------------------
COMPARE_PY=$(cat <<'PY'
import collections, json, os, re, sys
name, rc, wrapper, out, baseline_dir, base_sha, command, accepted_path = sys.argv[1:9]
# Промежуточный прогон (--quick): режимов меньше, чем в базовой линии, поэтому мультимножества не сравнить —
# новой считается строка, которой в базовой линии нет вовсе. Рост числа повторов ловит полный гейт.
# Так же сравнивает гейт по изменению (--delta) с сокращённым составом режимов.
subset = len(sys.argv) > 9 and sys.argv[9] == "subset"
rc = int(rc)

def read(path):
    data = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")

NEUTRAL = re.compile(r"^(синтаксических\s+)?ошибок\s+не\s+обнаружено|^проверка\s+\w*\s*(завершена|закончена)"
                     r"|^соединение\s+с\s+хранилищем\s+конфигурации\s+не\s+установлено|^errors\s+were\s+not\s+found")

def findings(path):
    items = []
    for line in read(path).splitlines():
        s = re.sub(r"\s+", " ", line.replace("﻿", "")).strip()
        if not s or NEUTRAL.search(s.lower()):
            continue
        items.append(re.sub(r"\(\d+,\d+\)", "()", s))
    return collections.Counter(items)

fail = []
wrap = read(wrapper) if os.path.exists(wrapper) else ""
if rc not in (0, 1):
    fail.append(f"designer-batch.sh завершился с кодом {rc} (2 — запуск отклонён, 3 — нет экрана): проверка не выполнена")
if re.search(r"сигнал 1, код возврата: тайм-аут", wrap):
    limit = re.search(r"превышен предел (\d+) с", wrap)
    fail.append("превышен предел " + (limit.group(1) + " с" if limit else "времени")
                + ": проверка снята и не завершилась, сравнивать не с чем (--timeout или RELEASE_GATE_TIMEOUT)")
if not os.path.exists(out) or os.path.getsize(out) == 0:
    fail.append(f"лог /Out пуст или не записан: {out}")
meta_path = os.path.join(baseline_dir, "meta.json")
base_log = os.path.join(baseline_dir, f"{name}.1cv8.log")
meta = {}
if not os.path.exists(meta_path) or not os.path.exists(base_log):
    fail.append(f"нет базовой линии {baseline_dir} ({name}): до правок — tools/release-gate.sh --baseline --base {base_sha[:12]}")
else:
    meta = json.load(open(meta_path, encoding="utf-8"))
    if meta.get("base_sha") != base_sha:
        fail.append(f"базовая линия снята на {meta.get('base_sha')}, а база задачи {base_sha}")
    if meta.get("commands", {}).get(name) != command:
        fail.append(f"базовая линия снята другой командой: {meta.get('commands', {}).get(name)!r}, сейчас {command!r}")
if fail:
    print("\n".join(fail))
    sys.exit(1)
src = "импортирована: " + ", ".join(meta.get("imported_from", {}).values()) if meta.get("source") == "imported" else "снята гейтом"
before, after = findings(base_log), findings(out)
new, gone = after - before, before - after
if subset:
    new, gone = collections.Counter({k: v for k, v in after.items() if k not in before}), collections.Counter()
    print("Состав режимов сокращён, базовая линия — полного состава; новая строка — та, которой в ней нет")
print(f"Базовая линия ({src}, {meta.get('created_at')}): {sum(before.values())} строк; сейчас: {sum(after.values())}")
print(f"Новых строк: {sum(new.values())}; ушедших: {sum(gone.values())}")
if gone:
    print("Ушли (не ошибка):")
    for line in list(gone.elements())[:30]:
        print(f"  - {line}")
accepted = set()
if accepted_path:
    for raw in read(accepted_path).splitlines():
        if raw.strip() and not raw.lstrip().startswith("#"):
            accepted.add(re.sub(r"\(\d+,\d+\)", "()", re.sub(r"\s+", " ", raw).strip()))
taken = collections.Counter({k: v for k, v in new.items() if k in accepted})
new -= taken
if taken:
    print(f"Новые, принятые архитектором ({accepted_path}):")
    for line in list(taken.elements())[:200]:
        print(f"  = {line}")
if new:
    print("НОВЫЕ относительно базовой линии:")
    for line in list(new.elements())[:200]:
        print(f"  + {line}")
    sys.exit(1)
print("Новых непринятых замечаний относительно базовой линии нет")
PY
)

# Режим extension с --accepted: каждая находка /Out (позиция «(стр,кол)» отброшена) должна быть в файле.
ACCEPTED_ONLY_PY=$(cat <<'PY'
import collections, os, re, sys
rc, wrapper, out, accepted_path = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]

def read(path):
    data = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")

NEUTRAL = re.compile(r"^(синтаксических\s+)?ошибок\s+не\s+обнаружено|^проверка\s+\w*\s*(завершена|закончена)"
                     r"|^соединение\s+с\s+хранилищем\s+конфигурации\s+не\s+установлено|^errors\s+were\s+not\s+found")
norm = lambda line: re.sub(r"\((\d+,\d+)?\)", "", re.sub(r"\s+", " ", line.replace("\ufeff", "")).strip())
wrap = read(wrapper) if os.path.exists(wrapper) else ""
if rc not in (0, 1):
    print(f"designer-batch.sh завершился с кодом {rc}: проверка не выполнена"); sys.exit(1)
if re.search(r"сигнал 1, код возврата: тайм-аут", wrap):
    limit = re.search(r"превышен предел (\d+) с", wrap)
    print("превышен предел " + (limit.group(1) + " с" if limit else "времени")
          + ": проверка снята и не завершилась (--timeout или RELEASE_GATE_TIMEOUT)"); sys.exit(1)
if not os.path.exists(out) or os.path.getsize(out) == 0:
    print(f"лог /Out пуст или не записан: {out}"); sys.exit(1)
found = collections.Counter(n for n in map(norm, read(out).splitlines()) if n and not NEUTRAL.search(n.lower()))
accepted = {norm(l) for l in read(accepted_path).splitlines() if l.strip() and not l.lstrip().startswith("#")}
taken = collections.Counter({k: v for k, v in found.items() if k in accepted})
rest = found - taken
print(f"Замечаний: {sum(found.values())}; принятых архитектором: {sum(taken.values())}; остальных: {sum(rest.values())}")
for line in list(taken.elements())[:200]:
    print(f"  = {line}")
for line in list(rest.elements())[:200]:
    print(f"  + {line}")
sys.exit(1 if rest else 0)
PY
)

# meta.json базовой линии (оба режима): база, команды двух проверок, источник.
# write_baseline_meta <каталог> <gate|imported> <имя1> <команда1> <имя2> <команда2> [файл1 файл2]
write_baseline_meta() {
	local dir="$1"; shift
	BASE_SHA="$BASE_SHA" HEAD_SHA="$HEAD_SHA" MODES_RAW="${MODES_RAW:-}" LOAD="$LOAD" GATE_MODE="$MODE" GATE_EXT="${EXT:-}" \
	python3 -I - "$dir/meta.json" "$@" <<'PY'
import datetime, hashlib, json, os, sys
e = os.environ
path, source, n1, c1, n2, c2 = sys.argv[1:7]
meta = {"base_sha": e["BASE_SHA"], "sha_head": e["HEAD_SHA"], "source": source, "mode": e["GATE_MODE"],
        "commands": {n1: c1, n2: c2},
        "check_modes": e["MODES_RAW"], "loaded_by_gate": e["LOAD"] == "1",
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
if e["GATE_MODE"] == "extension":
    meta["extension"] = e["GATE_EXT"]
if source == "imported":
    meta["imported_from"] = {n1: sys.argv[7], n2: sys.argv[8]}
    meta["imported_sha256"] = {k: hashlib.sha256(open(v, "rb").read()).hexdigest() for k, v in meta["imported_from"].items()}
    meta["note"] = "командные строки импортированных прогонов гейт не проверял"
json.dump(meta, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
}

# check-bsl-calls по HEAD и по базовому коммиту: валят только новые находки (номер строки отброшен).
# step_bsl_calls_delta <каталог исходников> <базовый коммит>
step_bsl_calls_delta() {
	local src="$1" base="$2" base_dir="$LOGS/base-src" rc_head rc_base
	local -a specs=()
	rm -rf "$base_dir"; mkdir -p "$base_dir/$src"
	# git archive отказывает, если шаблон пути ничего не нашёл: у расширения может не быть
	# общих модулей, у нового расширения в базе — вообще модулей.
	# Не «| grep -q»: при pipefail grep -q выходит на первом совпадении, ls-tree получает SIGPIPE,
	# конвейер возвращает 141 и шаблон молча не добавляется — база выгружается пустой, и все находки
	# HEAD считаются новыми (MVKT-7300, первый прогон на расширении с тысячами модулей).
	"${GIT[@]}" ls-tree -r --name-only "$base" -- "$src" | grep '\.bsl$' >/dev/null && specs+=(":(glob)$src/**/*.bsl")
	"${GIT[@]}" ls-tree --name-only "$base" -- "$src/CommonModules" | grep . >/dev/null && specs+=(":(glob)$src/CommonModules/*.xml")
	if ((${#specs[@]})); then
		git archive "$base" -- "${specs[@]}" | tar -x -C "$base_dir" || { echo "Не выгрузить модули базы $base"; rm -rf "$base_dir"; return 1; }
	fi
	python3 -I "$TOOLS/check-bsl-calls.py" "$src" >"$LOGS/check-bsl-calls.head.txt"; rc_head=$?
	python3 -I "$TOOLS/check-bsl-calls.py" "$base_dir/$src" >"$LOGS/check-bsl-calls.base.txt"; rc_base=$?
	rm -rf "$base_dir"
	((rc_head < 2 && rc_base < 2)) || { echo "check-bsl-calls.py: ошибка запуска (HEAD $rc_head, база $rc_base)"; return 1; }
	# HEAD читается из рабочего каталога, база — из git: находки файлов вне git (полная выгрузка типовой рядом
	# со своими объектами под git) в базе не появятся никогда и новыми не считаются (tools/lib/bsl_calls_delta.py).
	"${GIT[@]}" ls-files -- "$src" | sed "s#^$src/##" >"$LOGS/check-bsl-calls.tracked.txt"
	python3 -I "$TOOLS/lib/bsl_calls_delta.py" "$LOGS/check-bsl-calls.base.txt" "$LOGS/check-bsl-calls.head.txt" \
		--tracked "$LOGS/check-bsl-calls.tracked.txt"
}

# Стандарты разработки и требования «1С:Совместимо» (tools/check-1c-standards.py, #191). С базой скрипт сам берёт
# из git файлы, изменённые в base..HEAD, и их же состояние в базе: валят только новые блокирующие находки,
# типовой код и прежние находки не в счёт. Без базы — все находки каталога. Предупреждения шаг не валят.
# step_standards <каталог исходников> <базовый коммит или пусто>
step_standards() {
	local src="$1" base="$2"
	local -a args=("$src")
	[[ -n "$base" ]] && args+=(--base "$base")
	python3 -I "$TOOLS/check-1c-standards.py" "${args[@]}"
}

# Файлы внутреннего скобочного формата — Ext/Form.bin обычных форм и Ext/Interface.bin интерфейсов — вручную,
# скриптом и инструментами сборки не создают и не правят: самодельный Interface.bin прошёл загрузку, обновление БД,
# обратную выгрузку и гейт, а Конфигуратор аварийно завершался при помещении в хранилище (#171). Интерфейс создаёт
# человек в Конфигураторе, обычную форму — человек или агент навыком form-ordinary (его раздел Editing).
# В исходники файл попадает только выгрузкой из базы — такие файлы перечисляет --bin-exported.
# step_bin_files <каталог исходников> <базовый коммит или пусто>
step_bin_files() {
	local src="$1" base="$2" f p ok bad=0 extra="$LOGS/bin-files.extra.json"
	local -a changed=() allowed=()
	if [[ -z "$base" ]]; then
		echo "Нет базы для сравнения (ни --base, ни основной ветки): добавленные и изменённые .bin не проверить"
		return 1
	fi
	mapfile -t changed < <("${GIT[@]}" diff --name-only --no-renames --diff-filter=AM "$base" HEAD -- "$src" |
		{ grep -E '(^|/)Ext/(Form|Interface)\.bin$' || true; })
	if [[ -n "$BIN_EXPORTED" ]]; then
		while IFS= read -r p || [[ -n "$p" ]]; do
			p="${p%$'\r'}"; p="${p%%#*}"; p="${p#"${p%%[![:space:]]*}"}"; p="${p%"${p##*[![:space:]]}"}"
			[[ -n "$p" ]] && allowed+=("$p")
		done <"$BIN_EXPORTED"
	fi
	printf '%s\n' "${changed[@]+"${changed[@]}"}" | python3 -I -c '
import json, sys
json.dump({"bin_files": [l for l in sys.stdin.read().splitlines() if l]}, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False)' "$extra"
	if ((${#changed[@]} == 0)); then
		echo "Добавленных и изменённых Ext/Form.bin и Ext/Interface.bin в $src к базе $base нет"
		return 0
	fi
	for f in "${changed[@]}"; do
		ok=0
		for p in "${allowed[@]+"${allowed[@]}"}"; do
			# shellcheck disable=SC2053  # p — шаблон
			[[ "$f" == $p ]] && { ok=1; break; }
		done
		if ((ok)); then echo "  ВЫГРУЖЕН  $f"; else echo "  ОТКАЗ     $f"; bad=1; fi
	done
	if ((bad)); then
		echo "В разнице $base..HEAD добавлены или изменены файлы обычных форм и интерфейсов (.bin)."
		echo "В исходники такой файл попадает только выгрузкой из базы. Обычную форму меняют навыком form-ordinary: после"
		echo "его проверок агент сам вносит выгруженный Form.bin в --bin-exported <файл>. Interface.bin создаёт человек"
		echo "в Конфигураторе, его вносит архитектор или владелец."
		return 1
	fi
	echo "Все изменённые .bin перечислены как выгруженные из базы ($BIN_EXPORTED)"
}

# ===========================================================================
# Режим extension
# ===========================================================================
run_extension() {
	[[ -n "$EXT" ]] || { echo "EXTENSION_NAME не задан (окружение или .dev.env)" >&2; exit 2; }
	EXT_ROOT="${EXTENSIONS_PATH:-$(dev_env_value EXTENSIONS_PATH)}"
	EXT_DIR=""
	for dir in "$EXT_ROOT" src/cfe cfe; do
		[[ -n "$dir" && -f "$dir/$EXT/Configuration.xml" ]] && { EXT_DIR="$(realpath --relative-to="$ROOT" "$dir/$EXT")"; break; }
	done
	[[ -n "$EXT_DIR" ]] || { echo "Не найден Configuration.xml расширения $EXT" >&2; exit 2; }
	CONFIG="$EXT_DIR/Configuration.xml"
	DEMO_CMD="${RELEASE_GATE_DEMO_CMD:-$(dev_env_value RELEASE_GATE_DEMO_CMD)}"
	VERSION="$(xml_version <"$CONFIG")"

	# Основная ветка. Есть удалённый origin — его HEAD, main или master (после fetch). Нет origin
	# (проект «только хранилище» с локальным git) — локальная main или master; созданные вручную
	# refs/remotes/origin/* в таком клоне не читаются: они не обновляются и устаревают.
	MAIN_REF=""
	if git remote get-url origin >/dev/null 2>&1; then
		HAS_ORIGIN=1
		git fetch -q --tags origin 2>"$LOGS/fetch.log" || true
		MAIN_REF="$(git symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null || true)"
		if [[ -z "$MAIN_REF" ]]; then
			for b in origin/main origin/master; do
				git rev-parse -q --verify "$b" >/dev/null && { MAIN_REF="$b"; break; }
			done
		fi
	else
		HAS_ORIGIN=0
		for b in main master; do
			git rev-parse -q --verify "refs/heads/$b" >/dev/null && { MAIN_REF="$b"; break; }
		done
	fi
	MAIN_SHA="$( [[ -n "$MAIN_REF" ]] && git rev-parse "$MAIN_REF" || true)"
	RELEASE_TAG="$( [[ -n "$MAIN_REF" ]] && git describe --tags --abbrev=0 "$MAIN_REF" 2>/dev/null || true)"
	RELEASE_VERSION=""
	if [[ -n "$RELEASE_TAG" ]]; then
		RELEASE_VERSION="$(git show "$RELEASE_TAG:$CONFIG" 2>/dev/null | xml_version || true)"
		[[ -n "$RELEASE_VERSION" ]] || RELEASE_VERSION="$(grep -oE '[0-9]+(\.[0-9]+)+$' <<<"$RELEASE_TAG" || true)"
	fi

	# Сравнение с базой: расширение в своём хранилище (REPOSITORY_PATH) или явные ключи базовой линии.
	# Перехватывающее расширение, проверенное /CheckModules -Extension отдельно от соседних расширений,
	# даёт сотни давних «Переменная не определена»; check-can-apply — давние аннотации на исчезнувшие
	# методы. Их сравнивают с состоянием до правки, а не с нулём (MVKT-7298).
	EXT_REPO=0; [[ -n "${REPO// /}" ]] && EXT_REPO=1
	EXT_BASELINE=0
	if ((EXT_REPO || BASELINE_RUN)) || [[ -n "$BASE_REV$IMPORT_CM$BASELINE_DIR_ARG" ]]; then EXT_BASELINE=1; fi
	BASE_SHA=""
	BASELINE_DIR="${BASELINE_DIR_ARG:-$OUT/release-gate-baseline}"
	if ((EXT_BASELINE)); then
		if [[ -n "$BASE_REV" ]]; then
			BASE_SHA="$(git rev-parse -q --verify "$BASE_REV^{commit}")" || { echo "--base $BASE_REV: нет такого коммита" >&2; exit 2; }
		elif [[ -n "$MAIN_REF" ]]; then
			BASE_SHA="$(git merge-base "$MAIN_REF" HEAD)" || { echo "Нет общего предка HEAD и $MAIN_REF: укажите --base" >&2; exit 2; }
		else
			echo "Основная ветка не найдена (ни origin, ни локальной main/master): укажите --base" >&2; exit 2
		fi
	fi
	[[ -z "$ACCEPTED" || -s "$ACCEPTED" ]] || { echo "--accepted: нет файла или он пуст: $ACCEPTED" >&2; exit 2; }

	CFE="${CFE_GIVEN:-$OUT/$EXT-$VERSION.cfe}"
	CFE_SHA=""
	DB=("$TOOLS/designer-batch.sh" --timeout "$TIMEOUT")
	read -r -a CM_MODES <<<"$EXT_FULL_MODES"
	CM=(/CheckModules "${CM_MODES[@]}" -Extension "$EXT")
	CA=(/CheckCanApplyConfigurationExtensions -Extension "$EXT")
	CM_SHOWN="$(q "${CM[@]}")"; CM_SHOWN="${CM_SHOWN% }"
	# Команда полного состава: ею снята базовая линия, с ней сверяется meta.json и в промежуточном прогоне.
	CM_FULL_SHOWN="$CM_SHOWN"
	QUICK_MODES_SHOWN=""
	if ((QUICK)); then
		# Сокращённый состав режимов задаёт проект: подмножество режимов полного гейта, в его порядке.
		QUICK_MODES_RAW="${RELEASE_GATE_QUICK_CHECK_MODES:-$(dev_env_value RELEASE_GATE_QUICK_CHECK_MODES)}"
		[[ -n "${QUICK_MODES_RAW// /}" ]] || QUICK_MODES_RAW="-ThinClient -Server"
		read -r -a quick_asked <<<"$QUICK_MODES_RAW"
		for m in "${quick_asked[@]}"; do
			[[ " ${CM_MODES[*]} " == *" $m "* ]] || {
				echo "RELEASE_GATE_QUICK_CHECK_MODES: «$m» — не режим полного гейта расширения (${CM_MODES[*]})" >&2; exit 2; }
		done
		QUICK_MODES=()
		for m in "${CM_MODES[@]}"; do
			[[ " ${quick_asked[*]} " == *" $m "* ]] && QUICK_MODES+=("$m")
		done
		QUICK_MODES_SHOWN="${QUICK_MODES[*]}"
		CM=(/CheckModules "${QUICK_MODES[@]}" -Extension "$EXT")
		CM_SHOWN="$(q "${CM[@]}")"; CM_SHOWN="${CM_SHOWN% }"
	fi
	[[ "${RELEASE_GATE_SKIP_UNCHANGED_EXTENSION:-$(dev_env_value RELEASE_GATE_SKIP_UNCHANGED_EXTENSION)}" == 1 ]] && SKIP_UNCHANGED=1
	CA_SHOWN="$(q "${CA[@]}")"; CA_SHOWN="${CA_SHOWN% }"

	step_clean_tree() {
		local dirty
		dirty="$(git status --porcelain -- "$EXT_DIR")"
		if [[ -n "$dirty" ]]; then
			echo "Незакоммиченные правки в $EXT_DIR — отчёт не будет соответствовать SHA $HEAD_SHA и дереву каталога:"
			echo "$dirty"
			return 1
		fi
		echo "Каталог $EXT_DIR совпадает с коммитом $HEAD_SHA"
	}

	# --- Импорт готовой базовой линии: без Конфигуратора и без отчёта гейта.
	if [[ -n "$IMPORT_CM" ]]; then
		for f in "$IMPORT_CM" "$IMPORT_CC"; do [[ -s "$f" ]] || { echo "Нет файла или он пуст: $f" >&2; exit 2; }; done
		mkdir -p "$BASELINE_DIR" || exit 2
		rm -f "$BASELINE_DIR"/*
		cp "$IMPORT_CM" "$BASELINE_DIR/check-modules.1cv8.log" && cp "$IMPORT_CC" "$BASELINE_DIR/check-can-apply.1cv8.log" || exit 2
		write_baseline_meta "$BASELINE_DIR" imported check-modules "$CM_SHOWN" check-can-apply "$CA_SHOWN" "$IMPORT_CM" "$IMPORT_CC" || exit 2
		echo "Базовая линия расширения $EXT импортирована в $BASELINE_DIR (база $BASE_SHA):"
		cat "$BASELINE_DIR/meta.json"
		exit 0
	fi

	# --- Снятие базовой линии: дерево расширения и база — в состоянии «было».
	if ((BASELINE_RUN)); then
		mkdir -p "$BASELINE_DIR" || exit 2
		rm -f "$BASELINE_DIR"/*
		REPORT_JSON="$BASELINE_DIR/baseline.json"
		REPORT_TXT="$BASELINE_DIR/baseline.txt"
		rm -f "$LOGS"/*.log "$LOGS"/*.result "$LOGS"/*.extra.json "$STEPS"
		: >"$STEPS"
		step_base_state() {
			if git diff --quiet "$BASE_SHA" HEAD -- "$EXT_DIR"; then
				echo "$EXT_DIR в HEAD совпадает с базой $BASE_SHA"
			else
				echo "$EXT_DIR в HEAD отличается от базы $BASE_SHA — базовая линия снимается до правок:"
				"${GIT[@]}" diff --stat "$BASE_SHA" HEAD -- "$EXT_DIR" | tail -n 20
				return 1
			fi
		}
		step_baseline_check() {  # имя, затем команда
			local name="$1" rc; shift
			"${DB[@]}" --out "$BASELINE_DIR/$name.1cv8.log" --result "$BASELINE_DIR/$name.result" -- "$@"
			rc=$?
			((rc == 0 || rc == 1)) || { echo "designer-batch.sh: код $rc — проверка не выполнена"; return 1; }
			[[ -s "$BASELINE_DIR/$name.1cv8.log" ]] || { echo "Лог /Out пуст"; return 1; }
			echo "Базовая линия $name: $(grep -c . "$BASELINE_DIR/$name.1cv8.log") строк /Out (давние замечания — не провал)"
		}
		echo "release-gate --baseline: $BRANCH $HEAD_SHA, расширение $EXT $VERSION, база $BASE_SHA"
		run_step clean-tree 0 "git status --porcelain -- $EXT_DIR" -- step_clean_tree
		run_step base-state 0 "git diff --quiet $BASE_SHA HEAD -- $EXT_DIR" -- step_base_state
		run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN" -- step_baseline_check check-modules "${CM[@]}"
		run_step check-can-apply 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CA_SHOWN" -- step_baseline_check check-can-apply "${CA[@]}"
		if ! grep -q '"status": "\(FAIL\|SKIPPED\)"' "$STEPS"; then
			write_baseline_meta "$BASELINE_DIR" gate check-modules "$CM_SHOWN" check-can-apply "$CA_SHOWN" || exit 2
		fi
		export R_EXT="$EXT" R_VERSION="$VERSION" R_BASE_SHA="$BASE_SHA" R_BASELINE_DIR="$BASELINE_DIR" R_REPO="$REPO" \
			R_BASELINE_RUN=1 R_EXT_BASELINE=1
		return
	fi

	# --- Гейт по изменению (#198): состав режимов /CheckModules — по изменениям от последнего ПОЛНОГО гейта.
	# Решение принимает tools/lib/gate_delta.py по git; отказ и ошибки — до любых шагов, прежний отчёт остаётся на месте.
	if ((DELTA)); then
		DELTA_JSON="$LOGS/delta.json"
		rm -f "$DELTA_JSON"
		delta_out="$(GATE_EXT="$EXT" BASE_SHA="$BASE_SHA" \
			ACCEPTED_SHA="$( [[ -n "$ACCEPTED" ]] && sha256sum "$ACCEPTED" | cut -d' ' -f1)" \
			python3 -I - "$REPORT_JSON" "$TOOLS/lib/gate_delta.py" "$EXT_DIR" "$HEAD_SHA" "$EXT_FULL_MODES" "$DELTA_JSON" <<'PY'
import json, os, subprocess, sys
report, helper, pdir, head, full_modes, out = sys.argv[1:7]
full = full_modes.split()
e = os.environ

def stop(text):
    print("--delta: " + text, file=sys.stderr)
    print("Нужен полный гейт: tools/release-gate.sh без --delta (с теми же остальными ключами).", file=sys.stderr)
    sys.exit(2)

def git(*args):
    res = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, text=True, encoding="utf-8")
    return res.returncode, res.stdout.strip()

if not os.path.isfile(report):
    stop("нет отчёта out/release-gate.json — гейт по изменению идёт только после пройденного полного гейта")
try:
    r = json.load(open(report, encoding="utf-8"))
    if not isinstance(r, dict):
        raise ValueError("не объект JSON")
except (OSError, ValueError) as err:
    stop(f"отчёт {report} не прочитать: {err}")
if r.get("baseline_run") or r.get("quick"):
    stop("out/release-gate.json — не отчёт гейта (базовая линия или промежуточный прогон)")
if r.get("result") != "PASS":
    stop(f"итог прежнего гейта — {r.get('result') or 'нет'}, а не PASS")
if r.get("mode") != "extension" or r.get("extension") != e["GATE_EXT"]:
    stop(f"прежний отчёт — другого режима или расширения ({r.get('mode')}, {r.get('extension')})")
if r.get("gate_version") not in (7, 8, 9):
    stop(f"прежний отчёт версии {r.get('gate_version')}: в нём нет отпечатка каталога продукта")
if (r.get("base_sha") or "") != e["BASE_SHA"] or (r.get("accepted_findings_sha256") or "") != e["ACCEPTED_SHA"]:
    stop("база сравнения или файл --accepted отличаются от прежнего гейта")
prev_delta = r.get("delta") if isinstance(r.get("delta"), dict) else None
if prev_delta and prev_delta.get("reduced"):
    anchor = prev_delta.get("full_gate") or {}
else:
    step = next((s for s in r.get("steps") or [] if s.get("name") == "check-modules"), None)
    if not step or step.get("status") != "PASS":
        stop("в прежнем полном гейте шаг check-modules не выполнялся (пропущен или отсутствует)")
    lost = [m for m in full if m not in step.get("command", "").split()]
    if lost:
        stop("прежний гейт проверял модули не во всех режимах: нет " + " ".join(lost))
    anchor = {"sha_head": r.get("sha_head"), "product_tree": r.get("product_tree"),
              "finished_at": r.get("finished_at"), "check_modes": full_modes}
a_sha, a_tree = anchor.get("sha_head") or "", anchor.get("product_tree") or ""
if not a_sha or not a_tree:
    stop("в прежнем отчёте нет коммита и дерева каталога продукта полного гейта")
if git("cat-file", "-e", a_sha + "^{commit}")[0] != 0:
    stop(f"коммита полного гейта {a_sha} в репозитории нет")
if git("rev-parse", "-q", "--verify", f"{a_sha}:{pdir}")[1] != a_tree:
    stop(f"каталог {pdir} в коммите полного гейта {a_sha} не совпадает с отпечатком отчёта")
if git("merge-base", "--is-ancestor", a_sha, head)[0] != 0:
    stop(f"коммит полного гейта {a_sha} — не предок головы {head}: история переписана")
res = subprocess.run([sys.executable, "-I", helper, "--dir", pdir, "--from", a_sha, "--to", head, "--modes", full_modes],
                     capture_output=True, text=True, encoding="utf-8")
if res.returncode != 0:
    stop("состав режимов не определить: " + (res.stderr.strip() or "tools/lib/gate_delta.py завершился с ошибкой"))
d = json.loads(res.stdout)
if d["decision"] == "refuse":
    print(f"--delta: нужен полный гейт: {d['reason']}.", file=sys.stderr)
    print(f"Изменения каталога {pdir} после полного гейта на {a_sha}:", file=sys.stderr)
    for x in d["refusals"][:50]:
        print(f"  {x['status']} {x['path']} — {x['why']}", file=sys.stderr)
    if len(d["refusals"]) > 50:
        print(f"  … и ещё {len(d['refusals']) - 50}", file=sys.stderr)
    print("Запустите tools/release-gate.sh без --delta (с теми же остальными ключами).", file=sys.stderr)
    sys.exit(2)
if d["decision"] == "unchanged":
    print("unchanged")
    sys.exit(0)
json.dump({"reduced": d["decision"] == "reduced", "full_gate": anchor,
           "previous": {"sha_head": r.get("sha_head"), "finished_at": r.get("finished_at"),
                        "delta": bool(prev_delta and prev_delta.get("reduced"))},
           "changed": d["changed"], "check_modes": " ".join(d["modes"]), "full_check_modes": full_modes,
           "reason": d["reason"], "table_version": d["table_version"]},
          open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(d["decision"] + " " + " ".join(d["modes"]))
PY
		)" || exit 2
		case "$delta_out" in
			unchanged)
				DELTA=0
				echo "--delta: каталог $EXT_DIR после полного гейта не менялся — обычный прогон (тяжёлые шаги берутся из прежнего отчёта)" ;;
			"full "*)
				echo "--delta: изменения требуют всех режимов /CheckModules — выполняется полный гейт (причина — в отчёте, delta.reason)" ;;
			"reduced "*)
				DELTA_REDUCED=1
				read -r -a DELTA_MODES <<<"${delta_out#reduced }"
				CM=(/CheckModules "${DELTA_MODES[@]}" -Extension "$EXT")
				CM_SHOWN="$(q "${CM[@]}")"; CM_SHOWN="${CM_SHOWN% }"
				echo "--delta: /CheckModules в режимах ${DELTA_MODES[*]} (изменения от полного гейта — $LOGS_REL/delta.json)" ;;
			*) echo "--delta: состав режимов не определён" >&2; exit 2 ;;
		esac
	fi

	gate_reuse_init "$EXT_DIR"
	# При переносе тяжёлых шагов их логи остаются на месте: записи шагов ссылаются на них.
	((REUSE)) || rm -f "$LOGS"/*.log "$LOGS"/*.result "$LOGS"/*.extra.json
	rm -f "$STEPS" "$REPORT_JSON" "$REPORT_TXT"
	: >"$STEPS"

	step_contains_main() {
		if [[ -z "$MAIN_REF" ]]; then
			if ((HAS_ORIGIN)); then echo "Не найдена основная ветка origin (origin/HEAD, origin/main, origin/master)"
			else echo "Удалённого origin нет, локальной main/master тоже"; fi
			return 1
		fi
		((HAS_ORIGIN)) || echo "Удалённого origin нет: сравнение с локальной основной веткой $MAIN_REF"
		if git merge-base --is-ancestor "$MAIN_REF" HEAD; then
			echo "Ветка $BRANCH содержит $MAIN_REF ($MAIN_SHA)"
		else
			# Основная ветка ушла вперёд. Если она ушла только нейтральными путями (документация,
			# спецификации — tools/merge-slot.sh), в сборку они не входят и перегонять гейт не нужно.
			local ahead
			ahead="$(git -c core.quotePath=false diff --name-only "HEAD...$MAIN_REF" | bash tools/merge-slot.sh significant)"
			if [[ -z "$ahead" ]]; then
				echo "Ветка $BRANCH не содержит $MAIN_REF ($MAIN_SHA), но основная ветка ушла вперёд только" \
					"нейтральными путями ($(bash tools/merge-slot.sh patterns | tr '\n' ' ')): допустимо"
				git -c core.quotePath=false diff --name-only "HEAD...$MAIN_REF" | sed 's/^/  /'
			else
				echo "Ветка $BRANCH не содержит актуальный $MAIN_REF ($MAIN_SHA): перенесите ветку на него."
				echo "Значимые файлы основной ветки, которых нет в ветке:"
				sed 's/^/  /' <<<"$ahead"
				return 1
			fi
		fi
	}
	step_version() {
		local rc=0 lowest tags
		[[ -n "$VERSION" ]] || { echo "В $CONFIG нет <Version>"; return 1; }
		echo "Версия в $CONFIG: $VERSION; последний релиз: ${RELEASE_TAG:-нет} (${RELEASE_VERSION:-—})"
		if [[ -n "$RELEASE_VERSION" ]]; then
			lowest="$(printf '%s\n%s\n' "$VERSION" "$RELEASE_VERSION" | sort -V | head -n1)"
			if [[ "$VERSION" == "$RELEASE_VERSION" || "$lowest" == "$VERSION" ]]; then
				echo "Версия $VERSION не выше последнего релиза $RELEASE_VERSION: номер — следующий от релиза"
				rc=1
			fi
		fi
		tags="$(git tag -l | grep -E "(^|[^0-9.])${VERSION//./\\.}$" || true)"
		if [[ -n "$tags" ]]; then
			echo "Номер $VERSION уже занят тегом: $tags"
			rc=1
		fi
		((rc)) || echo "Номер $VERSION свободен и выше выпущенного"
		return "$rc"
	}
	step_demo() {
		local base="$1" cmd
		[[ -n "$DEMO_CMD" ]] || { echo "RELEASE_GATE_DEMO_CMD не задан: проверка на демо-базе $base не настроена"; return 1; }
		[[ -f "$CFE" ]] || { echo "Нет сборки $CFE"; return 1; }
		cmd="${DEMO_CMD//\{base\}/$(printf '%q' "$base")}"
		cmd="${cmd//\{cfe\}/$(printf '%q' "$CFE")}"
		echo "+ $cmd"
		bash -c "$cmd"
	}

	echo "release-gate$( ((QUICK)) && echo " --quick")$( ((DELTA_REDUCED)) && echo " --delta"): $BRANCH $HEAD_SHA, расширение $EXT $VERSION${BASE_SHA:+, база $BASE_SHA}${REPO:+, хранилище $REPO}"
	run_step clean-tree 0 "git status --porcelain -- $EXT_DIR" -- step_clean_tree
	((QUICK)) || run_step contains-main 0 "git merge-base --is-ancestor ${MAIN_REF:-origin/main} HEAD || tools/merge-slot.sh significant-diff HEAD ${MAIN_REF:-origin/main}" -- step_contains_main
	run_step conflict-markers 0 "git grep -I -n -E '^(<<<<<<<|>>>>>>>)( |$)|^=======$' HEAD" -- step_conflict_markers
	((QUICK)) || run_step version 0 "<Version> $CONFIG > последний тег ${RELEASE_TAG:-—}; git tag -l '*$VERSION'" -- step_version
	if ((EXT_BASELINE)); then
		run_step check-bsl-calls 0 "python3 -I tools/check-bsl-calls.py $EXT_DIR — новые находки к $BASE_SHA" -- step_bsl_calls_delta "$EXT_DIR" "$BASE_SHA"
	else
		run_step check-bsl-calls 0 "python3 -I tools/check-bsl-calls.py $EXT_DIR" -- python3 -I "$TOOLS/check-bsl-calls.py" "$EXT_DIR"
	fi
	# База шага bin-files: база сравнения, а без неё — общий предок с основной веткой.
	BIN_BASE="$BASE_SHA"
	[[ -n "$BIN_BASE" || -z "$MAIN_REF" ]] || BIN_BASE="$(git merge-base "$MAIN_REF" HEAD 2>/dev/null || true)"
	run_step bin-files 0 "git diff --name-only --diff-filter=AM ${BIN_BASE:-<нет базы>} HEAD -- $EXT_DIR | Ext/(Form|Interface).bin ⊆ --bin-exported" -- step_bin_files "$EXT_DIR" "$BIN_BASE"
	run_step check-1c-standards 0 "python3 -I tools/check-1c-standards.py $EXT_DIR${BIN_BASE:+ --base $BIN_BASE}" -- step_standards "$EXT_DIR" "$BIN_BASE"

	# Расширение не менялось к базе (#196): правка только основной конфигурации в проекте с двумя контурами.
	# В промежуточном прогоне — всегда; в полном гейте — только по настройке проекта: правка основной конфигурации
	# может сломать модули расширения, которое её расширяет, и решать, зависит ли оно от неё, должен проект.
	# Без базы (нет ни --base, ни основной ветки) пропуска нет.
	EXT_UNCHANGED=0
	if ((QUICK || SKIP_UNCHANGED)) && [[ -n "$BIN_BASE" ]] && git diff --quiet "$BIN_BASE" HEAD -- "$EXT_DIR"; then
		EXT_UNCHANGED=1
	fi
	UNCHANGED_REASON="расширение не менялось (в ${BIN_BASE:0:12}..HEAD нет изменений в $EXT_DIR)"

	if ((LOAD && EXT_REPO && EXT_UNCHANGED)); then
		skip_step load "tools/designer-batch.sh --load --repository -- /LoadConfigFromFiles $EXT_DIR -Extension $EXT -listFile $LOGS_REL/load-list.txt" "$UNCHANGED_REASON"
	elif ((LOAD)) && ((EXT_REPO)); then
		# База привязана к хранилищу расширения: vrunner cfe load платформа отклоняет («Соединение с
		# хранилищем конфигурации не установлено. Загрузка невозможна: текущая конфигурация помещена
		# в хранилище»), а полная загрузка запрещена. Поэтому — по списку изменённых файлов base..HEAD
		# с параметрами хранилища; объекты списка должны быть захвачены. XML объектов-владельцев
		# в список не добавляются: модуль формы грузится без захвата документа (MVKT-7298).
		LOAD_LIST="$LOGS/load-list.txt"
		step_load_cfe_repo() {
			local f deleted
			deleted="$("${GIT[@]}" diff --name-only --diff-filter=D "$BASE_SHA" HEAD -- "$EXT_DIR")"
			if [[ -n "$deleted" ]]; then
				echo "Удалённые файлы загрузкой по списку не переносятся — удалите объекты в базе через хранилище:"
				echo "$deleted"
				return 1
			fi
			: >"$LOAD_LIST"
			while IFS= read -r f; do
				echo "${f#"$EXT_DIR"/}" >>"$LOAD_LIST"
			done < <("${GIT[@]}" diff --name-only --no-renames "$BASE_SHA" HEAD -- "$EXT_DIR")
			sort -u -o "$LOAD_LIST" "$LOAD_LIST"
			[[ -s "$LOAD_LIST" ]] || { echo "Нечего загружать: разницы в $EXT_DIR к базе $BASE_SHA нет"; return 1; }
			echo "Список загрузки ($LOAD_LIST):"; sed 's/^/  /' "$LOAD_LIST"
			"${DB[@]}" --load --repository --out "$LOGS/load.1cv8.log" --result "$LOGS/load.result" -- \
				/LoadConfigFromFiles "$ROOT/$EXT_DIR" -Extension "$EXT" -listFile "$LOAD_LIST" || return 1
			xvfb-run -a vrunner infobase update --target "$EXT"
		}
		run_step load 1 "tools/designer-batch.sh --load --repository -- /LoadConfigFromFiles $EXT_DIR -Extension $EXT -listFile $LOGS_REL/load-list.txt && xvfb-run -a vrunner infobase update --target $EXT" -- step_load_cfe_repo
	elif ((LOAD)); then
		load_cmd() {
			xvfb-run -a vrunner cfe load --no-update-db --extension-name "$EXT" "$EXT_DIR" &&
				xvfb-run -a vrunner infobase update --target "$EXT"
		}
		run_step load 1 "xvfb-run -a vrunner cfe load --no-update-db --extension-name $EXT $EXT_DIR && xvfb-run -a vrunner infobase update --target $EXT" -- load_cmd
	fi

	if ((EXT_BASELINE)); then
		# С базовой линией — новые замечания к ней (минус --accepted); без неё — все замечания ⊆ --accepted;
		# без того и другого — вердикт обёртки «с нуля», как до gate_version 4, с подсказкой снять базовую линию.
		step_ext_check() {  # имя, показанная команда, затем команда
			local name="$1" shown="$2" rc have_base=0; shift 2
			local out="$LOGS/$name.1cv8.log" wrap="$LOGS/$name.wrapper.log"
			[[ -f "$BASELINE_DIR/meta.json" && -f "$BASELINE_DIR/$name.1cv8.log" ]] && have_base=1
			"${DB[@]}" --out "$out" --result "$LOGS/$name.result" -- "$@" >"$wrap" 2>&1
			rc=$?
			cat "$wrap"
			if ((have_base)); then
				echo "--- сравнение с базовой линией"
				python3 -I -c "$COMPARE_PY" "$name" "$rc" "$wrap" "$out" "$BASELINE_DIR" "$BASE_SHA" "$shown" "$ACCEPTED" \
					"$( ((QUICK || DELTA_REDUCED)) && echo subset || echo exact)"
			elif [[ -n "$ACCEPTED" ]]; then
				echo "--- базовой линии нет: сверка с принятыми замечаниями ($ACCEPTED)"
				python3 -I -c "$ACCEPTED_ONLY_PY" "$rc" "$wrap" "$out" "$ACCEPTED"
			else
				echo "--- базовой линии $BASELINE_DIR ($name) нет: вердикт обёртки без сравнения."
				echo "Давние замечания здесь валят шаг. До правок: tools/release-gate.sh --baseline${BASE_REV:+ --base ${BASE_SHA:0:12}} (или --import-baseline)"
				return "$rc"
			fi
		}
		if ((EXT_UNCHANGED)); then
			skip_step check-modules "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN; новые к базовой линии" "$UNCHANGED_REASON"
		else
			run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN; новые к базовой линии" -- \
				step_ext_check check-modules "$CM_FULL_SHOWN" "${CM[@]}"
		fi
		((QUICK)) || run_step check-can-apply 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CA_SHOWN; новые к базовой линии" -- \
			step_ext_check check-can-apply "$CA_SHOWN" "${CA[@]}"
	else
		if ((EXT_UNCHANGED)); then
			skip_step check-modules "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN" "$UNCHANGED_REASON"
		elif [[ -n "$ACCEPTED" ]]; then
			# Клиентские режимы /CheckModules компилируют и модули основной конфигурации: известные ошибки
			# типовой (например, тип, которого нет в сборке платформы) архитектор принимает файлом --accepted.
			# Шаг проходит, только если каждая строка /Out есть в этом файле.
			step_check_modules_accepted() {
				local out="$LOGS/check-modules.1cv8.log" wrap="$LOGS/check-modules.wrapper.log" rc
				"${DB[@]}" --out "$out" --result "$LOGS/check-modules.result" -- "${CM[@]}" >"$wrap" 2>&1
				rc=$?
				cat "$wrap"
				echo "--- сверка с принятыми замечаниями ($ACCEPTED)"
				python3 -I -c "$ACCEPTED_ONLY_PY" "$rc" "$wrap" "$out" "$ACCEPTED"
			}
			run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN; все замечания ⊆ --accepted" -- step_check_modules_accepted
		else
			run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN" -- \
				"${DB[@]}" --out "$LOGS/check-modules.1cv8.log" --result "$LOGS/check-modules.result" -- "${CM[@]}"
		fi
		((QUICK)) || run_step check-can-apply 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CA_SHOWN" -- \
			"${DB[@]}" --out "$LOGS/check-can-apply.1cv8.log" --result "$LOGS/check-can-apply.result" -- "${CA[@]}"
	fi

	if ((QUICK)); then
		# Промежуточный прогон: сборки, контрольной суммы, демо-баз и толстого клиента нет — их даёт полный гейт.
		CFE=""
		export R_QUICK_MODES="$QUICK_MODES_SHOWN" R_NOT_RUN="contains-main,version,check-can-apply,build-cfe,sha256,demo:*,thick-client:*"
	elif [[ -n "$CFE_GIVEN" ]]; then
		run_step build-cfe 1 "готовый файл --cfe $CFE" -- test -s "$CFE"
	else
		((REUSE && REUSE_BUILD)) || rm -f "$CFE"   # сборка прежнего прогона переносится вместе с шагом
		DC=(/DumpCfg "$CFE" -Extension "$EXT")
		run_step build-cfe 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $(q "${DC[@]}")" -- \
			"${DB[@]}" --out "$LOGS/build-cfe.1cv8.log" --result "$LOGS/build-cfe.result" -- "${DC[@]}"
	fi
	((QUICK)) || run_step sha256 1 "sha256sum $CFE" -- sha256sum "$CFE"
	[[ -n "$CFE" && -s "$CFE" ]] && CFE_SHA="$(sha256sum "$CFE" | cut -d' ' -f1)"

	if [[ -n "$DEMO_BASES" ]]; then
		IFS=',' read -r -a demo_list <<<"$DEMO_BASES"
		for base in "${demo_list[@]}"; do
			base="${base// /}"
			[[ -n "$base" ]] && run_step "demo:$base" 1 "${DEMO_CMD:-RELEASE_GATE_DEMO_CMD не задан} (base=$base)" -- step_demo "$base"
		done
	fi

	((QUICK)) || run_thick_client_steps

	export R_SKIP_UNCHANGED="$SKIP_UNCHANGED"
	export R_EXT="$EXT" R_VERSION="$VERSION" R_MAIN_REF="$MAIN_REF" R_MAIN_SHA="$MAIN_SHA" \
		R_RELEASE_TAG="$RELEASE_TAG" R_RELEASE_VERSION="$RELEASE_VERSION" R_CFE="$CFE" R_CFE_SHA="$CFE_SHA" \
		R_DEMO_BASES="$DEMO_BASES" R_EXT_BASELINE="$EXT_BASELINE" R_BASE_SHA="$BASE_SHA" \
		R_BASELINE_DIR="$( ((EXT_BASELINE)) && echo "$BASELINE_DIR")" R_REPO="$REPO" R_BASELINE_RUN=0 \
		R_ACCEPTED="$ACCEPTED" R_ACCEPTED_SHA="$( [[ -n "$ACCEPTED" ]] && sha256sum "$ACCEPTED" | cut -d' ' -f1)"
}

# ===========================================================================
# Режим main-config
# ===========================================================================
run_main_config() {
	SRC=""
	for dir in "${EXPORT_PATH:-$(dev_env_value EXPORT_PATH)}" src/cf cf; do
		[[ -n "$dir" && -f "$dir/Configuration.xml" ]] && { SRC="$(realpath --relative-to="$ROOT" "$dir")"; break; }
	done
	[[ -n "$SRC" ]] || { echo "Не найден Configuration.xml основной конфигурации (EXPORT_PATH, src/cf)" >&2; exit 2; }
	# Промежуточный прогон полную проверку типовой не выполняет, даже если она включена настройкой проекта.
	((QUICK)) || { [[ "${RELEASE_GATE_FULL_CHECK:-$(dev_env_value RELEASE_GATE_FULL_CHECK)}" == 1 ]] && FULL_CHECK=1; }
	if ((!FULL_CHECK)) && { ((BASELINE_RUN)) || [[ -n "$IMPORT_CM" ]]; }; then
		echo "Базовая линия нужна только для полной проверки типовой: добавьте --full-check (по умолчанию она выключена)" >&2; exit 2
	fi
	MODES_RAW="${RELEASE_GATE_CHECK_MODES:-$(dev_env_value RELEASE_GATE_CHECK_MODES)}"
	read -r -a MODES <<<"$MODES_RAW"
	((!FULL_CHECK || ${#MODES[@]})) || { echo "RELEASE_GATE_CHECK_MODES не задан (.dev.env): режимы проверки задаёт проект, например «-ThickClientOrdinaryApplication -Server -ExternalConnection»" >&2; exit 2; }
	for m in "${MODES[@]}"; do
		case "$m" in
			-ThinClient|-WebClient|-Server|-ExternalConnection|-ExternalConnectionServer|-ThickClientManagedApplication|-ThickClientServerManagedApplication|-ThickClientOrdinaryApplication|-ThickClientServerOrdinaryApplication|-MobileAppClient|-MobileAppServer) ;;
			*) echo "RELEASE_GATE_CHECK_MODES: «$m» — не режим проверки модулей" >&2; exit 2 ;;
		esac
	done
	BASELINE_DIR="${BASELINE_DIR_ARG:-$OUT/release-gate-baseline}"
	VERSION="$(xml_version <"$SRC/Configuration.xml")"

	if [[ -z "$BASE_REV" ]]; then
		((BASELINE_RUN)) && BASE_REV=HEAD || { echo "--base: базовый коммит «было» обязателен в режиме main-config" >&2; exit 2; }
	fi
	BASE_SHA="$(git rev-parse -q --verify "$BASE_REV^{commit}")" || { echo "--base $BASE_REV: нет такого коммита" >&2; exit 2; }
	[[ -z "$ACCEPTED" || -s "$ACCEPTED" ]] || { echo "--accepted: нет файла или он пуст: $ACCEPTED" >&2; exit 2; }

	CM=(/CheckModules "${MODES[@]}")
	CC=(/CheckConfig -ConfigLogIntegrity -IncorrectReferences "${MODES[@]}" -UnreferenceProcedures)
	CM_SHOWN="$(q "${CM[@]}")"; CM_SHOWN="${CM_SHOWN% }"
	CC_SHOWN="$(q "${CC[@]}")"; CC_SHOWN="${CC_SHOWN% }"
	DB=("$TOOLS/designer-batch.sh" --timeout "$TIMEOUT")
	# designer-batch отказывает в /CheckModules без -Extension, только если у проекта есть расширение.
	[[ -n "${EXT// /}" ]] && DB+=(--main-config)

	write_meta() {  # source, [imported cm], [imported cc]
		write_baseline_meta "$BASELINE_DIR" "$1" check-modules "$CM_SHOWN" check-config "$CC_SHOWN" "${@:2}"
	}

	# --- Импорт готовой базовой линии: без Конфигуратора и без отчёта гейта.
	if [[ -n "$IMPORT_CM" ]]; then
		for f in "$IMPORT_CM" "$IMPORT_CC"; do [[ -s "$f" ]] || { echo "Нет файла или он пуст: $f" >&2; exit 2; }; done
		mkdir -p "$BASELINE_DIR" || exit 2
		rm -f "$BASELINE_DIR"/*
		cp "$IMPORT_CM" "$BASELINE_DIR/check-modules.1cv8.log" && cp "$IMPORT_CC" "$BASELINE_DIR/check-config.1cv8.log" || exit 2
		write_meta imported "$IMPORT_CM" "$IMPORT_CC" || exit 2
		echo "Базовая линия импортирована в $BASELINE_DIR (база $BASE_SHA):"
		cat "$BASELINE_DIR/meta.json"
		exit 0
	fi

	step_clean_tree() {
		local dirty
		dirty="$(git status --porcelain --untracked-files=all)"
		if [[ -n "$dirty" ]]; then
			echo "Рабочее дерево не совпадает с коммитом $HEAD_SHA (незакоммиченное или неотслеживаемое):"
			echo "$dirty" | head -n 50
			return 1
		fi
		echo "Рабочее дерево совпадает с коммитом $HEAD_SHA"
	}

	if ((BASELINE_RUN)); then
		mkdir -p "$BASELINE_DIR" || exit 2
		rm -f "$BASELINE_DIR"/*
		REPORT_JSON="$BASELINE_DIR/baseline.json"
		REPORT_TXT="$BASELINE_DIR/baseline.txt"
		rm -f "$LOGS"/*.log "$LOGS"/*.result "$LOGS"/*.extra.json "$STEPS"
		: >"$STEPS"
		step_base_state() {
			if git diff --quiet "$BASE_SHA" HEAD -- "$SRC"; then
				echo "$SRC в HEAD совпадает с базой $BASE_SHA"
			else
				echo "$SRC в HEAD отличается от базы $BASE_SHA — базовая линия снимается до правок:"
				"${GIT[@]}" diff --stat "$BASE_SHA" HEAD -- "$SRC" | tail -n 20
				return 1
			fi
		}
		step_baseline_check() {  # имя, затем команда
			local name="$1" rc; shift
			"${DB[@]}" --out "$BASELINE_DIR/$name.1cv8.log" --result "$BASELINE_DIR/$name.result" -- "$@"
			rc=$?
			((rc == 0 || rc == 1)) || { echo "designer-batch.sh: код $rc — проверка не выполнена"; return 1; }
			[[ -s "$BASELINE_DIR/$name.1cv8.log" ]] || { echo "Лог /Out пуст"; return 1; }
			echo "Базовая линия $name: $(grep -c . "$BASELINE_DIR/$name.1cv8.log") строк /Out (замечания типовой — не провал)"
		}
		echo "release-gate --baseline: $BRANCH $HEAD_SHA, основная конфигурация $SRC, база $BASE_SHA"
		run_step clean-tree 0 "git status --porcelain --untracked-files=all" -- step_clean_tree
		run_step base-state 0 "git diff --quiet $BASE_SHA HEAD -- $SRC" -- step_base_state
		run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN" -- step_baseline_check check-modules "${CM[@]}"
		run_step check-config 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CC_SHOWN" -- step_baseline_check check-config "${CC[@]}"
		if ! grep -q '"status": "\(FAIL\|SKIPPED\)"' "$STEPS"; then write_meta gate || exit 2; fi
		export R_SRC="$SRC" R_VERSION="$VERSION" R_BASE_SHA="$BASE_SHA" R_MODES="$MODES_RAW" R_BASELINE_DIR="$BASELINE_DIR" R_REPO="$REPO" R_BASELINE_RUN=1
		return
	fi

	gate_reuse_init "$SRC"
	((REUSE)) || rm -f "$LOGS"/*.log "$LOGS"/*.result "$LOGS"/*.extra.json
	rm -f "$STEPS" "$REPORT_JSON" "$REPORT_TXT"
	: >"$STEPS"
	FILES=()
	if [[ -n "$FILES_ARG" ]]; then
		IFS=',' read -r -a parts <<<"$FILES_ARG"
		for p in "${parts[@]}"; do p="${p#"${p%%[![:space:]]*}"}"; p="${p%"${p##*[![:space:]]}"}"; [[ -n "$p" ]] && FILES+=("$p"); done
	fi
	if [[ -n "$FILES_FROM" ]]; then
		[[ -f "$FILES_FROM" ]] || { echo "--files-from: нет файла $FILES_FROM" >&2; exit 2; }
		while IFS= read -r p || [[ -n "$p" ]]; do
			p="${p%$'\r'}"; p="${p%%#*}"; p="${p#"${p%%[![:space:]]*}"}"; p="${p%"${p##*[![:space:]]}"}"
			[[ -n "$p" ]] && FILES+=("$p")
		done <"$FILES_FROM"
	fi
	# Без перечня файлов шаг diff-scope падал, а тяжёлые шаги (загрузка) пропускались как «упал быстрый шаг» —
	# со стороны это выглядело пройденной загрузкой (#170). Теперь это ошибка запуска.
	if ((${#FILES[@]} == 0)); then
		{
			echo "Режим main-config: не задан перечень файлов задачи (--files или --files-from)."
			echo "Без него гейт не запускается: разницу с базой не с чем сверить, загрузка и остальные шаги не выполнены."
			echo "Изменены к базе $BASE_SHA:"
			"${GIT[@]}" diff --name-only --no-renames "$BASE_SHA" HEAD | sed 's/^/  /' | head -n 50
		} >&2
		exit 2
	fi
	PATCH="${PATCH_GIVEN:-$OUT/change.patch}"
	PATCH_SHA=""
	CF="${CF_GIVEN:-$OUT/$(basename "$ROOT")-${HEAD_SHA:0:12}.cf}"
	CF_SHA=""

	step_base() {
		if [[ "$BASE_SHA" == "$HEAD_SHA" ]]; then
			echo "HEAD совпадает с базой $BASE_SHA: изменений нет"
			if [[ -n "$(git status --porcelain -- "$SRC")" ]]; then
				echo "В рабочем дереве есть правки $SRC: гейт сравнивает коммиты base..HEAD — закоммить правку локально в ветке agent/<id>."
				echo "В проекте с репозиторием-зеркалом (MIRROR_SRC_PATHS) коммит остаётся локальным, push не нужен (headless-agent.mdc п. 3.4)."
			fi
			return 1
		fi
		if ! git merge-base --is-ancestor "$BASE_SHA" HEAD; then echo "База $BASE_SHA — не предок HEAD $HEAD_SHA"; return 1; fi
		echo "База: $(git log -1 --format='%H %s' "$BASE_SHA")"
		echo "HEAD: $(git log -1 --format='%H %s' HEAD)"
	}
	step_diff_scope() {
		local f p ok extra=0 changed=()
		mapfile -t changed < <("${GIT[@]}" diff --name-only --no-renames "$BASE_SHA" HEAD)
		((${#changed[@]})) || { echo "Разницы с базой $BASE_SHA нет"; return 1; }
		echo "Файлы задачи: ${FILES[*]}"
		for f in "${changed[@]}"; do
			ok=0
			for p in "${FILES[@]}"; do
				# shellcheck disable=SC2053  # p — шаблон
				[[ "$f" == $p ]] && { ok=1; break; }
			done
			if ((ok)); then echo "  OK      $f"; else echo "  ЛИШНИЙ  $f"; extra=1; fi
		done
		((extra == 0)) || { echo "В разнице есть файлы вне задачи"; return 1; }
		echo "Разница $BASE_SHA..HEAD: ${#changed[@]} файл(ов), все из задачи"
	}
	step_patch() {
		local idx="$LOGS/patch.index"
		rm -f "$idx"
		if [[ -z "$PATCH_GIVEN" ]]; then
			git diff --binary "$BASE_SHA" HEAD -- "$SRC" >"$PATCH" || return 1
			echo "Патч: git diff --binary $BASE_SHA HEAD -- $SRC > $PATCH"
		fi
		[[ -s "$PATCH" ]] || { echo "Патч пуст или не найден: $PATCH"; return 1; }
		GIT_INDEX_FILE="$idx" git read-tree "$BASE_SHA" || return 1
		echo "+ git apply --check --cached $PATCH   (индекс базового коммита $BASE_SHA)"
		if ! GIT_INDEX_FILE="$idx" git apply --whitespace=nowarn --check --cached "$PATCH"; then
			echo "Патч не применяется к $BASE_SHA"; rm -f "$idx"; return 1
		fi
		GIT_INDEX_FILE="$idx" git apply --whitespace=nowarn --cached "$PATCH" || { rm -f "$idx"; return 1; }
		if GIT_INDEX_FILE="$idx" git diff --cached --quiet HEAD -- "$SRC"; then
			echo "После применения к $BASE_SHA каталог $SRC совпадает с HEAD"
			rm -f "$idx"
		else
			echo "Патч не воспроизводит HEAD — расхождения:"
			GIT_INDEX_FILE="$idx" "${GIT[@]}" diff --cached --stat HEAD -- "$SRC" | tail -n 20
			rm -f "$idx"; return 1
		fi
	}
	step_bsl_calls() { step_bsl_calls_delta "$SRC" "$BASE_SHA"; }
	step_check_vs_baseline() {  # имя, показанная команда, затем команда
		local name="$1" shown="$2" rc; shift 2
		local out="$LOGS/$name.1cv8.log" wrap="$LOGS/$name.wrapper.log"
		if [[ ! -f "$BASELINE_DIR/meta.json" || ! -f "$BASELINE_DIR/$name.1cv8.log" ]]; then
			echo "Нет базовой линии $BASELINE_DIR ($name): проверку не запускаю — сравнивать не с чем."
			echo "До правок: tools/release-gate.sh --full-check --baseline --base ${BASE_SHA:0:12} (или --import-baseline)"
			return 1
		fi
		"${DB[@]}" --out "$out" --result "$LOGS/$name.result" -- "$@" >"$wrap" 2>&1
		rc=$?
		cat "$wrap"
		echo "--- сравнение с базовой линией"
		python3 -I -c "$COMPARE_PY" "$name" "$rc" "$wrap" "$out" "$BASELINE_DIR" "$BASE_SHA" "$shown" "$ACCEPTED"
	}

	echo "release-gate$( ((QUICK)) && echo " --quick"): $BRANCH $HEAD_SHA, основная конфигурация $SRC (хранилище ${REPO:-—}), база $BASE_SHA"
	run_step clean-tree 0 "git status --porcelain --untracked-files=all" -- step_clean_tree
	run_step base 0 "git merge-base --is-ancestor $BASE_SHA HEAD" -- step_base
	run_step conflict-markers 0 "git grep -I -n -E '^(<<<<<<<|>>>>>>>)( |$)|^=======$' HEAD" -- step_conflict_markers
	run_step diff-scope 0 "git diff --name-only $BASE_SHA HEAD ⊆ ${FILES[*]:-<не задано>}" -- step_diff_scope
	run_step patch 0 "git apply --check --cached $PATCH на индексе $BASE_SHA; результат = HEAD:$SRC" -- step_patch
	[[ -s "$PATCH" ]] && PATCH_SHA="$(sha256sum "$PATCH" | cut -d' ' -f1)"
	run_step check-bsl-calls 0 "python3 -I tools/check-bsl-calls.py $SRC — новые находки к $BASE_SHA" -- step_bsl_calls
	run_step bin-files 0 "git diff --name-only --diff-filter=AM $BASE_SHA HEAD -- $SRC | Ext/(Form|Interface).bin ⊆ --bin-exported" -- step_bin_files "$SRC" "$BASE_SHA"
	run_step check-1c-standards 0 "python3 -I tools/check-1c-standards.py $SRC --base $BASE_SHA" -- step_standards "$SRC" "$BASE_SHA"

	if ((LOAD)); then
		# Полная загрузка в базу, подключённую к хранилищу, платформой запрещена («текущая конфигурация
		# помещена в хранилище»), а vrunner cf load не передаёт параметры хранилища. Поэтому — загрузка
		# по списку: изменённые файлы base..HEAD и XML-описание ближайшего объекта (формы, макета), с параметрами
		# хранилища. XML владельцев выше по пути не добавляются: они требуют захвата всего объекта (tools/lib/load-list.sh).
		LOAD_LIST="$LOGS/load-list.txt"
		LOAD_LIST_EXT="$LOGS/load-list-ext.txt"
		# shellcheck source=lib/load-list.sh
		source "$TOOLS/lib/load-list.sh"
		# Платформа 8.3.14 и ниже путь внутри формы в -listFile не принимает («Неизвестный объект метаданных …
		# Form.<Имя>.Ext»): форма грузится целиком, остальные файлы Ext/ — вторым запуском (#156). Версия — из пути
		# платформы (она и запускается), затем PLATFORM_VERSION, затем VRUNNER_V8VERSION; не определилась — прежний
		# порядок. RELEASE_GATE_LOAD_FORMS_WHOLE=1|0 задаёт порядок явно.
		PLATFORM_VER=""
		for v in "${DESIGNER_PLATFORM_PATH:-}" "${PLATFORM_PATH:-$(dev_env_value PLATFORM_PATH)}" \
			"${PLATFORM_VERSION:-$(dev_env_value PLATFORM_VERSION)}" "${VRUNNER_V8VERSION:-}"; do
			PLATFORM_VER="$(grep -oE '[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?' <<<"$v" | tail -n1 || true)"
			[[ -z "$PLATFORM_VER" ]] || break
		done
		FORMS_WHOLE=0
		case "${RELEASE_GATE_LOAD_FORMS_WHOLE:-$(dev_env_value RELEASE_GATE_LOAD_FORMS_WHOLE)}" in
			1) FORMS_WHOLE=1 ;;
			0) ;;
			"") platform_loads_forms_whole "$PLATFORM_VER" && FORMS_WHOLE=1 ;;
			*) echo "RELEASE_GATE_LOAD_FORMS_WHOLE: 1 или 0" >&2; exit 2 ;;
		esac
		step_load_cf() {
			local f deleted dirty n list rc=0
			local -a lists=()
			deleted="$("${GIT[@]}" diff --name-only --diff-filter=D "$BASE_SHA" HEAD -- "$SRC")"
			if [[ -n "$deleted" ]]; then
				echo "Удалённые файлы загрузкой по списку не переносятся — загрузите базу из хранилища иначе:"
				echo "$deleted"
				return 1
			fi
			# Грузится закоммиченное состояние: список строится по base..HEAD, а файлы читаются из рабочего каталога.
			dirty="$("${GIT[@]}" status --porcelain --untracked-files=all -- "$SRC")"
			if [[ -n "$dirty" ]]; then
				echo "В $SRC есть незакоммиченные правки — загрузка идёт только с закоммиченной головы $HEAD_SHA:"
				echo "$dirty" | head -n 50
				return 1
			fi
			rm -f "$LOAD_LIST" "$LOAD_LIST_EXT"
			changed_rel() {
				while IFS= read -r f; do
					printf '%s\n' "${f#"$SRC"/}"
				done < <("${GIT[@]}" diff --name-only --no-renames "$BASE_SHA" HEAD -- "$SRC")
				if ((LOAD_ROOT)); then echo "Configuration.xml"; fi
			}
			echo "Платформа: ${PLATFORM_VER:-не определена}; порядок загрузки: $( ((FORMS_WHOLE)) && echo "формы целиком, файлы Ext/ вторым запуском (8.3.14 и ниже)" || echo "файлы и XML ближайшего объекта одним списком")"
			if ((FORMS_WHOLE)); then
				changed_rel | main_config_load_lists_forms_whole "$LOAD_LIST" "$LOAD_LIST_EXT"
				[[ -s "$LOAD_LIST" ]] && lists+=("$LOAD_LIST")
				[[ -s "$LOAD_LIST_EXT" ]] && lists+=("$LOAD_LIST_EXT")
			else
				changed_rel | main_config_load_list "$SRC" >"$LOAD_LIST"
				[[ -s "$LOAD_LIST" ]] && lists+=("$LOAD_LIST")
			fi
			PLATFORM_VER="$PLATFORM_VER" FORMS_WHOLE="$FORMS_WHOLE" LOAD_ROOT="$LOAD_ROOT" python3 -I - "$LOGS/load.extra.json" "$ROOT" "${lists[@]+"${lists[@]}"}" <<'PY'
import json, os, sys
e = os.environ
out, root, lists = sys.argv[1], sys.argv[2], sys.argv[3:]
json.dump({"platform_version": e["PLATFORM_VER"], "forms_whole": e["FORMS_WHOLE"] == "1", "load_root": e["LOAD_ROOT"] == "1",
           "load_lists": [{"file": os.path.relpath(p, root),
                           "items": [l for l in open(p, encoding="utf-8").read().splitlines() if l]} for p in lists]},
          open(out, "w", encoding="utf-8"), ensure_ascii=False)
PY
			((${#lists[@]})) || { echo "Нечего загружать: разницы в $SRC нет"; return 1; }
			n=0
			for list in "${lists[@]}"; do
				n=$((n + 1))
				echo "Список загрузки $n из ${#lists[@]} ($list):"; sed 's/^/  /' "$list"
				"${DB[@]}" --load --repository --out "$LOGS/load-$n.1cv8.log" --result "$LOGS/load-$n.result" -- \
					/LoadConfigFromFiles "$ROOT/$SRC" -listFile "$list" || rc=$?
				((rc == 0)) || { echo "Загрузка списка $n не прошла (код $rc): $LOGS/load-$n.1cv8.log"; return 1; }
			done
			xvfb-run -a vrunner infobase update
		}
		LOAD_SHOWN="tools/designer-batch.sh --load --repository -- /LoadConfigFromFiles $SRC -listFile $LOGS_REL/load-list.txt"
		((FORMS_WHOLE)) && LOAD_SHOWN+=" && … -listFile $LOGS_REL/load-list-ext.txt"
		run_step load 1 "$LOAD_SHOWN && xvfb-run -a vrunner infobase update" -- step_load_cf
	fi
	if ((FULL_CHECK)); then
		run_step check-modules 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CM_SHOWN; новые к базовой линии" -- \
			step_check_vs_baseline check-modules "$CM_SHOWN" "${CM[@]}"
		run_step check-config 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $CC_SHOWN; новые к базовой линии" -- \
			step_check_vs_baseline check-config "$CC_SHOWN" "${CC[@]}"
	elif ((QUICK)); then
		echo "Промежуточный прогон: полная проверка типовой (check-modules, check-config) и сборка .cf не выполняются"
		export R_NOT_RUN="check-modules,check-config,build-cf,sha256,thick-client:*"
	else
		echo "Полная проверка типовой (check-modules, check-config) выключена; включается --full-check"
	fi

	if ((BUILD_CF)); then
		if [[ -n "$CF_GIVEN" ]]; then
			run_step build-cf 1 "готовый файл --cf $CF" -- test -s "$CF"
		else
			((REUSE && REUSE_BUILD)) || rm -f "$CF"
			DC=(/DumpCfg "$CF")
			run_step build-cf 1 "tools/designer-batch.sh --timeout $TIMEOUT -- $(q "${DC[@]}")" -- \
				"${DB[@]}" --out "$LOGS/build-cf.1cv8.log" --result "$LOGS/build-cf.result" -- "${DC[@]}"
		fi
		run_step sha256 1 "sha256sum $CF" -- sha256sum "$CF"
		[[ -s "$CF" ]] && CF_SHA="$(sha256sum "$CF" | cut -d' ' -f1)"
	fi

	((QUICK)) || run_thick_client_steps

	export R_SRC="$SRC" R_VERSION="$VERSION" R_BASE_SHA="$BASE_SHA" R_MODES="$MODES_RAW" R_BASELINE_DIR="$BASELINE_DIR" \
		R_REPO="$REPO" R_FILES="$(printf '%s\n' "${FILES[@]}")" R_PATCH="$PATCH" R_PATCH_SHA="$PATCH_SHA" \
		R_CF="$( ((BUILD_CF)) && echo "$CF")" R_CF_SHA="$CF_SHA" R_BASELINE_RUN=0 R_FULL_CHECK="$FULL_CHECK" \
		R_ACCEPTED="$ACCEPTED" R_ACCEPTED_SHA="$( [[ -n "$ACCEPTED" ]] && sha256sum "$ACCEPTED" | cut -d' ' -f1)"
}

if [[ "$MODE" == extension ]]; then run_extension; else run_main_config; fi

[[ -n "$PRODUCT_DIR" ]] || { PRODUCT_DIR="${EXT_DIR:-${SRC:-}}"; PRODUCT_TREE="$(git rev-parse -q --verify "HEAD:$PRODUCT_DIR" 2>/dev/null || true)"; }
export R_PRODUCT_DIR="$PRODUCT_DIR" R_PRODUCT_TREE="$PRODUCT_TREE"
export R_DELTA_JSON="$( ((DELTA)) && echo "$DELTA_JSON")"
export R_TIMEOUT="$TIMEOUT" R_TIMEOUT_SOURCE="$TIMEOUT_SOURCE" R_BIN_EXPORTED="$BIN_EXPORTED" \
	R_BIN_EXPORTED_SHA="$( [[ -n "$BIN_EXPORTED" ]] && sha256sum "$BIN_EXPORTED" | cut -d' ' -f1)"
GATE_VERSION="$GATE_VERSION" MODE="$MODE" HEAD_SHA="$HEAD_SHA" BRANCH="$BRANCH" LOAD="$LOAD" STARTED="$STARTED" QUICK="$QUICK" \
python3 -I - "$STEPS" "$REPORT_JSON" "$REPORT_TXT" <<'PY'
import datetime, json, os, sys
e = os.environ
g = lambda k: e.get(k, "")
steps = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
# Шаг, пропущенный по правилу гейта (skip_ok: расширение не менялось), итог не валит, но и пройденным не считается.
result = ("PASS" if any(s["status"] == "PASS" for s in steps)
          and all(s["status"] == "PASS" or s.get("skip_ok") for s in steps) else "FAIL")
quick = e["QUICK"] == "1"
report = {
    "gate_version": int(e["GATE_VERSION"]),
    "mode": e["MODE"],
    "result": result,
    "sha_head": e["HEAD_SHA"],
    "branch": e["BRANCH"],
    "product_dir": g("R_PRODUCT_DIR"),
    "product_tree": g("R_PRODUCT_TREE"),
    "reused_from": None,
    "delta": None,
    "quick": quick,
    "quick_check_modes": g("R_QUICK_MODES"),
    "not_run": [n for n in g("R_NOT_RUN").split(",") if n] if quick else [],
    "skip_unchanged_extension": g("R_SKIP_UNCHANGED") == "1",
    "skipped_steps": [{"name": s["name"], "reason": s.get("skip_reason", "")} for s in steps if s.get("skip_ok")],
    "extension": g("R_EXT"),
    "version": g("R_VERSION"),
    "main_ref": g("R_MAIN_REF"),
    "main_sha": g("R_MAIN_SHA"),
    "last_release_tag": g("R_RELEASE_TAG"),
    "last_release_version": g("R_RELEASE_VERSION"),
    "loaded_by_gate": e["LOAD"] == "1",
    "ib_user_source": g("GATE_DBUSER_SOURCE"),
    "cfe_path": g("R_CFE"),
    "cfe_sha256": g("R_CFE_SHA"),
    "demo_bases": [b.strip() for b in g("R_DEMO_BASES").split(",") if b.strip()],
    "thick_client_scenarios": [p for p in g("R_THICK_SCENARIOS").splitlines() if p],
    "accepted_findings": g("R_ACCEPTED"),
    "accepted_findings_sha256": g("R_ACCEPTED_SHA"),
    "timeout_s": int(g("R_TIMEOUT") or 0),
    "timeout_source": g("R_TIMEOUT_SOURCE"),
    "bin_exported": g("R_BIN_EXPORTED"),
    "bin_exported_sha256": g("R_BIN_EXPORTED_SHA"),
}
if e["MODE"] == "main-config":
    meta_path = os.path.join(g("R_BASELINE_DIR"), "meta.json")
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else None
    # Без --full-check базовая линия не участвует ни в одном шаге: не показываем чужую (например,
    # оставшуюся в out/ базового клона от прошлой задачи), иначе отчёт ссылается на неё как на свою.
    if g("R_FULL_CHECK") != "1" and g("R_BASELINE_RUN") != "1":
        meta = None
    report.update({
        "baseline_run": g("R_BASELINE_RUN") == "1",
        "config_dir": g("R_SRC"),
        "repository": g("R_REPO"),
        "base_sha": g("R_BASE_SHA"),
        "check_modes": g("R_MODES"),
        "baseline_dir": g("R_BASELINE_DIR"),
        "baseline": meta,
        "files_scope": [f for f in g("R_FILES").splitlines() if f],
        "patch_path": g("R_PATCH"),
        "patch_sha256": g("R_PATCH_SHA"),
        "cf_path": g("R_CF"),
        "cf_sha256": g("R_CF_SHA"),
        "full_check": g("R_FULL_CHECK") == "1",
        "accepted_findings": g("R_ACCEPTED"),
        "accepted_findings_sha256": g("R_ACCEPTED_SHA"),
    })
elif g("R_EXT_BASELINE") == "1":
    meta_path = os.path.join(g("R_BASELINE_DIR"), "meta.json")
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else None
    report.update({
        "baseline_run": g("R_BASELINE_RUN") == "1",
        "repository": g("R_REPO"),
        "base_sha": g("R_BASE_SHA"),
        "baseline_dir": g("R_BASELINE_DIR"),
        "baseline": meta,
    })
# Гейт по изменению (#198): что менялось после последнего полного гейта и какой состав режимов из этого следует.
if g("R_DELTA_JSON") and os.path.exists(g("R_DELTA_JSON")):
    report["delta"] = json.load(open(g("R_DELTA_JSON"), encoding="utf-8"))
delta = report["delta"] or {}
reused = [s for s in steps if s.get("reused")]
if reused:
    report["reused_from"] = {"sha_head": reused[0].get("reused_from_sha"),
                             "finished_at": reused[0].get("reused_from_finished_at"),
                             "steps": [s["name"] for s in reused]}
report.update({
    "started_at": e["STARTED"],
    "finished_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "steps": steps,
})
with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)
with open(sys.argv[3], "w", encoding="utf-8") as f:
    title = ("release-gate --baseline" if report.get("baseline_run") else "release-gate --quick" if quick
             else "release-gate --delta" if delta.get("reduced") else "release-gate")
    f.write(f"{title}: {result}\n")
    if delta.get("reduced"):
        fg = delta["full_gate"]
        f.write("ПРОГОН ПО ИЗМЕНЕНИЮ: /CheckModules повторён не во всех режимах. Для релиза не принимается — перед релизом "
                "нужен полный гейт на итоговой голове (tools/release-gate.sh --verify-report --release)\n")
        f.write(f"Полный гейт: {fg.get('sha_head')} ({fg.get('finished_at')}), дерево {fg.get('product_tree')}\n")
        f.write(f"Режимы /CheckModules: {delta['check_modes']} из {delta['full_check_modes']}\n")
        f.write(f"Причина: {delta['reason']}\n")
        f.write("Изменено после полного гейта:\n")
        f.write("".join(f"  {c['status']} {c['path']} — {c['kind']}\n" for c in delta["changed"]))
    elif delta:
        f.write(f"Запрошен прогон по изменению (--delta), выполнен полный гейт: {delta['reason']}\n")
    if quick:
        f.write("ПРОМЕЖУТОЧНЫЙ ПРОГОН: для сдачи в review, слияния и релиза не принимается — перед сдачей нужен полный гейт "
                "без --quick на итоговой голове (tools/release-gate.sh --verify-report сверяет его отчёт)\n")
        f.write(f"Не выполнялись: {', '.join(report['not_run']) or '—'}\n")
        if report["quick_check_modes"]:
            f.write(f"Режимы /CheckModules: {report['quick_check_modes']} (сокращённый состав, RELEASE_GATE_QUICK_CHECK_MODES)\n")
    f.write(f"SHA HEAD: {report['sha_head']} ({report['branch']})\n")
    f.write(f"Каталог продукта: {report['product_dir'] or '—'}, дерево {report['product_tree'] or '—'}\n")
    if report["reused_from"]:
        rf = report["reused_from"]
        f.write(f"Каталог продукта не менялся с прогона на {rf['sha_head']} ({rf['finished_at']}): "
                f"из него взяты шаги {', '.join(rf['steps'])}; остальные выполнены на этой голове (--force — выполнить все)\n")
    if e["MODE"] == "extension":
        f.write(f"Расширение: {report['extension']} {report['version']}; последний релиз: {report['last_release_tag'] or '—'}\n")
        if "base_sha" in report:
            f.write(f"База: {report['base_sha']}; хранилище: {report['repository'] or '—'}\n")
            meta = report["baseline"]
            if not meta:
                f.write("Базовая линия: нет" + (" — замечания сверены с --accepted\n" if report["accepted_findings"] else "\n"))
            elif meta.get("source") == "imported":
                f.write(f"Базовая линия: импортирована {meta['created_at']} из {', '.join(meta['imported_from'].values())} — командные строки не проверены гейтом\n")
            else:
                f.write(f"Базовая линия: снята гейтом {meta['created_at']} на {meta['sha_head']}\n")
            if report["accepted_findings"]:
                f.write(f"Принятые замечания: {report['accepted_findings']} (sha256 {report['accepted_findings_sha256']})\n")
    else:
        f.write(f"Основная конфигурация: {report['config_dir']} {report['version']}; хранилище: {report['repository'] or '—'}\n")
        f.write(f"База: {report['base_sha']}; режимы проверки: {report['check_modes']}\n")
        meta = report["baseline"]
        if not meta:
            f.write("Базовая линия: нет\n" if report.get("full_check") else "Базовая линия: не используется (без --full-check)\n")
        elif meta.get("source") == "imported":
            f.write(f"Базовая линия: импортирована {meta['created_at']} из {', '.join(meta['imported_from'].values())} — командные строки не проверены гейтом\n")
        else:
            f.write(f"Базовая линия: снята гейтом {meta['created_at']} на {meta['sha_head']}\n")
    f.write(f"Загрузка гейтом: {'да' if report['loaded_by_gate'] else 'нет — проверена уже загруженная база'}\n")
    f.write(f"Предел запуска Конфигуратора: {report['timeout_s']} с ({report['timeout_source']})\n")
    if report["bin_exported"]:
        f.write(f"Выгруженные из базы .bin: {report['bin_exported']} (sha256 {report['bin_exported_sha256']})\n")
    if e["MODE"] == "extension" and quick:
        f.write("Сборка: не выполнялась (промежуточный прогон)\n\n")
    elif e["MODE"] == "extension" and not report.get("baseline_run"):
        f.write(f"Сборка: {report['cfe_path']}\nsha256: {report['cfe_sha256'] or '—'}\n\n")
    elif e["MODE"] == "extension":
        f.write("\n")
    elif not report.get("baseline_run"):
        f.write(f"Файлы задачи: {', '.join(report['files_scope']) or '—'}\n")
        f.write(f"Полная проверка типовой: {'да' if report.get('full_check') else 'нет (включается --full-check)'}\n")
        if report["accepted_findings"]:
            f.write(f"Принятые замечания: {report['accepted_findings']} (sha256 {report['accepted_findings_sha256']})\n")
        f.write(f"Патч: {report['patch_path']}\nsha256 патча: {report['patch_sha256'] or '—'}\n")
        f.write(f"Сборка: {report['cf_path'] or '— (до помещения в хранилище; --build-cf после фиксации)'}\nsha256: {report['cf_sha256'] or '—'}\n\n")
    else:
        f.write("\n")
    for s in steps:
        f.write(f"[{s['status']}] {s['name']} rc={s['rc']} {s['duration_s']}s"
                + (f" — из прогона на {s.get('reused_from_sha')}" if s.get("reused") else "")
                + (f" — пропущен: {s.get('skip_reason')}" if s.get("skip_ok") else "") + f"\n  $ {s['command']}\n")
        if s["name"].startswith("thick-client:"):
            f.write(f"  отчёт: {s.get('thick_client_report') or '—'}\n")
            f.write(f"  verdict: {s.get('thick_client_verdict') or '—'}\n")
            f.write(f"  sha256: {s.get('thick_client_report_sha256') or '—'}\n")
        if s.get("timeout_exceeded_s"):
            f.write(f"  превышен предел {s['timeout_exceeded_s']} с: шаг снят по тайм-ауту, результата нет"
                    " (предел — --timeout или RELEASE_GATE_TIMEOUT)\n")
        if s["status"] != "PASS" and not s.get("skip_ok"):
            f.write("".join(f"  | {l}\n" for l in s["tail"][-15:]))
PY
echo
cat "$REPORT_TXT"
echo "Отчёт: ${REPORT_JSON#"$ROOT/"}, ${REPORT_TXT#"$ROOT/"}"
head -n1 "$REPORT_TXT" | grep -q 'PASS$' || exit 1
