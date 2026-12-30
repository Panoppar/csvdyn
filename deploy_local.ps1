#Requires -Version 5.1
<#
.SYNOPSIS
    One-shot local deployment for the csvdyn stack: checks/installs
    missing prerequisites (Docker Desktop, Python), brings up the
    data_platform docker stack (MySQL / SeaweedFS / upload-web /
    pipeline / Metabase), runs the Metabase setup script (dashboards +
    staff account + homepage), and prepares the offline csvdyn
    transformer (Phase 1, no network access) to run locally.

.DESCRIPTION
    Safe to re-run. Every step checks before acting:
      - an existing data_platform\.env is never overwritten or re-read
        for its secrets -- they stay whatever they already are;
      - `docker compose up -d` is idempotent;
      - metabase\setup_metabase.py resets Metabase's own dashboards/
        questions only, never touches MySQL bronze/silver/gold data,
        and never resets an existing staff account's password.
    The one exception is -Fresh, which is explicitly destructive by
    design -- see .PARAMETER Fresh.

.PARAMETER BuildExe
    Also package the offline transformer as a one-folder Windows exe
    via build_windows.ps1 (slower -- installs PyInstaller + runs the
    test suite). Without this switch, the transformer instead runs
    straight from the venv this script creates: `python -m csvdyn.gui`.

.PARAMETER Fresh
    DESTRUCTIVE. Empties every table in the bronze/silver/gold MySQL
    databases (plus bronze.ingestion_log, so previously-uploaded files
    can be re-uploaded) before bringing the stack up -- use this when
    you want the dashboards to reflect ONLY real data you're about to
    upload, not mixed in with whatever mock/test data is already there.
    Bronze is append-only by design (see data_platform/README.md), so
    without this, uploading real files adds to existing data rather
    than replacing it. Prompts for an explicit "yes" before doing
    anything. Metabase's own dashboards/questions are a separate
    database and are never touched by this -- they'll just show empty
    results until new data is uploaded.

.NOTES
    Installing Docker Desktop (when missing) needs admin rights and,
    on a machine where WSL2/virtualization isn't enabled yet, a
    restart before it can run. If this script tells you to restart and
    re-run, do that -- every step above is safe to repeat.
#>

param(
    [switch]$BuildExe,
    [switch]$Fresh
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Write-Step([string]$msg) {
    Write-Host ""
    Write-Host "== $msg ==" -ForegroundColor Cyan
}

function Test-CommandExists([string]$name) {
    [bool](Get-Command $name -ErrorAction SilentlyContinue)
}

function New-RandomSecret([int]$Length = 32) {
    $chars = (48..57) + (65..90) + (97..122)  # 0-9 A-Z a-z
    -join (1..$Length | ForEach-Object { [char](Get-Random -InputObject $chars) })
}

Write-Host "csvdyn -- all-in-one local deploy" -ForegroundColor Green

# ---------------------------------------------------------------------
# 1. Docker Desktop (engine + compose v2 plugin)
# ---------------------------------------------------------------------
Write-Step "Checking Docker"
if (-not (Test-CommandExists "docker")) {
    Write-Host "Docker was not found on this machine."
    if (Test-CommandExists "winget") {
        Write-Host "Installing Docker Desktop via winget (downloads ~600 MB)..."
        winget install -e --id Docker.DockerDesktop --accept-source-agreements --accept-package-agreements
    } else {
        $installerUrl = "https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe"
        $installerPath = Join-Path $env:TEMP "DockerDesktopInstaller.exe"
        Write-Host "winget isn't available -- downloading the Docker Desktop installer from $installerUrl to $installerPath (~600 MB)..."
        Invoke-WebRequest -Uri $installerUrl -OutFile $installerPath
        Write-Host "Running the installer silently (accept the UAC/admin prompt if shown)..."
        Start-Process -FilePath $installerPath -ArgumentList @("install", "--quiet", "--accept-license") -Wait
    }
    Write-Host ""
    Write-Host "Docker Desktop was just installed." -ForegroundColor Yellow
    Write-Host "Restart this machine if Windows asks you to, then start Docker Desktop once (first launch needs to finish its own setup), and re-run this script." -ForegroundColor Yellow
    exit 1
}

docker info 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Docker is installed but not running -- start Docker Desktop, wait until it says 'running', then re-run this script."
}
Write-Host "Docker OK: $(docker --version)"

