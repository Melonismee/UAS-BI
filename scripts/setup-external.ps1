param([Parameter(Mandatory)][string]$SourceFolder, [switch]$ApiOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$target = Join-Path $projectRoot 'data/input/external'
New-Item -ItemType Directory -Path $target -Force | Out-Null
foreach ($name in @('open_meteo_weather.csv', 'nager_date_holidays_pt.csv', 'ET2015_b.zip', 'ET_2016.zip', 'ET_2017.zip')) {
    if ($ApiOnly -and $name.EndsWith('.csv')) { continue }
    $source = Join-Path $SourceFolder $name
    $destination = Join-Path $target $name
    if (!(Test-Path -LiteralPath $source)) { throw "Sumber tidak ditemukan: $source" }
    if (Test-Path -LiteralPath $destination) {
        if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $destination).Hash) {
            throw "Versi input berbeda: $name. Periksa sebelum mengganti."
        }
    } else {
        Copy-Item -LiteralPath $source -Destination $destination
    }
    Write-Output "Siap: $name"
}
