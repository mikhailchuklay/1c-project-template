// Подсказки по изменённым строкам модуля BSL. Ничего не блокируют и не заменяют syntaxcheck_file / check_1c_code.
// Разбор кода и сами проверки — из comol/ai_rules_1c (code-check.mjs, code-rules.json), см. NOTICE.md.
// Изменено: динамический код — подсказка по изменённым строкам, а не запрет на весь модуль (иначе нельзя
// править старые модули); объявление метода с таким именем не считается вызовом; РАЗРЕШЕННЫЕ требуется,
// только когда запрос читает таблицы метаданных; состояние между событиями на диск не пишется.
import { spawnSync } from 'node:child_process';
import { readFileSync, statSync } from 'node:fs';
import { basename, dirname } from 'node:path';

const MAX_BYTES = 4 * 1024 * 1024;
const MAX_HINTS = 10;
const DECLARATION = ['процедура', 'функция', 'procedure', 'function'];
const TEXT = {
  'query-in-loop': 'Запрос выполняется в цикле. Проверьте, можно ли получить данные одним запросом до цикла.',
  'get-object-in-loop': 'ПолучитьОбъект() в цикле. Если нужны только реквизиты, прочитайте их запросом сразу для всех ссылок.',
  'query-allowed': 'Запрос читает данные без РАЗРЕШЕННЫЕ. Проверьте права: допустим ли здесь частичный результат или нужны все данные.',
  'dynamic-code': 'Выполнить/Вычислить исполняет код из строки. Замените статическим вызовом; если нельзя — проверьте источник строки и безопасный режим.',
};

