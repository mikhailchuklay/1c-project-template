#Requires -Version 5.1
<#
.SYNOPSIS
    Offline regression tests for repo-history-audit.ps1 of the 1c-repository-manage skill.

.DESCRIPTION
    The audit reads a ready /ConfigurationRepositoryReport file and never starts the 1C
    platform, so these cases run on any host with PowerShell.

    Taken from the vendor suite tools/tests/repo-ops-regression.ps1 (comol/ai_rules_1c,
    54e4fe8). Its other cases compile a fake 1cv8.exe and check repo-ops.ps1, which this
    project uses on Windows only (docs/linux-compat.md); they are not carried over.

    NOTE: this file is deliberately pure ASCII: Windows PowerShell 5.1 reads a BOM-less
    .ps1 as ANSI.

.PARAMETER Filter
    Run only cases whose name matches this wildcard pattern.

.PARAMETER KeepWorkDir
    Do not delete the temp working directory - useful when a case fails.

.EXAMPLE
    pwsh -NoProfile -File tools/tests/repo-history-audit-regression.ps1
#>
[CmdletBinding()]
param(
    [string]$Filter = '*',
    [switch]$KeepWorkDir
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$RepoRoot    = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$FixturesDir = Join-Path $PSScriptRoot 'fixtures/repo-ops'
$AuditScript = Join-Path $RepoRoot '.cursor/skills/1c-repository-manage/tools/1c-repo-ops/scripts/repo-history-audit.ps1'

foreach ($required in @($AuditScript, $FixturesDir)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Missing prerequisite: $required" }
}

# ---------------------------------------------------------------- infrastructure

$script:Cases    = @()
$script:Failures = @()

function Register-Case([string]$Name, [scriptblock]$Body) {
    $script:Cases += [pscustomobject]@{ Name = $Name; Body = $Body }
}

function Fail([string]$Message) { throw [System.Exception]::new($Message) }

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { Fail $Message }
}

function Assert-Equal($Expected, $Actual, [string]$What) {
    if ("$Expected" -ne "$Actual") { Fail "$What : expected [$Expected], got [$Actual]" }
}

function Assert-Contains([string]$Text, [string]$Needle, [string]$What) {
    if (-not $Text -or -not $Text.Contains($Needle)) { Fail "$What : output does not contain [$Needle]`n----`n$Text" }
}

function Assert-NotContains([string]$Text, [string]$Needle, [string]$What) {
    if ($Text -and $Text.Contains($Needle)) { Fail "$What : output unexpectedly contains [$Needle]" }
}

