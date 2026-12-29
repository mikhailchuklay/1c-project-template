// Хуки Cursor шаблона 1c-project-template. Точка входа, вызывается из .cursor/hooks.json:
//   shell       (beforeShellExecution) — опасные команды;        ключ DANGEROUS_COMMANDS_HOOK=on
//   before-edit (preToolUse)           — объект на поддержке;    ключ SUPPORT_GUARD_HOOK=on
//   after-edit  (postToolUse)          — подсказки по коду BSL;  ключ CODE_HINTS_HOOK=on
// Ключи — в .dev.env в корне проекта. Без ключа хук молчит.
//
// Хук не должен мешать работе из-за собственной неисправности: любая ошибка — тихий выход с кодом 0.
// Нет мнения — нет вывода: пустой ответ с кодом 0 Cursor пропускает, а явное "allow" мы не выдаём,
// чтобы не подменять собственный запрос подтверждения Cursor.
// Происхождение кода и лицензии — NOTICE.md.
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkCommand } from './commands.mjs';
import { codeHints } from './code-hints.mjs';
import { supportState } from './support.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

// Первая строка КЛЮЧ=значение; файл не исполняется. Нет файла или ключа — ''.
function devEnv(name) {
  let text;
  try { text = readFileSync(resolve(ROOT, '.dev.env'), 'utf8'); } catch { return ''; }
  for (const line of text.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const m = /^\s*([A-Za-z_]\w*)\s*=\s*(.*?)\s*$/.exec(line);
    if (m && m[1] === name) return m[2].replace(/^(["'])(.*)\1$/, '$2').trim().toLowerCase();
  }
  return '';
}
const enabled = name => devEnv(name) === 'on';

// Состав tool_input у инструментов правки документация Cursor не описывает: берём известные имена полей,
// незнакомый вид — нет путей, хук молчит.
function editedFiles(input) {
  let args = input.tool_input ?? {};
  if (typeof args === 'string') {
    try { args = JSON.parse(args); } catch { args = { patch: args }; }
  }
  const base = input.cwd || ROOT;
  const path = args.file_path ?? args.path ?? args.filePath;
  if (typeof path === 'string' && path) {
    const edits = Array.isArray(args.edits) ? args.edits : typeof args.new_string === 'string' ? [args] : null;
    return [{ file: resolve(base, path), edits }];
  }
  const patch = args.patch ?? args.input;
  if (typeof patch !== 'string') return [];
  return [...patch.matchAll(/^\*\*\* (?:Add|Update) File: (.+?)\s*$/gm)]
    .map(m => ({ file: resolve(base, m[1]), edits: null }));
}

function supportText(state, file) {
  return `[support-guard] ${state.reason}. Файл: ${file}. Обычный путь — доработка в расширении. `
    + 'Снимать объект с замка (support-edit) — только по решению пользователя; не записывайте файл в обход через shell.';
}

function shell(input) {
  if (!enabled('DANGEROUS_COMMANDS_HOOK')) return null;
  const found = checkCommand(String(input.command ?? ''));
  if (!found) return null;
  const text = `[1c-safety] ${found.reason}`;
  return { permission: found.decision, user_message: text, agent_message: `${text} Не обходите проверку другой записью команды.` };
}

function beforeEdit(input) {
  if (!enabled('SUPPORT_GUARD_HOOK') || ['warn', 'off'].includes(devEnv('SUPPORT_GUARD'))) return null;
  for (const { file } of editedFiles(input)) {
    const state = supportState(file);
    if (state.status !== 'locked') continue;
    const text = supportText(state, file);
    return { permission: 'deny', user_message: text, agent_message: text };
  }
  return null;
}

function afterEdit(input) {
  const notes = [];
  // Предупреждения идут отсюда: в preToolUse сообщение видно только при отказе.
  const guard = enabled('SUPPORT_GUARD_HOOK') ? devEnv('SUPPORT_GUARD') || 'deny' : 'off';
  const hints = enabled('CODE_HINTS_HOOK');
  if (guard === 'off' && !hints) return null;
  for (const { file, edits } of editedFiles(input)) {
    if (guard !== 'off') {
      const state = supportState(file);
      if (state.status !== 'free') notes.push(`ПРЕДУПРЕЖДЕНИЕ: ${supportText(state, file)}`);
    }
    if (hints && /\.bsl$/i.test(file)) notes.push(...codeHints(file, edits));
  }
  return notes.length ? { additional_context: notes.join('\n') } : null;
}

try {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const input = JSON.parse(Buffer.concat(chunks).toString('utf8').replace(/^\uFEFF/, ''));
  const handler = { shell, 'before-edit': beforeEdit, 'after-edit': afterEdit }[process.argv[2]];
  const output = handler?.(input);
  // Только ASCII: в Windows Cursor запускает хук через PowerShell, и кириллица в выводе может исказиться.
  if (output) {
    process.stdout.write(JSON.stringify(output)
      .replace(/[\u0080-\uffff]/g, c => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0')) + '\n');
  }
} catch (error) {
  process.stderr.write(`[1c-hooks] проверка пропущена: ${String(error?.message ?? error).split('\n')[0]}\n`);
}
