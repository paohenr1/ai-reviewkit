[CmdletBinding()]
param([switch]$Check)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $branch = git branch --show-current
    if ($LASTEXITCODE -or $branch -ne 'main') { throw 'Switch to the main branch first.' }
    $local = git rev-parse HEAD
    if ($LASTEXITCODE) { throw 'Cannot identify the installed version.' }
    Write-Output "Installed commit $local"
    git fetch --no-tags origin refs/heads/main
    if ($LASTEXITCODE) { throw 'Could not fetch main from origin.' }
    $remote = git rev-parse FETCH_HEAD
    if ($LASTEXITCODE) { throw 'Cannot identify the available version.' }
    Write-Output "Available commit $remote"
    $changes = git status --porcelain
    if ($LASTEXITCODE) { throw 'Could not inspect local files.' }
    if ($changes) { throw 'Preserve your local changes before updating.' }
    if ($local -eq $remote) { Write-Output 'Already up to date.'; return }
    git merge-base --is-ancestor $local $remote
    if ($LASTEXITCODE) { throw 'Local history differs. Resolve it manually before updating.' }
    if ($Check) { Write-Output 'Update available.'; return }
    git merge --ff-only $remote
    if ($LASTEXITCODE) { throw 'Fast-forward failed.' }
    try {
        & ./install.ps1 -SkipCodex
    } catch {
        throw "Updated to $remote but verification failed. Fix the error and rerun install.ps1 -SkipCodex. $_"
    }
    Write-Output "Updated from $local to $remote. Reconnect Codex to load the new server."
} finally {
    Pop-Location
}