docker compose version 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "The 'docker compose' (v2) plugin was not found -- update Docker Desktop, which ships it by default."
}

# ---------------------------------------------------------------------
# 2. Python 3.10+ (runs setup_metabase.py and the offline transformer)
# ---------------------------------------------------------------------
Write-Step "Checking Python"
$pythonCmd = $null
foreach ($candidate in @("python", "py")) {
    if (Test-CommandExists $candidate) {
        $verOutput = (& $candidate --version) 2>&1
        if ($verOutput -match "Python 3\.(\d+)" -and [int]$Matches[1] -ge 10) {
            $pythonCmd = $candidate
            break
        }
    }
}
if (-not $pythonCmd) {
    Write-Host "Python 3.10+ was not found on this machine."
    if (Test-CommandExists "winget") {
        Write-Host "Installing Python via winget..."
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
    } else {
        $pyUrl = "https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe"
        $pyInstallerPath = Join-Path $env:TEMP "python-3.12.7-amd64.exe"
        Write-Host "winget isn't available -- downloading the Python 3.12 installer from $pyUrl to $pyInstallerPath (~25 MB)..."
        Invoke-WebRequest -Uri $pyUrl -OutFile $pyInstallerPath
        Start-Process -FilePath $pyInstallerPath -ArgumentList @("/quiet", "InstallAllUsers=0", "PrependPath=1") -Wait
    }
    Write-Host ""
    Write-Host "Python was just installed." -ForegroundColor Yellow
    Write-Host "Open a NEW terminal window (so PATH refreshes) and re-run this script." -ForegroundColor Yellow
    exit 1
}
Write-Host "Python OK: $(& $pythonCmd --version)"

# ---------------------------------------------------------------------
# 3. data_platform\.env -- generate real secrets, but only the first time
# ---------------------------------------------------------------------
Write-Step "Preparing data_platform\.env"
$envExamplePath = Join-Path $root "data_platform\.env.example"
$envPath = Join-Path $root "data_platform\.env"
$uploadSecretForDisplay = $null
if (-not (Test-Path $envPath)) {
    Write-Host "No data_platform\.env yet -- generating one with fresh random secrets (gitignored; never committed)..."
    $content = Get-Content $envExamplePath -Raw
    $uploadSecretForDisplay = New-RandomSecret 24
    # Longer, more specific placeholders MUST be replaced before shorter
    # ones that are their prefix (e.g. "changeme-pipeline-access-key"
    # contains "changeme-pipeline") -- order below is deliberate.
    $replacements = [ordered]@{
        "changeme-pipeline-access-key" = New-RandomSecret 20
        "changeme-pipeline-secret-key" = New-RandomSecret 32
        "changeme-upload-access-key"   = New-RandomSecret 20
        "changeme-upload-secret-key"   = New-RandomSecret 32
        "changeme-root"                = New-RandomSecret 24
        "changeme-pipeline"             = New-RandomSecret 24
        "changeme-metabase"             = New-RandomSecret 24
        "changeme-admin"                = New-RandomSecret 24
        "changeme-shared-secret"        = $uploadSecretForDisplay
    }
    foreach ($key in $replacements.Keys) {
        $content = $content.Replace($key, $replacements[$key])
    }
    Set-Content -Path $envPath -Value $content -NoNewline -Encoding utf8
    Write-Host "Wrote data_platform\.env."
} else {
    Write-Host "data_platform\.env already exists -- leaving it as-is."
}

