// Состояние поддержки файла выгрузки (Ext/ParentConfigurations.bin), формат Конфигуратора.
// Перенос hooks/support-guard.mjs и hooks/common/support-state.mjs из Nikolay-Shirokov/cc-1c-skills (MIT)
// через comol/ai_rules_1c (support-guard.mjs), см. NOTICE.md. То же решение, что Assert-EditAllowed
// в инструментах 1c-metadata-manage, с одним отличием: неразобранный файл состояния — предупреждение,
// а не отказ. Выгрузки EDT не проверяются.
import { closeSync, existsSync, openSync, readFileSync, readSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';

// Каталоги и файлы самой выгрузки; заметки рядом с ней не проверяются.
const DUMP = new Set(('Configuration.xml ConfigDumpInfo.xml Ext Languages Subsystems StyleItems Styles CommonPictures '
  + 'SessionParameters Roles CommonTemplates FilterCriteria CommonModules CommonAttributes ExchangePlans XDTOPackages '
  + 'WebServices HTTPServices WSReferences EventSubscriptions ScheduledJobs SettingsStorages FunctionalOptions '
  + 'FunctionalOptionsParameters DefinedTypes Bots PaletteColors CommonCommands CommandGroups Constants CommonForms '
  + 'Catalogs Documents DocumentNumerators Sequences DocumentJournals Enums Reports DataProcessors InformationRegisters '
  + 'AccumulationRegisters ChartsOfCharacteristicTypes ChartsOfAccounts AccountingRegisters ChartsOfCalculationTypes '
  + 'CalculationRegisters BusinessProcesses Tasks ExternalDataSources IntegrationServices').split(' '));

// Первый вложенный элемент корня XML: { name, uuid }. Не XML или нет файла — null.
function rootObject(path) {
  let text;
  try {
    if (!statSync(path).isFile()) return null;
    const fd = openSync(path, 'r');
    try {
      const buffer = Buffer.alloc(65536);
      text = buffer.subarray(0, readSync(fd, buffer, 0, buffer.length, 0)).toString('utf8').replace(/^\uFEFF/, '');
    } finally { closeSync(fd); }
  } catch { return null; }
  if (!/^\s*</.test(text)) return null;
  text = text.replace(/<\?[\s\S]*?\?>|<!--[\s\S]*?-->/g, '');
  const m = /^\s*<[\w.:-]+(?:\s[^>]*)?(?<!\/)>\s*<(?:[\w.-]+:)?([\w.-]+)((?:\s[^>]*)?)>/.exec(text);
  return m && { name: m[1], uuid: /\suuid\s*=\s*["']([^"']+)["']/.exec(m[2])?.[1].toLowerCase() ?? null };
}
const isExternal = object => object?.name === 'ExternalDataProcessor' || object?.name === 'ExternalReport';

// { status: 'free' | 'locked' | 'unknown', reason }
export function supportState(file) {
  const free = { status: 'free', reason: '' };
  let object = rootObject(file);
  if (isExternal(object)) return free;
  let uuid = object?.uuid ?? null, root = null;
  for (let dir = dirname(file), i = 0; i < 12; i++) {
    object = rootObject(dir + '.xml');
    if (isExternal(object)) return free;
    uuid ??= object?.uuid ?? null;
    if (!root && (existsSync(join(dir, 'Configuration.xml')) || existsSync(join(dir, 'Ext', 'ParentConfigurations.bin')))) root = dir;
    if (root || dirname(dir) === dir) break;
    dir = dirname(dir);
  }
  if (!root || !DUMP.has(relative(root, file).split(/[\\/]/)[0])) return free;
  const state = join(root, 'Ext', 'ParentConfigurations.bin');
  if (!existsSync(state)) return free; // расширение или конфигурация без поддержки
  uuid ??= rootObject(join(root, 'Configuration.xml'))?.uuid ?? null; // новый объект — по корню конфигурации

  let bytes = null;
  try { bytes = readFileSync(state); } catch { /* нечитаемый файл — состояние неизвестно */ }
  if (bytes && bytes.length <= 32) return free; // поддержка снята полностью
  const text = bytes ? bytes.toString('utf8').replace(/^\uFEFF/, '') : '';
  const header = /^\{6,(\d+),(\d+),/.exec(text);
  if (!header) return { status: 'unknown', reason: `Не удалось разобрать состояние поддержки (${state}): объект может быть на замке` };
  if (Number(header[2]) === 0) return free;
  if (Number(header[1]) === 1) return { status: 'locked', reason: 'Конфигурация на поддержке, возможность изменения выключена' };
  if (uuid && /^[\da-f-]+$/.test(uuid) && new RegExp('0,0,' + uuid).test(text)) {
    return { status: 'locked', reason: 'Объект на замке поддержки поставщика: прямая правка сломает обновления' };
  }
  return free;
}