function Invoke-Audit([string]$WorkDir, [string[]]$ToolArgs) {
    $stdout = [System.IO.Path]::GetTempFileName()
    $stderr = [System.IO.Path]::GetTempFileName()
    try {
        $psArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$AuditScript`"")
        foreach ($a in $ToolArgs) {
            if ($a -match '\s') { $psArgs += "`"$a`"" } else { $psArgs += $a }
        }
        $psExe = if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) { Join-Path $PSHOME 'pwsh' } else { 'powershell.exe' }
        $proc = Start-Process -FilePath $psExe -ArgumentList $psArgs `
            -WorkingDirectory $WorkDir -NoNewWindow -Wait -PassThru `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        return [pscustomobject]@{
            ExitCode = $proc.ExitCode
            Out      = (Get-Content -LiteralPath $stdout -Raw -Encoding UTF8)
            Err      = (Get-Content -LiteralPath $stderr -Raw -Encoding UTF8)
        }
    } finally {
        Remove-Item -LiteralPath $stdout, $stderr -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- cases

Register-Case 'audit: offline TXT report detects empty comment, missing ticket, deletions, consecutive different authors, mass exclusion and approved tasks' {
    param($Work)
    $rep = Join-Path $FixturesDir 'report-history-audit.txt'
    $approved = Join-Path $Work 'approved.txt'
    [System.IO.File]::WriteAllText($approved, "COM-1`nCOM-3`nCOM-9`n", (New-Object System.Text.UTF8Encoding($false)))
    $mdOut = Join-Path $Work 'audit.md'

    $r = Invoke-Audit $Work @('-ReportFile', $rep, '-MassThreshold', '5', '-ApprovedTasksFile', $approved, '-MarkdownOut', $mdOut, '-Json')
    Assert-Equal 0 $r.ExitCode "offline audit exit code: $($r.Out) $($r.Err)"
    $json = $r.Out | ConvertFrom-Json
    Assert-Equal 'txt' $json.format 'detected TXT format'
    Assert-Equal 6 $json.versionCount 'all 6 versions parsed'
    $rules = @($json.findings | ForEach-Object { $_.rule })
    Assert-True ($rules -contains 'empty_comment') 'v1 empty comment flagged'
    Assert-True ($rules -contains 'missing_ticket') 'v4 missing ticket flagged'
    Assert-True ($rules -contains 'deleted_objects') 'v5 deleted object flagged'
    Assert-True ($rules -contains 'different_authors_consecutive') 'consecutive different authors on module B flagged'
    Assert-True ($rules -contains 'unapproved_ticket') 'COM-2 unapproved flagged'
    Assert-True ($rules -contains 'missing_approved_ticket') 'COM-9 missing approved flagged'
    Assert-Equal 1 $json.noticeCount 'v1 mass version recorded as notice'
    $modA = [regex]::Unescape('\u041e\u0431\u0449\u0438\u0439\u041c\u043e\u0434\u0443\u043b\u044c.\u0410')
    $modB = [regex]::Unescape('\u041e\u0431\u0449\u0438\u0439\u041c\u043e\u0434\u0443\u043b\u044c.\u0411')
    $authorFindings = @($json.findings | Where-Object { $_.rule -eq 'different_authors_consecutive' })
    Assert-Equal 1 $authorFindings.Count 'only module B has consecutive different authors (v1 mass excluded, module A is single author)'
    Assert-Equal $modB $authorFindings[0].object 'module B flagged'
    Assert-NotContains $authorFindings[0].message $modA 'module A not falsely flagged'
    Assert-True (Test-Path -LiteralPath $mdOut) 'markdown report created'
    $mdText = [System.IO.File]::ReadAllText($mdOut, [System.Text.Encoding]::UTF8)
    Assert-Contains $mdText '| COM-1 | v2, v3 |' 'tickets table in markdown'

    $rFail = Invoke-Audit $Work @('-ReportFile', $rep, '-FailOnFindings')
    Assert-Equal 2 $rFail.ExitCode '-FailOnFindings returns exit 2 when findings exist'
}

Register-Case 'audit: MXL format handles escaped quotes, empty comment cells and consecutive authors' {
    param($Work)
    $rep = Join-Path $FixturesDir 'report-history-audit.mxl'
    $r = Invoke-Audit $Work @('-ReportFile', $rep, '-Json')
    Assert-Equal 0 $r.ExitCode "mxl audit exit code: $($r.Out) $($r.Err)"
    $json = $r.Out | ConvertFrom-Json
    Assert-Equal 'mxl' $json.format 'detected MXL format'
    Assert-Equal 2 $json.versionCount '2 MXL versions parsed'
    $q = [string][char]34
    Assert-Contains $json.versions[0].comment ('TASK-10 ' + $q) 'unescaped doubled quotes in MXL comment'
    $rules = @($json.findings | ForEach-Object { $_.rule })
    Assert-True ($rules -contains 'empty_comment') 'v11 empty {1,0} comment detected'
    Assert-True ($rules -contains 'deleted_objects') 'v10 deletion detected'
    Assert-True ($rules -contains 'different_authors_consecutive') 'v10->v11 consecutive author switch detected'
}

Register-Case 'audit: TXT comment lines resembling object section headers do not truncate comment' {
    param($Work)
    $rep = Join-Path $Work 'comment-sections.txt'
    $txt = @(
        ([regex]::Unescape('\u041e\u0442\u0447\u0435\u0442 \u043f\u043e \u0432\u0435\u0440\u0441\u0438\u044f\u043c \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0430:') + "`tC:\Repo")
        ''
        ([regex]::Unescape('\u0412\u0435\u0440\u0441\u0438\u044f:') + "`t12")
        ([regex]::Unescape('\u0412\u0435\u0440\u0441\u0438\u044f \u043a\u043e\u043d\u0444\u0438\u0433\u0443\u0440\u0430\u0446\u0438\u0438:') + "`t")
        ([regex]::Unescape('\u041f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c:') + "`t" + [regex]::Unescape('\u0410\u0432\u0442\u043e\u0440 \u0410'))
        ([regex]::Unescape('\u0414\u0430\u0442\u0430 \u0441\u043e\u0437\u0434\u0430\u043d\u0438\u044f:') + "`t07.12.2026")
        ([regex]::Unescape('\u0412\u0440\u0435\u043c\u044f \u0441\u043e\u0437\u0434\u0430\u043d\u0438\u044f:') + "`t10:00:00")
        ([regex]::Unescape('\u041a\u043e\u043c\u043c\u0435\u043d\u0442\u0430\u0440\u0438\u0439:'))
        ([regex]::Unescape('\u0418\u0437\u043c\u0435\u043d\u0435\u043d\u044b:'))
        '  - detail 1'
        ('  ' + [regex]::Unescape('\u0423\u0434\u0430\u043b\u0435\u043d\u044b:'))
        '  - detail 2'
        ('  ' + [regex]::Unescape('\u0418\u0437\u043c\u0435\u043d\u0435\u043d\u044b 2'))
        '  - detail 3'
        ("`t" + [regex]::Unescape('\u0423\u0434\u0430\u043b\u0435\u043d\u044b') + "`t1")
        ("`tnot-an-object")
        'COM-42: real ticket after fake section headers'
        ''
        ("`t" + [regex]::Unescape('\u0418\u0437\u043c\u0435\u043d\u0435\u043d\u044b') + "`t1")
        ("`t" + [regex]::Unescape('\u041e\u0431\u0449\u0438\u0439\u041c\u043e\u0434\u0443\u043b\u044c.\u0410'))
    ) -join "`r`n"
    [System.IO.File]::WriteAllText($rep, $txt, (New-Object System.Text.UTF8Encoding($true)))

    $r = Invoke-Audit $Work @('-ReportFile', $rep, '-Json', '-FailOnFindings')
    Assert-Equal 0 $r.ExitCode "expected zero findings (exit 0), got $($r.ExitCode): $($r.Out) $($r.Err)"
    $json = $r.Out | ConvertFrom-Json
    Assert-Equal 1 $json.versionCount 'single version parsed'
    Assert-Equal 0 $json.findingCount 'no false missing_ticket or deleted_objects'
    Assert-Contains $json.versions[0].comment 'COM-42: real ticket after fake section headers' 'ticket preserved in full comment'
    $objs = @($json.versions[0].objects)
    Assert-Equal 1 $objs.Count 'only real modified object counted'
    $modA = [regex]::Unescape('\u041e\u0431\u0449\u0438\u0439\u041c\u043e\u0434\u0443\u043b\u044c.\u0410')
    Assert-Equal $modA $objs[0].name 'real object name parsed'
    Assert-Equal '~' $objs[0].kind 'real object kind is modified'
}

Register-Case 'audit: a file that is not a repository report fails with exit 1' {
    param($Work)
    $junk = Join-Path $Work 'junk.txt'
    [System.IO.File]::WriteAllText($junk, 'not a repository report', (New-Object System.Text.UTF8Encoding($false)))
    $rJunk = Invoke-Audit $Work @('-ReportFile', $junk)
    Assert-Equal 1 $rJunk.ExitCode 'unrecognized report fails with exit 1'
}

# ---------------------------------------------------------------- run

$root = Join-Path ([System.IO.Path]::GetTempPath()) ("1c-rules-audit-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $root -Force | Out-Null
Write-Host "Work dir: $root" -ForegroundColor DarkGray
Write-Host ''

$index = 0
foreach ($case in $script:Cases) {
    if ($case.Name -notlike $Filter) { continue }
    $index++
    $work = Join-Path $root ("case{0:d2}" -f $index)
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    try {
        & $case.Body $work
        Write-Host "[PASS] $($case.Name)" -ForegroundColor Green
    } catch {
        $script:Failures += "$($case.Name): $($_.Exception.Message)"
        Write-Host "[FAIL] $($case.Name)" -ForegroundColor Red
        Write-Host "       $($_.Exception.Message)" -ForegroundColor Red
    }
}

Write-Host ''
if ($index -eq 0) {
    Write-Host "No case matched filter '$Filter'." -ForegroundColor Yellow
    exit 1
}
if ($script:Failures.Count -eq 0) {
    Write-Host "$index/$index passed." -ForegroundColor Green
    if (-not $KeepWorkDir) { Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue }
    exit 0
}
Write-Host "$($index - $script:Failures.Count)/$index passed, $($script:Failures.Count) failed." -ForegroundColor Red
Write-Host "Work dir kept for inspection: $root" -ForegroundColor Yellow
exit 1
