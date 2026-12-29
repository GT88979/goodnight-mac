# Preview by default. Does not modify OpenSSH, account passwords or the network.
param([switch]$Apply)
. "$PSScriptRoot\Settings.ps1"
$cfg = Read-WinSettings -Setup
$cli = Get-CodexExecutable $cfg
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$target = Join-Path $env:ProgramData 'CodexWinSSH'
$files = @('Settings.ps1','Start-Codex.ps1','Enter-Codex.ps1','login.sh','worker.ps1',
           'run_job.py','watch_remote.py','runtime.py')
$modes = @('Interactive','Boot')
if ($cfg.nativeResume) { $modes += 'Watch' }
foreach ($name in $files) {
    if (!(Test-Path -LiteralPath "$PSScriptRoot\$name" -PathType Leaf)) { throw "Missing $name" }
}
foreach ($exe in $cfg.python, $cfg.gitBash) {
    if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Executable not found: $exe" }
}
& $cfg.python -I -c "import sys; sys.exit(sys.version_info < (3, 10))"
if ($LASTEXITCODE) { throw 'Python 3.10+ required' }
if ($cfg.nativeResume) {
    & $cfg.python -I -c "from websocket import WebSocket"
    if ($LASTEXITCODE) { throw 'Install requirements.txt into the configured Python environment' }
}
foreach ($root in $cfg.projectRoots) { Assert-ProjectDirectory $root @($root) | Out-Null }
if (Test-Path -LiteralPath $cfg.workRoot) { Assert-ProjectDirectory $cfg.workRoot @($cfg.workRoot) | Out-Null }
if (Test-Path -LiteralPath $target) { throw 'Installation directory already exists. See docs/setup.md.' }
foreach ($mode in $modes) {
    if (Get-ScheduledTask -TaskName "WinSSH-$mode" -ErrorAction SilentlyContinue) {
        throw "Task name already used: WinSSH-$mode"
    }
}
"Account: $($id.Name)"
"Install: $target"
"Workspace: $($cfg.workRoot)"
"Codex: $cli"
"Scheduled tasks: $($modes -join ', ')"
if (!$Apply) { 'Preview only. Use -Apply to install.'; return }
if (!([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run as administrator under the target Windows account'
}

# Protect the script directory before writing executable files. Do not replace existing tasks.
$created = @()
New-Item -ItemType Directory -Path $target | Out-Null
try {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in 'S-1-5-18','S-1-5-32-544',$id.User.Value) {
        $access = if ($sid -eq $id.User.Value) { 'ReadAndExecute' } else { 'FullControl' }
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid), $access, 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $target -AclObject $acl
    foreach ($name in $files) { Copy-Item -LiteralPath "$PSScriptRoot\$name" -Destination $target }
    $cfg | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$target\settings.json" -Encoding UTF8
    [IO.Directory]::CreateDirectory($cfg.workRoot) | Out-Null
    Assert-ProjectDirectory $cfg.workRoot @($cfg.workRoot) | Out-Null
    foreach ($mode in $modes) {
        $logon = if ($mode -eq 'Interactive') { 'Interactive' } else { 'S4U' }
        $p = New-ScheduledTaskPrincipal -UserId $id.Name -LogonType $logon -RunLevel Limited
        $a = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument ('-NoProfile -NonInteractive -File "' + $target + '\Start-Codex.ps1" -Mode ' + $mode) -WorkingDirectory $target
        $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        $spec = @{TaskName="WinSSH-$mode"; Action=$a; Settings=$s; Principal=$p}
        if ($mode -ne 'Interactive') {
            $trigger = New-ScheduledTaskTrigger -AtStartup
            $trigger.Delay = if ($mode -eq 'Boot') { 'PT15S' } else { 'PT45S' }
            $spec.Trigger = $trigger
        }
        Register-ScheduledTask @spec | Out-Null
        $created += $spec.TaskName
    }
    'Installed. Configure the SSH keys separately and run the smoke checks in docs/setup.md.'
} catch {
    foreach ($name in $created) { Unregister-ScheduledTask -TaskName $name -Confirm:$false }
    Write-Warning "Inspect the partial installation at $target before retrying."
    throw
}
