[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$ProjectId = 'infertrim',
    [string]$ProjectRoot = $PSScriptRoot,
    [switch]$Hooks,
    [switch]$Cloud,
    [switch]$Memory,
    [switch]$JevLessons,
    [switch]$SkipCodex
)

$ErrorActionPreference = 'Stop'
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

    $options = @('--project', $ProjectRoot, 'setup', '--project-id', $ProjectId)
    if ($Cloud) { $options += '--cloud' }
    if ($Memory) { $options += '--memory' }
    if ($JevLessons) { $options += '--jev-lessons' }
    & $runtime -B review.py @options
    if ($LASTEXITCODE) { throw 'Codex registration failed.' }
    if ($Hooks) {
        & $runtime -B review_hooks.py --install
        if ($LASTEXITCODE) { throw 'Hook installation failed.' }
    }
} finally {
    Pop-Location
}
