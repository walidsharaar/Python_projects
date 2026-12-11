<#
.SYNOPSIS
    Terminradar task runner (Windows PowerShell 5.1 / PowerShell 7).

.EXAMPLE
    .\run.ps1 setup        # venv + packages + .env from template
    .\run.ps1 sql-up       # start SQL Server 2022 in Docker
    .\run.ps1 all          # generate data, deploy database, import, show status
    .\run.ps1 test         # lint + unit tests
    .\run.ps1 it           # integration tests against the database
    .\run.ps1 demo         # live demo: renamed column -> rejected -> alias -> reprocess
    .\run.ps1 demo-clean   # remove the demo file and its alias
    .\run.ps1 reset        # drop the database (asks first)
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("setup", "sql-up", "sql-down", "generate", "deploy", "import", "status",
                 "all", "test", "it", "demo", "demo-clean", "reset", "help")]
    [string]$Task = "help"
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Invoke-Step([string]$Title, [scriptblock]$Block) {
    Write-Host "`n==> $Title" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Block
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "$Title failed (exit $LASTEXITCODE)" }
}

function Invoke-Py([string[]]$PyArgs) {
    $env:PYTHONPATH = Join-Path $PSScriptRoot "src"
    & $Python @PyArgs
}

function Invoke-Sql([string]$Query) {
    # small helper for demo steps; uses the same .env settings as the Python code
    Invoke-Py @("-c", @"
from terminradar import db
from terminradar.config import get_settings
with db.connect(get_settings(), autocommit=True) as c:
    c.execute('''$Query''')
"@)
}

switch ($Task) {
    "setup" {
        Invoke-Step "create virtual environment" { if (-not (Test-Path .venv)) { python -m venv .venv } }
        Invoke-Step "install packages" { & $Python -m pip install --quiet --upgrade pip; & $Python -m pip install --quiet -r requirements-dev.txt }
        if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "created .env from template - check the password/server" -ForegroundColor Yellow }
    }
    "sql-up"   { Invoke-Step "start SQL Server (Docker)" { docker compose up -d } }
    "sql-down" { Invoke-Step "stop SQL Server (Docker)"  { docker compose down } }
    "generate" { Invoke-Step "generate sample data" { Invoke-Py @("scripts\generate_sample_data.py") } }
    "deploy"   { Invoke-Step "deploy database objects" { Invoke-Py @("-m", "terminradar", "deploy-db") } }
    "import"   { Invoke-Step "import new files" { Invoke-Py @("-m", "terminradar", "import") } }
    "status"   { Invoke-Step "processing status" { Invoke-Py @("-m", "terminradar", "status") } }
    "all" {
        Invoke-Step "generate sample data" { Invoke-Py @("scripts\generate_sample_data.py") }
        Invoke-Step "deploy database objects" { Invoke-Py @("-m", "terminradar", "deploy-db") }
        Invoke-Step "import new files" { Invoke-Py @("-m", "terminradar", "import") }
    }
    "test" {
        Invoke-Step "ruff (lint)" { & $Python -m ruff check . }
        Invoke-Step "pytest (unit)" { Invoke-Py @("-m", "pytest", "-q", "-m", "not integration") }
    }
    "it" {
        $env:TERMINRADAR_IT = "1"
        Invoke-Step "pytest (integration, real SQL Server)" { Invoke-Py @("-m", "pytest", "-v", "-m", "integration") }
    }
    "demo" {
        Invoke-Step "1/4 business unit delivers KW50 with a renamed column" { Invoke-Py @("scripts\make_demo_file.py") }
        Invoke-Step "2/4 import -> KW50 is REJECTED with a clear reason" { Invoke-Py @("-m", "terminradar", "import") }
        Read-Host "`nShow the F03 finding, then press Enter to add the alias"
        Invoke-Step "3/4 add alias 'Termin Ende' -> planned_end (no code change)" {
            Invoke-Sql "INSERT INTO ref.column_alias (entity, alias, target_column) SELECT 'PLANNING', N'Termin Ende', 'planned_end' WHERE NOT EXISTS (SELECT 1 FROM ref.column_alias WHERE entity = 'PLANNING' AND alias = N'Termin Ende');"
        }
        Invoke-Step "4/4 reprocess from the landed raw cells -> KW50 RELEASED" { Invoke-Py @("-m", "terminradar", "reprocess") }
        Write-Host "`nNow refresh Power BI: KW50 is 'Aktueller Stand', P-2026-003 slipped another 20 days." -ForegroundColor Green
    }
    "demo-clean" {
        Invoke-Step "remove demo file" { Invoke-Py @("scripts\make_demo_file.py", "--remove") }
        Write-Host "Database still contains KW50. For a clean slate: .\run.ps1 reset; .\run.ps1 all" -ForegroundColor Yellow
    }
    "reset" {
        $answer = Read-Host "Drop the database completely? Type YES"
        if ($answer -ne "YES") { Write-Host "cancelled"; break }
        Invoke-Py @("-c", @"
from terminradar import db
from terminradar.config import get_settings
s = get_settings()
with db.connect(s, database='master', autocommit=True) as c:
    c.execute(f"IF DB_ID(N'{s.sql_database}') IS NOT NULL BEGIN ALTER DATABASE [{s.sql_database}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{s.sql_database}]; END")
print('dropped')
"@)
    }
    default { Get-Help $PSCommandPath -Detailed | Select-Object -ExpandProperty examples | Out-String | Write-Host }
}


