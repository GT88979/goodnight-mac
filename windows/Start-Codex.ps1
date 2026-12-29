param([ValidateSet('Boot','Interactive','Watch')] [string]$Mode)
. "$PSScriptRoot\Settings.ps1"
$cfg = Read-WinSettings
$dir = Join-Path $env:LOCALAPPDATA 'CodexWinSSH'
[IO.Directory]::CreateDirectory($dir) | Out-Null
Set-Location -LiteralPath $HOME
try {
    $cli = Get-CodexExecutable $cfg
    if ($Mode -eq 'Watch') {
        if (!$cfg.nativeResume) { throw 'Native recovery disabled' }
        $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().Ticks
        & $cfg.python -I -u "$PSScriptRoot\watch_remote.py" $cli $boot
        exit $LASTEXITCODE
    }
    if (Test-CodexReady $cli) { exit 0 }
    $params = '-c features.code_mode_host=true app-server --listen unix://'
    if ($Mode -eq 'Boot') { $params = '-c windows.sandbox=mxc ' + $params }
    $server = Start-Process -FilePath $cli -ArgumentList $params -WorkingDirectory $HOME -NoNewWindow -RedirectStandardOutput "$dir\$Mode-out.log" -RedirectStandardError "$dir\$Mode-error.log" -Wait -PassThru
    exit $server.ExitCode
} catch {
    [IO.File]::WriteAllText("$dir\$Mode-launch.log", $_.Exception.Message)
    exit 1
}
