#Requires -Version 5.1
<#
.SYNOPSIS
    Защита окружения (issue #140) — PowerShell-пара tools/lib/dev-env-guard.sh.

.DESCRIPTION
    Роль базы обязательна, prod — только чтение, data-MCP не смотрит в рабочую базу, хранилище через
    http(s) — предупреждение. Спецификация — docs/dev-env-guard.md; обе реализации проходят общую
    таблицу tools/tests/dev-env-guard-cases.txt.

    Подключение: . "<tools>\lib\DevEnvGuard.ps1"; затем
      $r = Invoke-DevEnvGuard -EnvFile <.dev.env> [-Write] [-Target <подключение>] [-DataMcp]
                              [-DataMcpUrl <адрес>] [-DataMcpAction <действие>] [-Repository]
    Возвращает 0 (можно) или 2 (отказ); тексты пишутся в поток ошибок (Write-Host в stderr нельзя
    перенаправить в 5.1, поэтому [Console]::Error). Значения — только из файла .dev.env, не из окружения;
    исключение — $env:GATE_FORBIDDEN_TARGETS, он только добавляет запреты.
#>

$script:DevEnvGuardKeys = @('INFOBASE_PATH', 'INFOBASE_KIND', 'INFOBASE_ROLE', 'INFOBASE_PUBLISH_URL',
    'INFOBASE_DATA_MCP_URL', 'INFOBASE_DATA_MCP_SAME_BASE', 'INFOBASE_PUBLISH_URL_PROD',
    'INFOBASE_DATA_MCP_URL_PROD', 'TOOL_DATA', 'REPOSITORY_PATH', 'GATE_FORBIDDEN_TARGETS')
$script:DevEnvGuardDataReadActions = @('query', 'validate-query', 'last-error', 'tools')

function Read-DevEnvGuardFile {
    # Формат как у dev_env_parse (_DevEnv.sh); последняя строка ключа важнее. $null — файла нет.
    param([string]$Path)
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    $map = @{}
    foreach ($k in $script:DevEnvGuardKeys) { $map[$k] = '' }
    foreach ($line in (Get-Content -LiteralPath $Path -Encoding UTF8)) {
        $line = $line.TrimEnd("`r")
        if ($line -notmatch '^\s*(export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { continue }
        $key = $Matches[2]; $val = $Matches[3]
        if ($script:DevEnvGuardKeys -notcontains $key) { continue }
        if ($val -match '^"(.*)"\s*(#.*)?$' -or $val -match "^'(.*)'\s*(#.*)?$") {
            $val = $Matches[1]
        } else {
            $val = ($val -replace '\s#.*$', '')
        }
        $map[$key] = $val.Trim()
    }
    return $map
}

function ConvertTo-DevEnvGuardTarget {
    param([string]$Target, [string]$Kind = '')
    $t = $Target -replace '"', ''
    if ($t -match '^/[Ss]') { $t = $t.Substring(2) }
    elseif ($t -match '^/[Ff]') { $t = 'file:' + $t.Substring(2) }
    elseif ($Kind.ToLowerInvariant() -ne 'server') { $t = 'file:' + $t }
    $t = $t.Replace('\', '/').TrimEnd('/')
    return $t.ToLowerInvariant()
}

function ConvertTo-DevEnvGuardUrl {
    param([string]$Url)
    $u = ([string]$Url).Trim().ToLowerInvariant().TrimEnd('/')
    if ($u.EndsWith('/hs/mcp')) { $u = $u.Substring(0, $u.Length - 7) }
    return $u.TrimEnd('/')
}

function Get-DevEnvGuardPublishRoot {
    param([string]$Url)
    $u = ConvertTo-DevEnvGuardUrl $Url
    if ($u -cmatch '^(.*://[^/]+/.+)/[a-z]{2}(_[a-z]{2})?$') { $u = $Matches[1] }
    return $u
}

function Test-DevEnvGuardUnder {
    param([string]$Url, [string]$Root)
    return ($Root -and ($Url -eq $Root -or $Url.StartsWith($Root + '/')))
}

function Get-DevEnvGuardDataState {
    # Действующий адрес data-MCP и на что он указывает: off | none | prod | own | same-base | foreign | unchecked.
    param([hashtable]$Values, [string]$Override = '')
    $role = $Values['INFOBASE_ROLE'].ToLowerInvariant()
    if ($Override) { $raw = $Override; $src = 'override' }
    elseif ($Values['INFOBASE_DATA_MCP_URL']) { $raw = $Values['INFOBASE_DATA_MCP_URL']; $src = 'INFOBASE_DATA_MCP_URL' }
    else { $raw = $Values['INFOBASE_PUBLISH_URL']; $src = 'INFOBASE_PUBLISH_URL' }
    $url = ConvertTo-DevEnvGuardUrl $raw
    $dataProd = ConvertTo-DevEnvGuardUrl $Values['INFOBASE_DATA_MCP_URL_PROD']
    $pubProdRoot = Get-DevEnvGuardPublishRoot $Values['INFOBASE_PUBLISH_URL_PROD']
    $pubRoot = Get-DevEnvGuardPublishRoot $Values['INFOBASE_PUBLISH_URL']
    if ($url -and (($dataProd -and $url -eq $dataProd) -or (Test-DevEnvGuardUnder $url $pubProdRoot))) { $kind = 'prod' }
    elseif ($Values['TOOL_DATA'].ToLowerInvariant() -eq 'off') { $kind = 'off' }
    elseif (-not $url) { $kind = 'none' }
    elseif ($src -eq 'INFOBASE_PUBLISH_URL' -or (Test-DevEnvGuardUnder $url $pubRoot)) { $kind = 'own' }
    elseif ($Values['INFOBASE_DATA_MCP_SAME_BASE'] -eq '1' -and $src -eq 'INFOBASE_DATA_MCP_URL') { $kind = 'same-base' }
    elseif ($role -ne 'prod') { $kind = 'foreign' }
    else { $kind = 'unchecked' }
    return [pscustomobject]@{ Url = $url; Kind = $kind; Source = $src }
}

function Get-DevEnvGuardDataKindText {
    param([string]$Kind)
    switch ($Kind) {
        'own' { 'публикация этой базы' }
        'same-base' { 'отдельная публикация этой базы (INFOBASE_DATA_MCP_SAME_BASE=1, подтвердил человек)' }
        'prod' { 'РАБОЧАЯ БАЗА (prod) — отказ' }
        'foreign' { 'не публикация этой базы — отказ' }
        'off' { 'выключен (TOOL_DATA=off)' }
        'none' { 'выключен: публикации нет' }
        'unchecked' { 'не сверяется с публикацией (INFOBASE_ROLE=prod)' }
        default { $Kind }
    }
}

function Write-DevEnvGuardMessage {
    param([string]$Kind, [string]$Text)
    [Console]::Error.WriteLine("dev-env-guard: ${Kind}: $Text")
}

function Invoke-DevEnvGuard {
    [CmdletBinding()]
    param(
        [string]$EnvFile,
        [switch]$Write,
        [string]$Target,
        [switch]$DataMcp,
        [string]$DataMcpUrl,
        [string]$DataMcpAction,
        [switch]$Repository
    )
    $v = Read-DevEnvGuardFile $EnvFile
    if ($null -eq $v) { return 0 }   # нет .dev.env — инструмент сам сообщит, что настроек нет

    $rc = 0
    $role = $v['INFOBASE_ROLE'].ToLowerInvariant()
    $path = $v['INFOBASE_PATH']
    $kind = $v['INFOBASE_KIND']
    $refuse = { param($t) Write-DevEnvGuardMessage 'отказ' $t }

    # 1. Роль обязательна, когда база задана.
    if ($path -and @('dev', 'test', 'prod') -notcontains $role) {
        & $refuse "INFOBASE_ROLE не задана или неверна («$($v['INFOBASE_ROLE'])») при заданном INFOBASE_PATH в ${EnvFile}: укажите dev | test | prod. Роль записывает человек; агент её не ставит и не угадывает."
        $rc = 2
    }

    # 2. prod — только чтение; запрещённые базы — никогда.
    if ($Write) {
        $baseTarget = if ($path) { ConvertTo-DevEnvGuardTarget $path $kind } else { '' }
        if ($role -eq 'prod' -and (-not $Target -or (ConvertTo-DevEnvGuardTarget $Target) -eq $baseTarget)) {
            $p = if ($path) { $path } else { 'из .dev.env' }
            & $refuse "INFOBASE_ROLE=prod: база проекта $p — только чтение. Загрузки, применение конфигурации и изменения запрещены; изменение для этой базы передаётся человеку готовыми командами."
            $rc = 2
        }
        $writeTarget = if ($Target) { ConvertTo-DevEnvGuardTarget $Target } else { $baseTarget }
        $forbidden = ("$env:GATE_FORBIDDEN_TARGETS," + $v['GATE_FORBIDDEN_TARGETS']).Split(',')
        foreach ($f in $forbidden) {
            $f = $f.Trim()
            if (-not $f -or -not $writeTarget) { continue }
            if ((ConvertTo-DevEnvGuardTarget $f 'server') -eq $writeTarget -or (ConvertTo-DevEnvGuardTarget $f 'file') -eq $writeTarget) {
                $t = if ($Target) { $Target } else { $path }
                & $refuse "база $t в GATE_FORBIDDEN_TARGETS (стенд заказчика, prod): запись в неё запрещена."
                $rc = 2
                break
            }
        }
    }

    # 3. data-MCP не указывает на рабочую базу и при dev/test — на публикацию этой базы.
    $data = Get-DevEnvGuardDataState $v $DataMcpUrl
    $roleText = if ($role) { $role } else { 'не задана' }
    switch ($data.Kind) {
        'prod' {
            & $refuse "адрес data-MCP ($($data.Source)) — адрес рабочей базы (INFOBASE_DATA_MCP_URL_PROD / INFOBASE_PUBLISH_URL_PROD). Адрес рабочей базы в INFOBASE_DATA_MCP_URL не прописывается никогда; исправить .dev.env должен человек."
            $rc = 2
        }
        'foreign' {
            if (-not $v['INFOBASE_PUBLISH_URL']) {
                & $refuse "INFOBASE_ROLE=$roleText, публикации базы (INFOBASE_PUBLISH_URL) нет, а адрес data-MCP задан: он смотрит в чужую базу. Без публикации dev-базы data-MCP выключают (TOOL_DATA=off, INFOBASE_DATA_MCP_URL пуст); решает человек."
            } else {
                & $refuse "INFOBASE_ROLE=$roleText, а data-MCP не на публикации этой базы (INFOBASE_PUBLISH_URL). Отдельную публикацию той же базы подтверждает человек ключом INFOBASE_DATA_MCP_SAME_BASE=1; иначе адрес data-MCP — под INFOBASE_PUBLISH_URL или пуст."
            }
            $rc = 2
        }
    }

    # 4. Клиент data-MCP: выключен — отказ; prod — только чтение.
    if ($DataMcp -and $data.Kind -ne 'prod' -and $data.Kind -ne 'foreign') {
        if ($data.Kind -eq 'off') {
            & $refuse 'data-MCP выключен (TOOL_DATA=off). Не ищите обходных путей (COM, другой адрес, ручной HTTP): проверка через data-MCP недоступна, сообщите об этом человеку.'
            $rc = 2
        } elseif ($data.Kind -eq 'none') {
            & $refuse 'data-MCP выключен: у базы нет публикации (INFOBASE_PUBLISH_URL и INFOBASE_DATA_MCP_URL пусты). Не ищите обходных путей (COM, чужая публикация, адрес рабочей базы): сообщите человеку; при отсутствии публикации ставится TOOL_DATA=off.'
            $rc = 2
        }
        if ($role -eq 'prod' -and $DataMcpAction -and $script:DevEnvGuardDataReadActions -notcontains $DataMcpAction.ToLowerInvariant()) {
            & $refuse "INFOBASE_ROLE=prod: через data-MCP только чтение (query, validate-query, last-error, tools); «$DataMcpAction» может изменить базу."
            $rc = 2
        }
    }

    # 5. Хранилище через веб-прокси.
    if ($Repository) {
        $repo = $v['REPOSITORY_PATH'].ToLowerInvariant()
        if ($repo.StartsWith('http://') -or $repo.StartsWith('https://')) {
            Write-DevEnvGuardMessage 'предупреждение' "хранилище подключено через http(s)-прокси (REPOSITORY_PATH=$($v['REPOSITORY_PATH'])): помещение в хранилище через прокси даёт 502. Если сервер хранилища доступен напрямую, переходите на tcp://<сервер>/<хранилище>."
        }
    }
    return $rc
}
