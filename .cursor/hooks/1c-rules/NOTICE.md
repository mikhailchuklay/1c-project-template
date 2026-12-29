# Происхождение и лицензии хуков Cursor

Хуки шаблона `1c-project-template` основаны на хуках набора
[comol/ai_rules_1c](https://github.com/comol/ai_rules_1c), ревизия `54e4fe8`, каталог `plugins/1c-rules/hooks/`.
Условия набора (README, «Лицензия»): «Никакой лицензии, берите и используйте как хотите».
Код оттуда взят частично и переделан; отличия перечислены в начале каждого файла.
Части, которые сам набор взял у других авторов, распространяются по их лицензиям MIT, тексты ниже.

| Файл | Источник |
|---|---|
| `commands.mjs` | перечень команд — `dangerous-commands.json` и `agent-guard.mjs` набора, в основе которых kenryu42/cc-safety-net (MIT) |
| `code-hints.mjs` | `code-check.mjs`, `code-rules.json`, `edit-delta.mjs` набора |
| `support.mjs` | `support-guard.mjs` набора — перенос из Nikolay-Shirokov/cc-1c-skills (MIT) |
| `hook.mjs`, `../../hooks.json` | написаны для шаблона |

Подсказки, основанные на `edt1c-ai-template`, не взяты.

## cc-safety-net

- Источник: <https://github.com/kenryu42/cc-safety-net>, ревизия `dca2a22eac5a3a5f7418f50504f207aaaabb2b26`
- Лицензия: MIT

```
MIT License

Copyright (c) 2026 J Liew

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## cc-1c-skills

- Источник: <https://github.com/Nikolay-Shirokov/cc-1c-skills>, ревизия `2e75b0f483eb020e9f09562d1a7be1982bc5ac6e`
- Лицензия: MIT

```
MIT License

Copyright (c) 2025-2026 Nick Shirokov

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
