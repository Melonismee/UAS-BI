param(
    [string]$HotelSource = 'C:\Teknologi Informasi\Semester 5\BI\UAS BI\hotel.csv\hotel.csv'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
foreach ($folder in @('data/input', 'data/raw', 'logs', 'outputs', 'backups', 'dags', 'models', 'dashboard')) {
    New-Item -ItemType Directory -Path (Join-Path $projectRoot $folder) -Force | Out-Null
}
$environmentPath = Join-Path $projectRoot '.env'
if (!(Test-Path -LiteralPath $environmentPath)) {
    $settings = @('NHG_DB_PORT=55432')
    foreach ($key in @('NHG_ADMIN_PASSWORD', 'NHG_PIPELINE_PASSWORD', 'NHG_READER_PASSWORD')) {
        $randomBytes = New-Object byte[] 32
        $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $generator.GetBytes($randomBytes)
        $generator.Dispose()
        $password = [Convert]::ToHexString($randomBytes).ToLowerInvariant()
        $settings += "$key=$password"
    }
    [System.IO.File]::WriteAllLines($environmentPath, $settings)
}
$destination = Join-Path $projectRoot 'data/input/hotel.csv'
if (!(Test-Path -LiteralPath $HotelSource)) { throw "Sumber tidak ditemukan: $HotelSource" }
if (Test-Path -LiteralPath $destination) {
    if ((Get-FileHash -LiteralPath $HotelSource).Hash -ne (Get-FileHash -LiteralPath $destination).Hash) {
        throw 'File input sudah ada dengan isi berbeda. Tinjau versi sumber sebelum menggantinya.'
    }
} else {
    Copy-Item -LiteralPath $HotelSource -Destination $destination
}
Write-Output 'Folder, konfigurasi lokal, dan salinan input hotel siap.'
<<<<<<< HEAD
& "$PSScriptRoot\setup-minio.ps1"
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
Get-FileHash -LiteralPath $destination -Algorithm SHA256 | Select-Object Algorithm, Hash
