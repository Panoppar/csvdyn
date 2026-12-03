#Requires -Version 5.1
<#
.SYNOPSIS
    Builds csvdyn as a PyInstaller one-folder Windows application.

.DESCRIPTION
    Run on Windows (locally, or on a GitHub Actions `windows-latest`
    runner) with Python 3.11+ already installed. Produces
    dist/csvdyn/csvdyn.exe plus its config/ folder, ready to copy to an
    end-user machine per-user (no admin rights needed).

.NOTES
    CI notes:
      - Use a `windows-latest` GitHub Actions runner.
      - Cache the venv using a hash of requirements.lock + requirements-dev.lock
        as the cache key, to speed up repeat builds.
      - Run `pytest tests/` BEFORE packaging (this script does so by
        default; pass -SkipTests only for a quick local rebuild).
      - Upload the whole dist/csvdyn/ folder as a build artifact.

    Code signing:
      PyInstaller-built executables are unsigned and are frequently
      flagged by SmartScreen / antivirus on end-user machines running as
      a standard (non-admin) account. It is strongly recommended to sign
      csvdyn.exe with your organization's code-signing certificate (for
      example via `signtool.exe sign /fd SHA256 /a dist\csvdyn\csvdyn.exe`
      in CI, after this script runs) before distributing the build.
#>

param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "== csvdyn Windows build ==" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    Write-Host "Creating build virtualenv..."
    python -m venv .venv
}

$venvPython = Join-Path $root ".venv\Scripts\python.exe"

Write-Host "Installing pinned dependencies..."
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.lock -r requirements-dev.lock

if (-not $SkipTests) {
    Write-Host "Running test suite (use -SkipTests to skip)..."
    & $venvPython -m pytest tests/ -q
    if ($LASTEXITCODE -ne 0) {
        throw "Tests failed -- aborting build. Do not package a build whose tests failed."
    }
}

Write-Host "Running PyInstaller (one-folder mode)..."
& $venvPython -m PyInstaller `
    --name csvdyn `
    --onedir `
    --windowed `
    --noconfirm `
    --clean `
    csvdyn\gui.py

Write-Host "Copying config/ (read-only rules) into the build output..."
Copy-Item -Path (Join-Path $root "config") -Destination (Join-Path $root "dist\csvdyn\config") -Recurse -Force

Write-Host ""
Write-Host "Build complete: dist\csvdyn\" -ForegroundColor Green
Write-Host "Copy the entire dist\csvdyn\ folder to the target machine (per-user install, no admin rights needed)."
Write-Host "Reminder: this build is unsigned. See the note at the top of this script about code signing before wide distribution."
