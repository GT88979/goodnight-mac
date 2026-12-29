# Assign this command only to the dedicated SSH key. The key permits shell execution.
. "$PSScriptRoot\Settings.ps1"
$cfg = Read-WinSettings
if (!$env:SSH_ORIGINAL_COMMAND) { throw 'Use a separate SSH key for an interactive shell' }
$cli = Get-CodexExecutable $cfg
$env:CODEX_INSTALL_DIR = (Split-Path -Parent $cli).Replace('\','/') -replace '^([a-zA-Z]):','/$1'
$env:CODEX_SSH_SKIP_APP_SERVER_BOOT = 'true'
$env:SHELL = '/bin/bash'
if ($env:SSH_ORIGINAL_COMMAND -match 'app-server (proxy|--listen|daemon)' -and !(Test-CodexReady $cli)) {
    $name = 'WinSSH-Boot'
    if ((Get-CimInstance Win32_ComputerSystem).UserName -eq [Security.Principal.WindowsIdentity]::GetCurrent().Name) {
        $name = 'WinSSH-Interactive'
    }
    Start-ScheduledTask -TaskName $name
    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Milliseconds 400
        if (Test-CodexReady $cli) { break }
    }
    if ($i -ge 25) { throw "Check $name and local CodexWinSSH logs" }
}
& $cfg.gitBash --noprofile --norc "$PSScriptRoot\login.sh"
exit $LASTEXITCODE
