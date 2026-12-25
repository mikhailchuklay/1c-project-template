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
# Платформа 8.3.14 и ниже — другой порядок: main_config_load_lists_forms_whole (ниже).
# Библиотека не меняет set -e/-u вызывающего скрипта и не экспортирует переменных.

main_config_load_list() {
	local src="$1" rel prefix
	while IFS= read -r rel || [[ -n "$rel" ]]; do
		rel="${rel%$'\r'}"
		[[ -n "$rel" ]] || continue
		printf '%s\n' "$rel"
		# Описания объектов лежат вне «Ext/»: ближайший объект — путь до «/Ext/». Внутри «Ext/» свои XML
		# (тело управляемой формы Ext/Form.xml, макет Ext/Template.xml) описаниями объектов не являются.
		# Модули корня выгрузки (Ext/… без объекта) XML не получают.
		[[ "$rel" == */Ext/* ]] || continue
		prefix="${rel%%/Ext/*}"
		[[ -f "$src/$prefix.xml" ]] && printf '%s\n' "$prefix.xml"
	done | LC_ALL=C sort -u
}

# --- Платформа 8.3.14 и ниже: форма целиком, файлы «Ext/» объектов вторым списком (#156) ---
#
# Платформа 8.3.14 не принимает в -listFile пути внутри формы: Forms/<Имя>/Ext/Form/Module.bsl и (при первом
# появлении формы) Forms/<Имя>/Ext/Form.xml отвечают «Неизвестный объект метаданных … Form.<Имя>.Ext».
# Поэтому форма (и общая форма) подаётся целиком своим XML-описанием, а остальные файлы «Ext/» (модули объектов,
# макеты, права ролей, состав плана обмена) грузятся вторым запуском, после описаний объектов.
# Проверено на 8.3.14 (25.12.2026): регистр, отчёт с формой, общая форма с модулем, роль, план обмена с составом,
# общая команда.

# platform_loads_forms_whole <версия платформы> — код 0, если версия 8.3.14 или ниже; 1 — выше или не разобрана.
platform_loads_forms_whole() {
	[[ "$1" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+) ]] || return 1
	local a=$((10#${BASH_REMATCH[1]})) b=$((10#${BASH_REMATCH[2]})) c=$((10#${BASH_REMATCH[3]}))
	((a < 8 || (a == 8 && (b < 3 || (b == 3 && c <= 14)))))
}

# main_config_load_lists_forms_whole <файл списка 1> <файл списка 2>  < изменённые файлы (как у main_config_load_list)
# Список 1 — описания объектов и формы целиком; список 2 — файлы «Ext/» вне форм. Оба сортированы, без повторов;
# пустой список — пустой файл (запуск для него не нужен).
main_config_load_lists_forms_whole() {
	local objects="$1" ext="$2" rel
	: >"$objects"; : >"$ext"
	while IFS= read -r rel || [[ -n "$rel" ]]; do
		rel="${rel%$'\r'}"
		[[ -n "$rel" ]] || continue
		if [[ "$rel" =~ ^(.*/Forms/[^/]+|CommonForms/[^/]+)/Ext/ ]]; then
			printf '%s\n' "${BASH_REMATCH[1]}.xml" >>"$objects"
		elif [[ "$rel" == */Ext/* || "$rel" == Ext/* ]]; then
			printf '%s\n' "$rel" >>"$ext"
		else
			printf '%s\n' "$rel" >>"$objects"
		fi
	done
	LC_ALL=C sort -u -o "$objects" "$objects"
	LC_ALL=C sort -u -o "$ext" "$ext"
}
