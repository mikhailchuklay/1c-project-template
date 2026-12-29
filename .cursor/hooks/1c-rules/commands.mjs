// Опасные команды: git, пакетный запуск 1С, ibcmd, rac, остановка процессов по имени.
// Перечень и часть формулировок — из comol/ai_rules_1c (dangerous-commands.json), замысел проверки перед
// запуском — kenryu42/cc-safety-net (MIT), см. NOTICE.md. Поиск по регулярным выражениям заменён разбором
// команды: упоминание в тексте (grep, echo, сообщение коммита, heredoc) — не запуск.
//
// Проверяется только команда, которую набрал агент. Что запускают внутри себя tools/*.sh,
// хук не видит: там свои проверки (designer-batch.sh, dev-env-guard). Переменные не раскрываются.
// Рекурсивное и массовое удаление намеренно не проверяется: им убирают ~/scratch и каталоги задач.
//
// deny — запрещено правилами всегда (designer-batch-checks → Never run); ask — решает пользователь.

const basename = word => word.split('/').pop().toLowerCase();

// Простые команды строки: [{ words, piped }]. Кавычки снимаются, комментарии и тела heredoc пропускаются.
export function parse(text) {
  const commands = [];
  let words = [], word = null, piped = false;
  const heredocs = [];
  const endWord = () => { if (word !== null) words.push(word); word = null; };
  const endCommand = (nextPiped = false) => {
    endWord();
    if (words.length) commands.push({ words, piped });
    words = [];
    piped = nextPiped;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i], next = text[i + 1];
    if (c === "'" || c === '"') {
      word ??= '';
      for (i++; i < text.length && text[i] !== c; i++) {
        if (c === '"' && text[i] === '\\' && (text[i + 1] === '"' || text[i + 1] === '\\')) i++;
        word += text[i];
      }
    } else if (c === '\\' && /^\r?\n/.test(text.slice(i + 1, i + 3))) {
      endWord();
      i += next === '\r' ? 2 : 1;
    } else if (c === '\\' && next !== undefined && /[\s'"`;|&()<>$]/.test(next)) {
      word = (word ?? '') + next;
      i++;
    } else if (c === '<' && next === '<' && text[i + 2] === '<') {
      endWord();
      i += 2;
    } else if (c === '<' && next === '<') {
      const m = /^<<(-?)[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\?([\w.]+))/.exec(text.slice(i, i + 200));
      endWord();
      if (m) heredocs.push({ end: m[2] ?? m[3] ?? m[4], tabs: m[1] === '-' });
      i += m ? m[0].length - 1 : 1;
    } else if (c === '\n') {
      endCommand();
      while (heredocs.length) {
        const { end, tabs } = heredocs.shift();
        while (i < text.length) {
          const eol = text.indexOf('\n', i + 1);
          const line = text.slice(i + 1, eol < 0 ? text.length : eol).replace(/\r$/, '');
          i = eol < 0 ? text.length : eol;
          if ((tabs ? line.replace(/^\t+/, '') : line) === end) break;
        }
      }
    } else if (c === '#' && word === null) {
      while (i + 1 < text.length && text[i + 1] !== '\n') i++;
    } else if (c === '&' && text[i - 1] === '>') {
      word = (word ?? '') + c; // 2>&1
    } else if (c === '|') {
      if (next === '|') { i++; endCommand(); } else endCommand(true);
    } else if (/[;&()`]/.test(c)) {
      endCommand();
    } else if (/\s/.test(c)) {
      endWord();
    } else {
      word = (word ?? '') + c;
    }
  }
  endCommand();
  return commands;
}

const KEYWORDS = new Set(['if', 'then', 'elif', 'else', 'do', 'while', 'until', '!', '{', '}']);
// Обёртки запуска и их ключи, у которых значение — отдельное слово.
const WRAPPERS = {
  sudo: ['-u', '-g'], env: ['-u', '-C'], timeout: ['-s', '-k'], nice: ['-n'], 'xvfb-run': ['-s', '-n', '-e', '-f', '-w'],
  nohup: [], command: [], exec: [], time: [], setsid: [],
};

// { name, args } без присваиваний, ключевых слов и обёрток; null — нечего запускать.
function program(words) {
  let i = 0;
  for (;;) {
    while (i < words.length && (/^[A-Za-z_]\w*=/.test(words[i]) || KEYWORDS.has(words[i]))) i++;
    if (i >= words.length) return null;
    const name = basename(words[i]);
    if (!Object.hasOwn(WRAPPERS, name)) return { name, raw: words[i], args: words.slice(i + 1) };
    for (i++; i < words.length && words[i].startsWith('-'); i++) if (WRAPPERS[name].includes(words[i])) i++;
    if (name === 'timeout') i++;
  }
}

const is1C = name => /^1cv8[cs]?$/.test(name);
const PROCESS = /(?:^|[^a-z0-9])(?:1cv8[cs]?|rphost|rmngr|ragent|ras|ibsrv)(?:[^a-z0-9]|$)/i;

const KILL = 'Остановка процессов 1С по имени завершит чужие сеансы. Останавливайте только PID, который запустила ваша команда.';
// Имя процесса 1С среди аргументов, в том числе приём grep [1]cv8. С -P выбираются потомки своего процесса.
const named1C = args => !args.includes('-P') && args.some(a => PROCESS.test(a.replace(/[[\]]/g, '')));

function gitRule(args) {
  let i = 0;
  while (i < args.length && args[i].startsWith('-')) i += ['-C', '-c', '--git-dir', '--work-tree'].includes(args[i]) ? 2 : 1;
  const sub = args[i], rest = args.slice(i + 1);
  const short = letter => rest.some(a => /^-[a-z]+$/i.test(a) && a.includes(letter));
  const dry = short('n') || rest.includes('--dry-run');
  if (sub === 'reset' && rest.includes('--hard')) return 'git reset --hard безвозвратно удаляет незакоммиченные изменения.';
  if (sub === 'clean' && !dry && (short('f') || rest.includes('--force'))) {
    return 'git clean -f безвозвратно удаляет файлы, не добавленные в git: в выгрузке 1С это новые объекты и модули.';
  }
  const indexOnly = sub === 'restore' && (short('S') || rest.includes('--staged')) && !short('W') && !rest.includes('--worktree');
  if ((sub === 'checkout' || sub === 'restore') && !indexOnly && rest.some(a => ['.', './', ':/', '*'].includes(a))) {
    return `git ${sub} по всему дереву безвозвратно отбрасывает незакоммиченные правки.`;
  }
  if (sub === 'push' && !dry && (short('f') || rest.some(a => a === '--force' || a.startsWith('--force-with-lease') || /^\+./.test(a)))) {
    return 'Принудительный git push перезаписывает историю удалённой ветки.';
  }
  return null;
}

function rule({ name, raw, args }) {
  const ask = reason => ({ decision: 'ask', reason });
  const deny = reason => ({ decision: 'deny', reason });

  if (name === 'git') {
    const reason = gitRule(args);
    return reason && ask(reason);
  }

  if (is1C(name) || (/^[${]/.test(raw) && args.some(a => a.toUpperCase() === 'DESIGNER'))) {
    const keys = new Set(args.filter(a => /^[-/]/.test(a)).map(a => a.slice(1).toLowerCase()));
    if (keys.has('erasedata')) return deny('/EraseData удаляет данные информационной базы. Запрещено правилами; при необходимости команду выполняет сам пользователь.');
    if (keys.has('managecfgsupport') && keys.has('disablesupport')) return deny('Снятие конфигурации с поддержки необратимо и прекращает обновления. Запрещено правилами; доработка — в расширении.');
    if (keys.has('deletecfg') && keys.has('allextensions')) return deny('/DeleteCfg -AllExtensions удаляет все расширения базы, включая чужие. Запрещено правилами; одно расширение — tools/designer-batch.sh -- /DeleteCfg -Extension <имя>.');
    if (keys.has('restoreib')) return ask('/RestoreIB заменяет содержимое базы снимком. Обычный путь — /restore-testbase, для серверной базы — Devbox MCP.');
    if (keys.has('configurationrepositoryunbindcfg')) return ask('Отвязка от хранилища обходит захват объектов: только по согласованию. Обычный путь — tools/designer-batch.sh.');
    if (keys.has('configurationrepositoryunlock') && keys.has('force')) return ask('Принудительное снятие захвата в хранилище отменяет чужие захваты.');
    return null;
  }

  const plain = args.filter(a => !a.startsWith('-')).map(a => a.toLowerCase());
  const infobase = plain.indexOf('infobase');
  if (name === 'ibcmd' && infobase >= 0 && ['restore', 'clear'].includes(plain[infobase + 1])) {
    return ask(`ibcmd infobase ${plain[infobase + 1]} заменяет или удаляет данные базы. Обычный путь — /restore-testbase, для серверной базы — Devbox MCP.`);
  }
  if (name === 'rac' && infobase >= 0 && plain.slice(infobase + 1).includes('drop')) {
    return ask('rac infobase drop удаляет базу из кластера, а с --drop-database и её данные. Обычный путь — Devbox MCP.');
  }

  return (name === 'pkill' || name === 'killall') && named1C(args) ? ask(KILL) : null;
}

// Остановка процессов, найденных по имени: pgrep 1cv8 | xargs kill, kill $(pidof 1cv8), ps | grep 1cv8 | … | xargs kill.
// all — программы строки по порядку, null на месте пустых. PID числом или из переменной — не поиск по имени.
function killsFound(all) {
  const finds = (p, before) => p && (['pgrep', 'pidof'].includes(p.name) ? named1C(p.args)
    : /^[ef]?grep$/.test(p.name) && before?.name === 'ps' && !p.args.includes('-v') && named1C(p.args));
  let found = false;
  return all.some((p, i) => {
    if (!p) return false;
    if (!p.piped) found = false;
    if (finds(p, p.piped ? all[i - 1] : null)) found = true;
    if (p.name === 'xargs') return found && p.args.some(a => basename(a) === 'kill');
    if (p.name !== 'kill') return false;
    if (p.args.some(a => /^(?:\$\(|`)\s*(?:pgrep|pidof)\s/.test(a) && PROCESS.test(a))) return true; // в кавычках
    // Подстановка разобрана как следующие команды: у kill остаётся «$» или нет ни одного PID.
    const open = p.args.at(-1) === '$' || p.args.every(a => a.startsWith('-'));
    const next = all[i + 1];
    return open && !!next && !next.piped && (finds(next) || (next.name === 'ps' && !!all[i + 2]?.piped && finds(all[i + 2], next)));
  });
}

// null или { decision: 'deny' | 'ask', reason }; запрет важнее вопроса.
export function checkCommand(text, depth = 0) {
  let result = null;
  const programs = parse(text).map(({ words, piped }) => {
    const found = program(words);
    return found && { ...found, piped };
  });
  for (const current of programs) {
    if (!current) continue;
    let found;
    if (/^(?:ba|z|da)?sh$|^pwsh$/.test(current.name)) {
      const unix = current.name !== 'pwsh';
      const at = current.args.findIndex(a => (unix ? /^-[a-z]*c$/ : /^-(?:c|command)$/i).test(a));
      const inner = at < 0 ? '' : unix ? current.args[at + 1] ?? '' : current.args.slice(at + 1).join(' ');
      found = inner && depth < 3 ? checkCommand(inner, depth + 1) : null;
    } else {
      found = rule(current);
    }
    if (found?.decision === 'deny') return found;
    result ??= found;
  }
  return result ?? (killsFound(programs) ? { decision: 'ask', reason: KILL } : null);
}
