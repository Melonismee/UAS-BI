$ErrorActionPreference = 'Stop'
$environmentPath = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
if (!(Test-Path -LiteralPath $environmentPath)) {
    throw 'Siapkan dahulu .env proyek melalui scripts/setup.ps1.'
}

$previous = [System.IO.File]::ReadAllText($environmentPath)
$content = $previous
foreach ($key in @('NHG_MINIO_ROOT_PASSWORD', 'NHG_MINIO_PIPELINE_PASSWORD')) {
    if ($content -notmatch "(?m)^$key=\S+\r?$") {
        $bytes = New-Object byte[] 32
        $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
        $password = [Convert]::ToHexString($bytes).ToLowerInvariant()
        $content = ($content -replace "(?m)^$key=[ \t]*\r?\n?", '').TrimEnd() + "`n$key=$password`n"
    }
}
if ($content -cne $previous) {
    [System.IO.File]::WriteAllText($environmentPath, $content)
}
Write-Output 'Kredensial lokal MinIO siap di .env.'
