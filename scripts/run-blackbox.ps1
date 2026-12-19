<#
.SYNOPSIS
    Menjalankan pengujian Black Box NHG (22 skenario: BB-01 s.d. BB-22).

.EXAMPLE
    ./scripts/run-blackbox.ps1 -Mode apptest
    ./scripts/run-blackbox.ps1 -Mode playwright
    ./scripts/run-blackbox.ps1 -Mode playwright -Headed -SlowMo 300
#>
param(
    [ValidateSet("apptest", "playwright")]
    [string]$Mode = "apptest",
    [string]$Url = "http://localhost:8502",
    [switch]$Headed,
    [int]$SlowMo = 0
)

$ErrorActionPreference = "Stop"

if ($Mode -eq "apptest") {
    Write-Host "Menjalankan Black Box Suite (BB-01..BB-22) di dalam container dashboard..." -ForegroundColor Cyan
    docker compose --profile dashboard exec -T dashboard python -m dashboard.blackbox_suite
    exit $LASTEXITCODE
}

Write-Host "Menjalankan Black Box E2E Playwright (BB-01..BB-22) pada $Url..." -ForegroundColor Cyan
$argsList = @("scripts/blackbox_playwright.py", "--url", $Url, "--out", "outputs/blackbox")
if ($Headed) { $argsList += "--headed" }
if ($SlowMo -gt 0) { $argsList += @("--slow-mo", "$SlowMo") }
python @argsList
exit $LASTEXITCODE
