#Requires -Version 5.1
<#
.SYNOPSIS
    Состояние окружения проекта (issue #140) — PowerShell-пара tools/dev-env-check.sh.

.DESCRIPTION
    Печатает роль базы, базу, публикацию, адрес data-MCP и на какую базу он указывает, хранилище —
    и вердикт общей проверки (tools/lib/DevEnvGuard.ps1, docs/dev-env-guard.md). Секреты не печатаются.
    Код: 0 — проверка пройдена; 2 — отказ или нет .dev.env.

.EXAMPLE
    .\tools\dev-env-check.ps1
#>
[CmdletBinding()]
param([string]$EnvFile)

. (Join-Path $PSScriptRoot 'lib/DevEnvGuard.ps1')
if (-not $EnvFile) { $EnvFile = Join-Path (Split-Path $PSScriptRoot -Parent) '.dev.env' }

$v = Read-DevEnvGuardFile $EnvFile
if ($null -eq $v) {
    Write-Output "Файл настроек: $EnvFile — нет. Скопируйте .dev.env.example в .dev.env и заполните (docs/dev-environment.md)."
    Write-Output 'Итог: ОТКАЗ — настроек нет'
    exit 2
}
function OrNone([string]$Value, [string]$None = 'нет') { if ($Value) { $Value } else { $None } }

$data = Get-DevEnvGuardDataState $v
$dataAddr = if ($data.Url) { "$($data.Url)/hs/mcp (из $($data.Source))" } else { 'нет' }
$repo = $v['REPOSITORY_PATH']
$repoText = switch -Regex ($repo.ToLowerInvariant()) {
    '^$' { 'не подключено'; break }
    '^tcp://' { "$repo — прямой tcp"; break }
    '^https?://' { "$repo — через http(s)-прокси (рекомендуется прямой tcp://)"; break }
    default { "$repo — файловое" }
}

Write-Output "Файл настроек:       $EnvFile"
Write-Output "Роль базы:           $(OrNone $v['INFOBASE_ROLE'] 'не задана') (INFOBASE_ROLE)"
Write-Output "База:                $(OrNone $v['INFOBASE_PATH']) (INFOBASE_PATH, вид $(OrNone $v['INFOBASE_KIND'] 'file'))"
Write-Output "Публикация базы:     $(OrNone $v['INFOBASE_PUBLISH_URL']) (INFOBASE_PUBLISH_URL)"
Write-Output "data-MCP:            $dataAddr"
Write-Output "  указывает на:      $(Get-DevEnvGuardDataKindText $data.Kind)"
Write-Output "  TOOL_DATA:         $(OrNone $v['TOOL_DATA'] 'auto')"
Write-Output "Адреса рабочей базы: публикация $(OrNone $v['INFOBASE_PUBLISH_URL_PROD']), data-MCP $(OrNone $v['INFOBASE_DATA_MCP_URL_PROD']) (только для сравнения)"
Write-Output "Хранилище:           $repoText"

if ((Invoke-DevEnvGuard -EnvFile $EnvFile -Repository) -eq 0) {
    if ($v['INFOBASE_ROLE'] -eq 'prod') {
        Write-Output 'Итог: OK (prod — только чтение: загрузки и изменения инструменты отклонят)'
    } else {
        Write-Output 'Итог: OK'
    }
    exit 0
}
Write-Output 'Итог: ОТКАЗ — исправить .dev.env должен человек; инструменты шаблона до исправления откажут так же.'
exit 2
