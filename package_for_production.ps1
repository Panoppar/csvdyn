#Requires -Version 5.1
<#
.SYNOPSIS
    Builds a clean deployable archive of this repo for a production
    machine, with mock_data/ (fictional/synthetic hospital data, and
    the generator/upload scripts that would seed it) left out entirely
    -- not just blocked at runtime by mock_data/_env_guard.py, but
    physically absent from what you'd copy there.

.DESCRIPTION
    Uses `git archive`, so the output is exactly what's committed at
    the given ref -- no stray local/uncommitted files, no .env (already
    gitignored, so git archive never includes it), no mock_data/.
    Deliberately does not also exclude test fixtures under sample_data/
    (small, fixed, and referenced by the test suite, not fictional
    "live" data) -- only mock_data/ claims to look like ongoing
    hospital activity.

    After extracting this archive on the production machine:
      1. copy data_platform/.env.example to data_platform/.env
      2. fill in real secrets
      3. set ENVIRONMENT=production in that file (do this before
         anything else -- it's what mock_data/_env_guard.py checks,
         though mock_data/ won't even be present to run)

.PARAMETER OutputZip
    Path to the zip file to create. Defaults to
    csvdyn-production-<ref>.zip in the current directory.

.PARAMETER Ref
    Git ref to package (branch, tag, or commit). Defaults to HEAD.

.EXAMPLE
    .\package_for_production.ps1
.EXAMPLE
    .\package_for_production.ps1 -Ref v1.2.0 -OutputZip C:\deploy\csvdyn.zip
#>
param(
    [string]$OutputZip,
    [string]$Ref = "HEAD"
)

$ErrorActionPreference = "Stop"

$repoRoot = git rev-parse --show-toplevel
if (-not $?) {
    throw "Not inside a git repository."
}
Set-Location $repoRoot

$resolvedRef = git rev-parse --short $Ref
if (-not $?) {
    throw "Could not resolve ref '$Ref'."
}

if (-not $OutputZip) {
    $OutputZip = "csvdyn-production-$resolvedRef.zip"
}

Write-Host "Packaging $Ref ($resolvedRef) -> $OutputZip (excluding mock_data/) ..."
git archive --format=zip -o $OutputZip $Ref -- . ":(exclude)mock_data/**"
if (-not $?) {
    throw "git archive failed."
}

$mockDataCount = (Get-ChildItem -Path (& {
    $tmp = New-Item -ItemType Directory -Path ([System.IO.Path]::GetTempFileName() + "-check") -Force
    Expand-Archive -Path $OutputZip -DestinationPath $tmp -Force
    $tmp
}) -Recurse -Filter "mock_data" -Directory).Count
if ($mockDataCount -gt 0) {
    throw "mock_data/ unexpectedly present in the archive -- do not ship this. This should be impossible; check the git archive pathspec above."
}

Write-Host "Done: $OutputZip"
Write-Host "Verified: no mock_data/ directory in the archive."
Write-Host ""
Write-Host "On the production machine, after extracting:"
Write-Host "  1. copy data_platform/.env.example to data_platform/.env"
Write-Host "  2. fill in real secrets"
Write-Host "  3. set ENVIRONMENT=production in that file"