// Номера строк сохраняются и в многострочных литералах; комментарии и содержимое строк кодом не считаются.
function tokenize(source) {
  const tokens = [];
  let line = 1;
  for (const [raw] of source.matchAll(/\/\/[^\n]*|"(?:[^"]|"")*(?:"|$)|'[^'\n]*'|[\p{L}_][\p{L}\p{N}_]*|\s+|./gu)) {
    const start = line;
    line += raw.split('\n').length - 1;
    if (/^\s|^\/\//u.test(raw)) continue;
    tokens.push({ value: raw.startsWith('"') ? raw : raw.toLowerCase(), start, end: line });
  }
  return tokens;
}

function checkCalls(tokens, emit) {
  const loops = [];
  const types = new Map();
  let whileHeader = null;
  tokens.forEach(({ value, start }, i) => {
    const prev = tokens[i - 1]?.value, next = tokens[i + 1]?.value;
    if (DECLARATION.includes(value)) { types.clear(); loops.length = 0; whileHeader = null; }
    if (value === 'пока' || value === 'while') whileHeader = start;
    if (value === 'цикл' || value === 'do') { loops.push(whileHeader ?? start); whileHeader = null; }
    if (value === 'конеццикла' || value === 'enddo') loops.pop();
    if (value === '=' && ['новый', 'new'].includes(next)) types.set(prev, tokens[i + 2]?.value);
    if (prev !== '.') {
      const call = next === '(' || (['выполнить', 'execute'].includes(value) && next?.startsWith('"'));
      if (call && ['выполнить', 'execute', 'вычислить', 'eval'].includes(value) && !DECLARATION.includes(prev)) {
        emit('dynamic-code', start, tokens[i + 1].end);
      }
      return;
    }
    if (next !== '(' || !(loops.length || whileHeader)) return;
    // Получатель вызова: имя перед точкой, при вызове вида Метод(...).Выполнить() — имя метода.
    let r = i - 2;
    if (tokens[r]?.value === ')') {
      for (let depth = 1; r > 0 && depth;) {
        r--;
        if (tokens[r].value === '(') depth--;
        if (tokens[r].value === ')') depth++;
      }
      r--;
    }
    const receiver = tokens[r]?.value ?? '';
    const context = whileHeader ? [...loops, whileHeader] : loops;
    const from = tokens[i - 2]?.start ?? start, to = tokens[i + 1].end;
    if (['получитьобъект', 'getobject'].includes(value)) emit('get-object-in-loop', from, to, context);
    if (['выполнить', 'execute', 'выполнитьпакет', 'executebatch', 'выполнитьпакетспромежуточнымиданными',
      'executebatchwithintermediatedata'].includes(value)) {
      const isQuery = types.has(receiver) ? ['запрос', 'query'].includes(types.get(receiver))
        : /^(?:запрос|query)|(?:запрос|query)$/u.test(receiver);
      if (isQuery) emit('query-in-loop', from, to, context);
    }
  });
}

const TABLE = new RegExp('(?<![\\p{L}\\p{N}_])(?:из|соединение|from|join)\\s+(?:'
  + 'справочник|документ|журналдокументов|регистрсведений|регистрнакопления|регистрбухгалтерии|регистррасчета'
  + '|планвидовхарактеристик|плансчетов|планвидоврасчета|планобмена|бизнеспроцесс|задача|последовательность|критерийотбора'
  + '|catalog|document|documentjournal|informationregister|accumulationregister|accountingregister|calculationregister'
  + '|chartofcharacteristictypes|chartofaccounts|chartofcalculationtypes|exchangeplan|businessprocess|task|sequence|filtercriterion'
  + ')\\s*\\.', 'iu');

// В каждом запросе пакета РАЗРЕШЕННЫЕ пишется у первого ВЫБРАТЬ и действует на объединения и вложенные запросы.
function checkSelects(tokens, emit) {
  for (let i = 0; i < tokens.length; i++) {
    if (!tokens[i].value.startsWith('"')) continue;
    if (tokens[i - 1]?.value === '(' && ['сообщить', 'message', 'предупреждение', 'сообщитьпользователю'].includes(tokens[i - 2]?.value)) continue;
    const start = tokens[i].start;
    let raw = tokens[i].value.slice(1, -1);
    while (tokens[i + 1]?.value === '+' && tokens[i + 2]?.value.startsWith('"')) {
      raw += '\n'.repeat(tokens[i + 2].start - tokens[i].end) + tokens[i + 2].value.slice(1, -1);
      i += 2;
    }
    const query = raw.replace(/""(?:[^"]|"""")*?""|\/\/[^\n]*/gu, s => s.replace(/[^\n]/gu, ' '))
      .replace(/^\s*\|/gmu, s => s.replace('|', ' '));
    let line = start;
    for (const statement of query.split(';')) {
      const first = /^\s*(?:выбрать|select)(?![\p{L}\p{N}_])/iu.exec(statement);
      const head = statement.toLowerCase().match(/[\p{L}_][\p{L}\p{N}_]*/gu)?.slice(1, 4) ?? [];
      if (first && TABLE.test(statement) && !head.some(w => ['разрешенные', 'разрешённые', 'allowed'].includes(w))) {
        emit('query-allowed', line + first[0].split('\n').length - 1, line + statement.trimEnd().split('\n').length - 1);
      }
      line += statement.split('\n').length - 1;
    }
  }
}

// ranges — изменённые строки сохранённого файла: [[первая, последняя], …], счёт с 1.
export function checkModule(source, ranges) {
  const found = [];
  const emit = (id, start, end, context = []) => {
    const range = ranges.find(([a, b]) => a <= end && start <= b);
    if (!range && !ranges.some(([a, b]) => context.some(n => a <= n && n <= b))) return;
    found.push({ id, line: range ? Math.max(start, range[0]) : start });
  };
  const tokens = tokenize(source);
  checkCalls(tokens, emit);
  checkSelects(tokens, emit);
  return found;
}

const normalize = text => text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');

// Строки по данным самой правки; null — по ним место не определить однозначно.
export function editRanges(source, edits) {
  const ranges = [];
  for (const edit of edits) {
    if (typeof edit?.old_string !== 'string' || typeof edit.new_string !== 'string') return null;
    const next = normalize(edit.new_string);
    if (!next) continue; // удаление
    const was = normalize(edit.old_string).split('\n'), now = next.split('\n');
    let head = 0, tail = 0;
    while (head < Math.min(was.length, now.length) && was[head] === now[head]) head++;
    while (tail < Math.min(was.length, now.length) - head && was[was.length - 1 - tail] === now[now.length - 1 - tail]) tail++;
    if (head + tail >= now.length) continue; // строки только удалены
    const places = [];
    for (let at = source.indexOf(next); at >= 0; at = source.indexOf(next, at + next.length)) places.push(at);
    if (!places.length || (places.length > 1 && !edit.replace_all)) return null;
    for (const at of places) {
      const line = source.slice(0, at).split('\n').length;
      ranges.push([line + head, line + now.length - 1 - tail]);
    }
  }
  return ranges;
}

// Запасной путь: разница с HEAD; файл вне git-истории — новый целиком; нет репозитория — null.
function gitRanges(file) {
  const git = (...args) => spawnSync('git', ['--no-pager', '--literal-pathspecs', ...args, '--', basename(file)],
    { cwd: dirname(file), encoding: 'utf8', windowsHide: true, timeout: 4000, maxBuffer: 32 * 1024 * 1024 });
  const tracked = git('ls-files', '--error-unmatch');
  if (tracked.status === 1) return [[1, Infinity]];
  if (tracked.status !== 0) return null;
  const diff = git('diff', '--no-ext-diff', '--no-textconv', '--no-color', '-U0', 'HEAD');
  if (diff.status !== 0) return null;
  return [...diff.stdout.matchAll(/^@@ -\S+ \+(\d+)(?:,(\d+))? @@/gm)]
    .map(m => [Number(m[1]), Number(m[1]) + Number(m[2] ?? 1) - 1]).filter(([a, b]) => b >= a);
}

export function codeHints(file, edits) {
  if (statSync(file).size > MAX_BYTES) return [];
  const source = normalize(readFileSync(file, 'utf8'));
  const ranges = (edits && editRanges(source, edits)) ?? gitRanges(file);
  if (!ranges?.length) return [];
  const found = checkModule(source, ranges);
  if (!found.length) return [];
  const lines = found.slice(0, MAX_HINTS).map(f => `- ${file}:${f.line} [${f.id}] ${TEXT[f.id]}`);
  if (found.length > MAX_HINTS) lines.push(`- ещё находок: ${found.length - MAX_HINTS}`);
  return ['[1c-hints] Подсказки по изменённым строкам. Это не ошибки: проверьте и поправьте, если замечание верно.', ...lines];
}