# ---------------------------------------------------------------------
# 4. Build and start the stack
# ---------------------------------------------------------------------
Write-Step "Building and starting the data_platform stack"
Push-Location (Join-Path $root "data_platform")
try {
    docker compose build
    docker compose up -d
} finally {
    Pop-Location
}

Write-Step "Waiting for MySQL to report healthy"
$deadline = (Get-Date).AddMinutes(5)
$mysqlStatus = $null
do {
    Start-Sleep -Seconds 3
    $mysqlStatus = (docker inspect --format "{{.State.Health.Status}}" csvdyn-platform-mysql-1 2>$null)
} while ($mysqlStatus -ne "healthy" -and (Get-Date) -lt $deadline)
if ($mysqlStatus -ne "healthy") {
    throw "MySQL did not report healthy within 5 minutes -- check 'docker compose logs mysql' from data_platform\."
}
Write-Host "MySQL is healthy."

Write-Step "Waiting for Metabase to respond"
$deadline = (Get-Date).AddMinutes(3)
$metabaseUp = $false
do {
    Start-Sleep -Seconds 3
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:3000/api/health" -TimeoutSec 5
        if ($resp.status -eq "ok") { $metabaseUp = $true }
    } catch {}
} while (-not $metabaseUp -and (Get-Date) -lt $deadline)
if (-not $metabaseUp) {
    throw "Metabase did not become healthy within 3 minutes -- check 'docker compose logs metabase' from data_platform\."
}
Write-Host "Metabase is up."

# ---------------------------------------------------------------------
# 4b. -Fresh: empty bronze/silver/gold so only newly-uploaded (real)
#     data shows up -- see .PARAMETER Fresh above for why this exists.
# ---------------------------------------------------------------------
if ($Fresh) {
    Write-Step "Fresh data reset (-Fresh)"
    Write-Host "This empties EVERY table in bronze, silver, and gold, AND deletes every file already sitting in SeaweedFS's incoming/ bucket (all mock/test/real data uploaded so far), so the dashboards start from zero. It does NOT touch Metabase's own dashboards/questions, and does NOT remove any .env secrets or containers." -ForegroundColor Yellow
    $confirmation = Read-Host "Type 'yes' to continue, anything else to skip"
    if ($confirmation -ne "yes") {
        Write-Host "Skipped -- no data was cleared."
    } else {
        $rootPwLine = (Get-Content $envPath | Where-Object { $_ -match '^MYSQL_ROOT_PASSWORD=' })
        if (-not $rootPwLine) {
            throw "Could not find MYSQL_ROOT_PASSWORD in data_platform\.env -- aborting -Fresh without touching any data."
        }
        $rootPw = $rootPwLine -replace '^MYSQL_ROOT_PASSWORD=', ''

        Push-Location (Join-Path $root "data_platform")
        try {
            # MUST run before the MySQL truncate below, not after: the
            # pipeline's poll loop treats any file still sitting in
            # SeaweedFS's incoming/ bucket as unseen the instant
            # bronze.ingestion_log is cleared (that's the only place
            # "already ingested" is tracked), and will silently
            # re-ingest it on its next ~20s poll -- undoing the reset.
            # Confirmed happen this way the first time this ran.
            $clearSeaweedPy = @'
import boto3, os
s3 = boto3.client("s3", endpoint_url=os.environ["SEAWEEDFS_S3_ENDPOINT"],
    aws_access_key_id=os.environ["SEAWEEDFS_PIPELINE_ACCESS_KEY"],
    aws_secret_access_key=os.environ["SEAWEEDFS_PIPELINE_SECRET_KEY"])
bucket = os.environ["UPLOAD_BUCKET"]
paginator = s3.get_paginator("list_objects_v2")
keys = []
for page in paginator.paginate(Bucket=bucket, Prefix="incoming/"):
    for obj in page.get("Contents", []):
        keys.append({"Key": obj["Key"]})
if keys:
    for i in range(0, len(keys), 1000):
        s3.delete_objects(Bucket=bucket, Delete={"Objects": keys[i:i + 1000]})
print(f"deleted {len(keys)} object(s) from SeaweedFS incoming/")
'@
            $clearSeaweedPy | docker compose exec -T pipeline python3 -
            if ($LASTEXITCODE -ne 0) {
                throw "Could not clear SeaweedFS's incoming/ bucket -- check 'docker compose logs pipeline'/'docker compose logs seaweedfs'. No data was cleared."
            }

            # gold.dim_hour is a static 0-23 reference table (not
            # patient data -- see pipeline/sql/gold/02_dim_hour.sql),
            # excluded so the hourly chart doesn't go blank until the
            # next full pipeline rebuild repopulates it.
            $listSql = "SELECT CONCAT('TRUNCATE TABLE ', table_schema, '.', table_name, ';') FROM information_schema.tables WHERE table_schema IN ('bronze','silver','gold') AND NOT (table_schema='gold' AND table_name='dim_hour');"
            $truncateStatements = docker compose exec -T mysql mysql -uroot "-p$rootPw" -N -e $listSql
            if ($LASTEXITCODE -ne 0) {
                throw "Could not list bronze/silver/gold tables -- check 'docker compose logs mysql'. No data was cleared."
            }
            if (-not $truncateStatements) {
                Write-Host "No bronze/silver/gold tables exist yet -- nothing to clear."
            } else {
                $tableCount = ($truncateStatements | Measure-Object).Count
                $combinedSql = ($truncateStatements -join "`n")
                $combinedSql | docker compose exec -T mysql mysql -uroot "-p$rootPw"
                if ($LASTEXITCODE -ne 0) {
                    throw "Truncation failed partway through -- check 'docker compose logs mysql' for which tables were affected."
                }
                Write-Host "Cleared $tableCount table(s) across bronze/silver/gold (dim_hour left intact)."
                Write-Host "Dashboards will show empty/zero until you upload new (real) data through http://localhost:8080."
            }
        } finally {
            Pop-Location
        }
    }
}

