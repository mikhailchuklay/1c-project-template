#Requires -Version 7.0
<#
.SYNOPSIS
    Тесты PowerShell-пары защиты окружения (tools/lib/DevEnvGuard.ps1) по общей таблице
    tools/tests/dev-env-guard-cases.txt, плюс отказы Invoke-DataMcp.ps1 и dev-env-check.ps1.
    Запуск — только в CI (.woodpecker/ci.yml): pwsh -NoProfile -File tools/tests/DevEnvGuard.Tests.ps1
#>
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$tools = Split-Path $here -Parent
. (Join-Path $tools 'lib/DevEnvGuard.ps1')
Remove-Item Env:GATE_FORBIDDEN_TARGETS -ErrorAction SilentlyContinue

$work = Join-Path ([IO.Path]::GetTempPath()) ("deg-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$script:pass = 0; $script:fail = 0
function Ok([string]$n) { $script:pass++; Write-Output "ok   $n" }
function Bad([string]$n, [string]$why) { $script:fail++; Write-Output "FAIL ${n}: $why" }
function Write-Env([string]$file, [string]$spec) {
    $lines = $spec.Split(';') | ForEach-Object { $_.Trim() }
    [IO.File]::WriteAllLines($file, [string[]]$lines, [Text.UTF8Encoding]::new($false))
}

# Перехват [Console]::Error на время вызова.
function Invoke-Captured([scriptblock]$Block) {
    $sw = [IO.StringWriter]::new()
    $old = [Console]::Error
    [Console]::SetError($sw)
    try { $rc = & $Block } finally { [Console]::SetError($old) }
    return [pscustomobject]@{ Rc = $rc; Err = $sw.ToString().Trim() }
}

try {
    # --- 1. Таблица случаев ------------------------------------------------------
    foreach ($line in (Get-Content -LiteralPath (Join-Path $here 'dev-env-guard-cases.txt') -Encoding UTF8)) {
        if ($line -match '^\s*(#|$)') { continue }
        $f = $line.Split('|')
        $name = $f[0].Trim(); $flags = $f[1].Trim(); $code = [int]$f[2].Trim(); $needle = $f[3].Trim(); $spec = $f[4].Trim()
        $envFile = Join-Path $work "$name.env"
        if ($spec -ne '@nofile') { Write-Env $envFile $spec }
        $p = @{ EnvFile = $envFile }
        $tok = @($flags -split '\s+' | Where-Object { $_ })
        for ($i = 0; $i -lt $tok.Count; $i++) {
            switch ($tok[$i]) {
                '--write' { $p.Write = $true }
                '--data-mcp' { $p.DataMcp = $true }
                '--repository' { $p.Repository = $true }
                '--target' { $p.Target = $tok[++$i] }
                '--data-mcp-url' { $p.DataMcpUrl = $tok[++$i] }
                '--data-mcp-action' { $p.DataMcpAction = $tok[++$i] }
                default { throw "неизвестный ключ в таблице: $($tok[$i])" }
            }
        }
        $r = Invoke-Captured { Invoke-DevEnvGuard @p }
        if ($r.Rc -ne $code) { Bad "case:$name" "код $($r.Rc), ожидался $code; stderr: $($r.Err)"; continue }
        if ($needle -eq '-' -and $r.Err) { Bad "case:$name" "ожидался пустой stderr: $($r.Err)"; continue }
        if ($needle -ne '-' -and $needle -ne '*' -and -not $r.Err.Contains($needle)) { Bad "case:$name" "в stderr нет «$needle»: $($r.Err)"; continue }
        Ok "case:$name"
    }

    # --- 2. Invoke-DataMcp.ps1 и dev-env-check.ps1 (отказ до сетевого вызова) ----
    $proj = Join-Path $work 'proj'
    New-Item -ItemType Directory -Path $proj | Out-Null
    Copy-Item -Recurse -LiteralPath $tools -Destination (Join-Path $proj 'tools')
    $envPath = Join-Path $proj '.dev.env'
    $dataMcp = Join-Path $proj 'tools/dev-standalone/Invoke-DataMcp.ps1'
    $check = Join-Path $proj 'tools/dev-env-check.ps1'
    function Expect-Script([string]$n, [int]$code, [string]$needle, [string]$script, [string[]]$scriptArgs) {
        $out = & pwsh -NoProfile -File $script @scriptArgs 2>&1 | Out-String
        $rc = $LASTEXITCODE
        if ($rc -ne $code) { Bad "script:$n" "код $rc, ожидался ${code}: $out"; return }
        if ($needle -ne '-' -and -not $out.Contains($needle)) { Bad "script:$n" "нет «$needle»: $out"; return }
        Ok "script:$n"
    }
    $base = 'INFOBASE_KIND=server;INFOBASE_PATH=srv-1c/app'
    Write-Env $envPath "$base;INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;INFOBASE_DATA_MCP_URL=https://prod.example.com/app-mcp/hs/mcp;INFOBASE_DATA_MCP_URL_PROD=https://prod.example.com/app-mcp"
    Expect-Script 'datamcp-prod-address' 2 'адрес рабочей базы' $dataMcp @('tools')
    Expect-Script 'check-prod-address' 2 'РАБОЧАЯ БАЗА' $check @()
    Write-Env $envPath "$base;INFOBASE_ROLE=dev"
    Expect-Script 'datamcp-no-publish' 2 'data-MCP выключен' $dataMcp @('tools')
    Expect-Script 'check-no-publish' 0 'выключен: публикации нет' $check @()
    Write-Env $envPath "$base;INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;INFOBASE_PUBLISH_URL_PROD=https://prod.example.com/app/"
    Expect-Script 'datamcp-override-prod' 2 'адрес рабочей базы' $dataMcp @('tools', '-Url', 'https://prod.example.com/app/hs/mcp')
    Write-Env $envPath "$base;INFOBASE_ROLE=prod;INFOBASE_PUBLISH_URL=http://srv-1c/app/"
    Expect-Script 'datamcp-prod-code' 2 'только чтение' $dataMcp @('code', '-Text', 'Результат = 1;')
    Write-Env $envPath "$base;INFOBASE_ROLE="
    Expect-Script 'check-role-empty' 2 'INFOBASE_ROLE не задана' $check @()
    Write-Env $envPath "$base;INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;REPOSITORY_PATH=https://repo.example.com/repo/app"
    Expect-Script 'check-repo-http' 0 'http(s)-прокси' $check @()
    Write-Env $envPath "$base;INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;REPOSITORY_PATH=tcp://srv-1c/app"
    Expect-Script 'check-ok' 0 'Итог: OK' $check @()
} finally {
    Remove-Item -Recurse -Force -LiteralPath $work -ErrorAction SilentlyContinue
}
Write-Output "passed: $script:pass, failed: $script:fail"
if ($script:fail -gt 0) { exit 1 }
