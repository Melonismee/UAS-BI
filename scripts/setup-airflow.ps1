$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentPath = Join-Path $projectRoot '.env'
if (!(Test-Path -LiteralPath $environmentPath)) { throw 'Jalankan scripts/setup.ps1 terlebih dahulu.' }
$content = [System.IO.File]::ReadAllText($environmentPath)
foreach ($key in @('NHG_AIRFLOW_DB_PASSWORD','NHG_AIRFLOW_JWT_SECRET','NHG_AIRFLOW_WEB_PASSWORD','NHG_AIRFLOW_FERNET_KEY')) {
    if ($content -notmatch "(?m)^$key=.+") {
        $randomBytes = New-Object byte[] 32
        $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $generator.GetBytes($randomBytes)
        $generator.Dispose()
        if ($key -eq 'NHG_AIRFLOW_FERNET_KEY') {
            $value = [Convert]::ToBase64String($randomBytes).Replace('+','-').Replace('/','_')
        } else {
            $value = [Convert]::ToHexString($randomBytes).ToLowerInvariant()
        }
        $content = $content.TrimEnd() + "`n$key=$value`n"
    }
}
[System.IO.File]::WriteAllText($environmentPath, $content)
$password = [regex]::Match($content,'(?m)^NHG_AIRFLOW_WEB_PASSWORD=(.+)$').Groups[1].Value.Trim()
$configFolder = Join-Path $projectRoot 'config/airflow'
New-Item -ItemType Directory -Path $configFolder -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $projectRoot 'logs/airflow') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $projectRoot 'outputs/orchestration') -Force | Out-Null
$authFile = Join-Path $configFolder 'passwords.json'
[System.IO.File]::WriteAllText($authFile, (@{nhg=$password} | ConvertTo-Json -Compress))
Write-Output 'Konfigurasi Airflow siap. Login nhg; password tersedia pada NHG_AIRFLOW_WEB_PASSWORD di .env.'
