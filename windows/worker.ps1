param($Request, [string]$JobId)
. "$PSScriptRoot\Settings.ps1"
$cfg = Read-WinSettings
$root = Join-Path $env:LOCALAPPDATA 'CodexWinSSH\jobs'
$work = $cfg.workRoot
$utf8 = [Text.UTF8Encoding]::new($false)

function Invoke-DesktopJob([string]$folder) {
    if ($JobId -notmatch '^\d{8}-\d{6}-[0-9a-f]{6}$') { throw 'Invalid job ID' }
    if (([IO.File]::ReadAllText("$folder\state.txt")) -notin 'queued','running','waiting') { return }
    if (Test-Path "$folder\stopped") { return }
    Set-Location -LiteralPath $HOME
    $cli = Get-CodexExecutable $cfg
    $env:WINJOB_SESSION_ID = (Get-Process -Id $PID).SessionId
    & $cfg.python -I -u "$PSScriptRoot\run_job.py" $folder $cli
    exit $LASTEXITCODE
}

function Start-DesktopJob([string]$folder, [string]$name) {
    if ($Request.prompt -isnot [string] -or [string]::IsNullOrWhiteSpace($Request.prompt)) {
        throw 'Empty prompt'
    }
    if ($Request.folder) {
        $project = Assert-ProjectDirectory $Request.folder (@($work) + @($cfg.projectRoots))
    } else {
        if ($Request.project -notmatch '^[\w-](?:[\w -]{0,62}[\w-])?$' -or
            $Request.project -match '^(CON|PRN|AUX|NUL|COM\d|LPT\d)$') { throw 'Invalid project name' }
        Assert-ProjectDirectory $work @($work) | Out-Null
        $project = Join-Path $work $Request.project
        if (!(Test-Path -LiteralPath $project)) { New-Item -ItemType Directory -Path $project | Out-Null }
        $project = Assert-ProjectDirectory $project @($work)
    }
    [IO.Directory]::CreateDirectory($root) | Out-Null
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    New-Item -ItemType Directory -Path $folder | Out-Null
    [IO.File]::WriteAllText("$folder\prompt.txt", $Request.prompt, $utf8)
    [IO.File]::WriteAllText("$folder\project.txt", $project, $utf8)
    [IO.File]::WriteAllText("$folder\state.txt", 'queued')
    try {
        $params = '-NoProfile -NonInteractive -File "' + $PSScriptRoot + '\worker.ps1" -JobId ' + $Request.id
        $action = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument $params
        $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $trigger.Delay = 'PT45S'
        Register-ScheduledTask -TaskName $name -Action $action -Principal $principal -Settings $settings -Trigger $trigger | Out-Null
        $start = $name
        if ((Get-CimInstance Win32_ComputerSystem).UserName -eq $user) {
            $desk = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
            Register-ScheduledTask -TaskName "$name-Desktop" -Action $action -Principal $desk -Settings $settings | Out-Null
            $start = "$name-Desktop"
        }
        Start-ScheduledTask -TaskName $start
        "submitted $project"
    } catch {
        [IO.File]::WriteAllText("$folder\state.txt", "failed: $($_.Exception.Message)")
        throw
    }
}

function Show-JobState([string]$folder, [switch]$WithResult) {
    $id = Split-Path $folder -Leaf
    $name = "WinSSH-Job-$id"
    $tasks = @(Get-ScheduledTask -TaskName $name,"$name-Desktop" -ErrorAction SilentlyContinue)
    $state = [IO.File]::ReadAllText("$folder\state.txt")
    if (Test-Path "$folder\stopped") { $state = 'stopped' }
    if ($tasks.State -notcontains 'Running' -and $tasks.State -notcontains 'Queued') {
        if ($state -in 'queued','running','waiting') {
            if (!$tasks) { $state = 'scheduler task missing' }
            else { $state = 'interrupted or awaiting scheduler' }
        } else {
            foreach ($task in $tasks) {
                if ($task.State -eq 'Ready') {
                    Unregister-ScheduledTask -TaskName $task.TaskName -Confirm:$false -ErrorAction SilentlyContinue
                }
            }
        }
    }
    "$id  $state  $([IO.File]::ReadAllText("$folder\project.txt"))"
    if ($WithResult) {
        if ($state -notin 'done','needs-review' -or !(Test-Path "$folder\result.txt")) { throw 'Result not ready' }
        [IO.File]::ReadAllText("$folder\result.txt")
    }
}

if ($JobId) {
    Invoke-DesktopJob (Join-Path $root $JobId)
    exit 0
}
if ($Request.action -notin 'list','status','log','result','run','stop') { throw 'Invalid action' }
if ($Request.action -eq 'list') {
    if (Test-Path $root) {
        Get-ChildItem -Directory -LiteralPath $root | Where-Object Name -Match '^\d{8}-\d{6}-[0-9a-f]{6}$' | Sort-Object Name -Descending |
            Select-Object -First 20 | ForEach-Object { Show-JobState $_.FullName }
    }
    return
}
if ($Request.id -notmatch '^\d{8}-\d{6}-[0-9a-f]{6}$') { throw 'Invalid job ID' }
$folder = Join-Path $root $Request.id
$name = "WinSSH-Job-$($Request.id)"
if ($Request.action -eq 'run') { Start-DesktopJob $folder $name; return }
if (!(Test-Path -LiteralPath "$folder\state.txt")) { throw 'Unknown job' }
switch ($Request.action) {
    'status' { Show-JobState $folder }
    'log' { Get-Content -LiteralPath "$folder\log.txt" -Encoding UTF8 -Tail 40 }
    'result' { Show-JobState $folder -WithResult }
    'stop' {
        if ([IO.File]::ReadAllText("$folder\state.txt") -notin 'queued','running','waiting') { throw 'Job is inactive' }
        [IO.File]::WriteAllText("$folder\stopped", 'stop')
        [IO.File]::WriteAllText("$folder\state.txt", 'stopped')
        Start-Sleep -Seconds 3
        Get-ScheduledTask -TaskName $name,"$name-Desktop" -ErrorAction SilentlyContinue |
            Where-Object State -EQ 'Running' | Stop-ScheduledTask
        Show-JobState $folder
    }
}
