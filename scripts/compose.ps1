$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$dockerCommand = Get-Command docker -ErrorAction SilentlyContinue
if ($dockerCommand) {
    $dockerExecutable = $dockerCommand.Source
} else {
    $dockerCandidates = @(
        "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe",
        "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe"
    )
    $dockerExecutable = $dockerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (!$dockerExecutable) { throw 'Docker CLI tidak ditemukan. Instal Docker Desktop dan buka kembali PowerShell.' }
$dockerDirectory = Split-Path -Parent $dockerExecutable
$env:PATH = "$dockerDirectory;$env:PATH"
Push-Location $projectRoot
try {
    & $dockerExecutable compose @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose gagal dengan kode $LASTEXITCODE" }
} finally {
    Pop-Location
}
