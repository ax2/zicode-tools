# Windows QA only. No production credential, server address or key alias is accepted.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Vault,
    [Parameter(Mandatory)][string]$JsonObject,
    [Parameter(Mandatory)][string]$TimeZoneHyphen,
    [Parameter(Mandatory)][string]$Timezone,
    [Parameter(Mandatory)][string]$RegexReplace,
    [string]$DesktopSource,
    [string]$Workspace = [IO.Path]::GetTempPath()
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7 -or !$IsWindows) { throw 'Windows and PowerShell 7 required' }
$python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
$exe = (Get-Item -LiteralPath $Vault).FullName
$folders = foreach ($dir in $JsonObject,$TimeZoneHyphen,$Timezone,$RegexReplace) {
    (Get-Item -LiteralPath $dir).FullName
}
$parent = (Get-Item -LiteralPath $Workspace).FullName
$root = Join-Path $parent ('signing-qa-' + [guid]::NewGuid().ToString('N').Substring(0,12))
$null = New-Item -ItemType Directory -Path $root
Write-Output "QA output $root"
function Invoke-TransitLab([string]$Destination) {
    node "$PSScriptRoot\run.mjs" $Destination $exe $python @folders
    if ($LASTEXITCODE) { throw 'Local signing test failed' }
}
$current = Join-Path $root 'current'
Invoke-TransitLab $current
if (!$DesktopSource) { return }

# A second fresh Vault supplies the old identity. No external signed packages are trusted.
Invoke-TransitLab (Join-Path $root 'prior')
$source = (Get-Item -LiteralPath $DesktopSource).FullName
& $python -I -B "$PSScriptRoot\desktop.py" $root $source
if ($LASTEXITCODE) { throw 'Desktop test failed' }
& $python -I -B "$PSScriptRoot\validate.py" $root
if ($LASTEXITCODE) { throw 'Desktop evidence mismatch' }
