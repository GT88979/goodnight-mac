$ErrorActionPreference = 'Stop'
$dir = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows'
foreach ($file in Get-ChildItem -LiteralPath $dir -Filter '*.ps1') {
    $errors = $null
    [Management.Automation.Language.Parser]::ParseFile($file.FullName,[ref]$null,[ref]$errors) | Out-Null
    if ($errors) { throw ($errors | Out-String) }
}
. "$dir\Settings.ps1"
$cfg = Read-WinSettings -Path "$dir\settings.example.json" -Setup
if ($cfg.nativeResume -or $cfg.proxy) { throw 'The example must not enable optional features' }
$roots = @(ConvertFrom-Json -InputObject $env:WINSSH_ROOTS)
if ($roots.Count -ne 1 -or $roots[0] -ne $cfg.workRoot) { throw 'Invalid root export' }
$base = (Get-Item -LiteralPath $dir).FullName
if ((Assert-ProjectDirectory $base @($base)) -ne $base) { throw 'Expected local directory' }
foreach ($bad in @('C:\','..\demo','C:\Demo\..\other','\\invalid\share','C:\foo:bar','C:\Demo.')) {
    $rejected = $false
    try { Resolve-LocalPath $bad | Out-Null } catch { $rejected = $true }
    if (!$rejected) { throw "Unexpected path accepted: $bad" }
}
$rejected = $false
try { Assert-ProjectDirectory $base @($base.Substring(0,$base.Length-1)) | Out-Null } catch { $rejected = $true }
if (!$rejected) { throw 'Sibling prefix accepted' }
$rule = [Security.AccessControl.FileSystemAccessRule]::new(
    [Security.Principal.WindowsIdentity]::GetCurrent().User, 'ReadAndExecute', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
if (!$rule) { throw 'Could not build access rule' }
'Windows parser, settings and path checks passed.'
