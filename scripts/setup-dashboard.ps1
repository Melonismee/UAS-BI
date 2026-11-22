$ErrorActionPreference = 'Stop'
& "$PSScriptRoot\compose.ps1" up -d --wait postgres
& "$PSScriptRoot\compose.ps1" exec -T postgres psql -U nhg_pipeline -d nhg -v ON_ERROR_STOP=1 -f /opt/nhg/sql/004_dashboard.sql
& "$PSScriptRoot\compose.ps1" --profile dashboard build dashboard
& "$PSScriptRoot\compose.ps1" --profile dashboard up -d --wait dashboard
