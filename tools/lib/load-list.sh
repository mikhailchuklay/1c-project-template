#!/usr/bin/env bash
# Список адресной загрузки основной конфигурации (release-gate.sh main-config, шаг load).
#
# Подключение: source "<tools>/lib/load-list.sh"; затем
#   main_config_load_list <каталог исходников>  < изменённые файлы (пути относительно каталога, по строке)
# Печатает список для /LoadConfigFromFiles -listFile: сами файлы и XML-описание БЛИЖАЙШЕГО объекта для файлов
# внутри «Ext/» — сортировано, без повторов.
#
# Почему ближайшего, а не всех по пути: XML владельца верхнего уровня требует его захвата в хранилище. Правка формы
# ExchangePlans/П/Forms/Ф/Ext/Form.bin грузится с Forms/Ф.xml; ExchangePlans/П.xml в списке давал отказ
# «объект метаданных ExchangePlan.П не захвачен в хранилище», хотя захвачена форма (HIMTRUST-1086, 22.12.2026).
# Так же устроена загрузка расширения в хранилище (MVKT-7298). Модуль объекта Documents/Д/Ext/ObjectModule.bsl —
# по-прежнему с Documents/Д.xml: это ближайший объект.
# Изменённое XML-описание объекта (вне «Ext/») грузится само, без XML владельцев.
# Библиотека не меняет set -e/-u вызывающего скрипта и не экспортирует переменных.

main_config_load_list() {
	local src="$1" rel prefix
	while IFS= read -r rel || [[ -n "$rel" ]]; do
		rel="${rel%$'\r'}"
		[[ -n "$rel" ]] || continue
		printf '%s\n' "$rel"
		[[ "/$rel" == */Ext/* ]] || continue
		prefix="${rel%/*}"
		while [[ "$prefix" == */* ]]; do
			if [[ -f "$src/$prefix.xml" ]]; then
				printf '%s\n' "$prefix.xml"
				break
			fi
			prefix="${prefix%/*}"
		done
		# Объект верхнего уровня без вложенности (Ext/… в корне выгрузки — модули приложения) XML не получает.
	done | LC_ALL=C sort -u
}