# ---------------------------------------------------------------------
# 5. Offline transformer (csvdyn) -- local venv, runtime deps only
# ---------------------------------------------------------------------
Write-Step "Setting up the offline transformer (csvdyn)"
$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $pythonCmd -m venv (Join-Path $root ".venv")
}
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r (Join-Path $root "requirements.lock") --quiet
Write-Host "csvdyn venv ready: $venvPython"

if ($BuildExe) {
    Write-Step "Packaging csvdyn as a Windows exe (-BuildExe)"
    & (Join-Path $root "build_windows.ps1")
}

# ---------------------------------------------------------------------
# 6. Metabase content: dashboards + staff account + homepage
# ---------------------------------------------------------------------
Write-Step "Running Metabase setup (dashboards, staff account, homepage)"
Push-Location (Join-Path $root "data_platform")
try {
    & $venvPython "metabase\setup_metabase.py"
} finally {
    Pop-Location
}

# ---------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------
Write-Step "Deploy complete"
Write-Host "Metabase:    http://localhost:3000"
Write-Host "  admin login: admin@csvdyn.local -- password is METABASE_ADMIN_PASSWORD in data_platform\.env"
Write-Host "  staff login: staff@csvdyn.local -- password was printed ONCE above by setup_metabase.py on its first run; not stored anywhere"
Write-Host "Upload page: http://localhost:8080"
if ($uploadSecretForDisplay) {
    Write-Host "  shared secret (just generated): $uploadSecretForDisplay"
} else {
    Write-Host "  shared secret: see UPLOAD_SHARED_SECRET in data_platform\.env"
}
Write-Host ""
Write-Host "Offline transformer (csvdyn, Phase 1 -- no network access, ever):"
Write-Host "  .\.venv\Scripts\python.exe -m csvdyn.gui"
if ($BuildExe) {
    Write-Host "  or the packaged build: .\dist\csvdyn\csvdyn.exe"
}
