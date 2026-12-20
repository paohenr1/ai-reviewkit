[CmdletBinding()]
param(
    [string]$Python = 'python',
    [ValidatePattern('^[a-z0-9-]{1,64}$')][string]$ProjectId = 'ai-reviewkit',
    [string]$ProjectRoot = $PSScriptRoot,
    [switch]$Hooks,
    [switch]$Cloud,
    [switch]$SharedBudget,
    [switch]$Memory,
    [switch]$JevLessons,
    [ValidateCount(3,3)][ValidatePattern('^[0-9]{1,7}(\.[0-9]{1,8})?$')][string[]]$LimitsUSD,
    [switch]$SkipCodex
)

$ErrorActionPreference = 'Stop'
if ($SharedBudget -and (!$Cloud -or $LimitsUSD)) { throw 'Use -SharedBudget with -Cloud and without -LimitsUSD.' }
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
if (-not (Test-Path -LiteralPath $ProjectRoot -PathType Container)) { throw 'Choose a project folder.' }
if ($Hooks -and $SkipCodex) { throw 'Hooks require Codex registration.' }
if ($ProjectRoot -ne $PSScriptRoot -and !$PSBoundParameters.ContainsKey('ProjectId')) {
    throw 'Specify a unique -ProjectId for your project.'
}
if ($Hooks) { $Memory = $true }
Push-Location -LiteralPath $PSScriptRoot
try {
    $runtime = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $runtime)) {
        & $Python -m venv .venv
        if ($LASTEXITCODE) { throw 'Could not create the Python environment.' }
    }
    & $runtime -B -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)"
    if ($LASTEXITCODE) { throw 'Use Python 3.14 for the Windows installation.' }
    & $runtime -m pip install --disable-pip-version-check --quiet -r requirements.txt
    if ($LASTEXITCODE) { throw 'Could not install the MCP dependencies.' }
    & $runtime -m pip check
    if ($LASTEXITCODE) { throw 'The Python environment has conflicting dependencies.' }
    & $runtime -B -m unittest discover
    if ($LASTEXITCODE) { throw 'Review tests failed.' }
    & $runtime -B check_mcp.py
    if ($LASTEXITCODE) { throw 'MCP tests failed.' }

    foreach ($file in '.env.local', '.env.typesafe.local') {
        $state = if (Test-Path -LiteralPath $file -PathType Leaf) { 'present' } else { 'absent' }
        Write-Output "Optional key file $file is $state."
    }
    if ($SkipCodex) { return }

    $servers = & codex mcp list --json
    if ($LASTEXITCODE) { throw 'Could not read Codex settings.' }
    $existing = $servers | ConvertFrom-Json | Where-Object { $_.name -eq $ProjectId }
    $server = Join-Path $PSScriptRoot 'review_mcp.py'
    if ($existing) {
        if ($existing.transport.args -notcontains $server -or $existing.transport.args -notcontains $ProjectRoot) {
            throw "The name $ProjectId is already in use. Choose a different -ProjectId."
        }
        if ($existing.transport.args -contains '--allow-development' -or $SharedBudget -or $LimitsUSD -or ($Memory -and $existing.transport.args -notcontains '--memory') -or $JevLessons -or ($Cloud -and $existing.transport.args -notcontains '--cloud')) {
            throw "Existing connection unchanged. Update the registered server arguments directly."
        }
        Write-Output "Kept the existing $ProjectId connection and its settings."
    } else {
        $options = @('-B', $server, '--root', $ProjectRoot, '--project-id', $ProjectId)
        if ($Cloud) { $options += '--cloud' }
        if ($SharedBudget) { $options += '--shared-budget' }
        if ($Cloud -and ($Memory -or $JevLessons)) { $options += '--sync-lessons' }
        if ($Memory -or $JevLessons) { $options += '--memory' }
        if ($JevLessons) { $options += @('--allow-jev', '--jev-lessons') }
        if ($LimitsUSD) {
            foreach ($cap in $LimitsUSD) {
                if ([decimal]$cap -le 0) { throw 'Use three positive USD amounts.' }
            }
            $options += '--limits-usd'
            $options += $LimitsUSD
        }
        & codex mcp add $ProjectId -- $runtime @options
        if ($LASTEXITCODE) { throw 'Codex registration failed.' }
        Write-Output "Registered $ProjectId. Start a new Codex session to load it."
    }
    if ($Hooks) {
        & $runtime -B review_hooks.py --install
        if ($LASTEXITCODE) { throw 'Hook installation failed.' }
    }
} finally {
    Pop-Location
}
