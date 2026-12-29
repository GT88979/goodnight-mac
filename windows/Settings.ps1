# Shared by the installer, the SSH entry point and Task Scheduler. Windows PowerShell 5.1.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Resolve-LocalPath([string]$Value) {
    $p = [Environment]::ExpandEnvironmentVariables($Value).Replace('/', '\')
    if ($p -notmatch '^[a-z]:\\' -or $p.Substring(2) -match '[:*?"<>|]' -or
        $p -match '(^|\\)\.{1,2}(\\|$)' -or $p -match '[. ](\\|$)') {
        throw 'Use an absolute local path without parent references or wildcards'
    }
    $p = [IO.Path]::GetFullPath($p).TrimEnd('\')
    if ($p.Length -lt 4) { throw 'A drive root is too broad' }
    return $p
}

function Assert-ProjectDirectory([string]$Project, [string[]]$Roots) {
    $path = Resolve-LocalPath $Project
    $allowed = $false
    foreach ($root in $Roots) {
        if ($path -eq $root -or $path.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) {
            $allowed = $true
        }
    }
    if (!$allowed) { throw 'Project outside configured roots' }
    $item = Get-Item -LiteralPath $path -Force
    if (!$item.PSIsContainer) { throw 'Project must be a directory' }
    while ($item) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Directory links are not accepted' }
        $item = $item.Parent
    }
    return $path
}

function Read-WinSettings([string]$Path = "$PSScriptRoot\settings.json", [switch]$Setup) {
    $cfg = [IO.File]::ReadAllText($Path) | ConvertFrom-Json
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($Setup) {
        $cfg | Add-Member -NotePropertyName userSid -NotePropertyValue $id.User.Value
        $cfg | Add-Member -NotePropertyName machine -NotePropertyValue $env:COMPUTERNAME
    }
    if ($cfg.userSid -ne $id.User.Value -or $cfg.machine -ne $env:COMPUTERNAME) {
        throw 'The installation belongs to another Windows account or computer'
    }
    if ($cfg.nativeResume -isnot [bool] -or $cfg.projectRoots -isnot [array]) {
        throw 'nativeResume must be a boolean and projectRoots an array'
    }
    $cfg.python = Resolve-LocalPath $cfg.python
    $cfg.gitBash = Resolve-LocalPath $cfg.gitBash
    if ($cfg.codex) { $cfg.codex = Resolve-LocalPath $cfg.codex }
    $cfg.workRoot = Resolve-LocalPath $cfg.workRoot
    $cfg.projectRoots = @($cfg.projectRoots | ForEach-Object { Resolve-LocalPath $_ })
    if ($cfg.proxy) {
        $url = [uri]$cfg.proxy
        if (!$url.IsAbsoluteUri -or $url.Scheme -notin 'http','https' -or $url.UserInfo -or
            $url.Query -or $url.Fragment -or $url.AbsolutePath -ne '/') {
            throw 'Expected a proxy URL without credentials, query or path'
        }
        $env:HTTP_PROXY = $env:HTTPS_PROXY = $cfg.proxy
        $env:NO_PROXY = 'localhost,127.0.0.1,::1'
    }
    $env:CODEX_HOME = Join-Path $HOME '.codex'
    $env:WINSSH_ROOTS = ConvertTo-Json -InputObject (@($cfg.workRoot) + @($cfg.projectRoots)) -Compress
    return $cfg
}

function Get-CodexExecutable($Config) {
    $cli = $Config.codex
    if (!$cli) {
        $app = Get-AppxPackage OpenAI.Codex | Select-Object -First 1
        if (!$app) { throw 'Set codex in settings.json to an absolute codex.exe path' }
        $cli = Join-Path $app.InstallLocation 'app\resources\codex.exe'
    }
    if (!(Test-Path -LiteralPath $cli -PathType Leaf)) { throw 'Missing codex.exe' }
    return $cli
}

function Test-CodexReady([string]$Cli) {
    $ErrorActionPreference = 'Continue'
    $ver = & $Cli app-server daemon version 2>$null
    if ($LASTEXITCODE -ne 0 -or !$ver) { return $false }
    return (($ver | ConvertFrom-Json).status -eq 'running')
}
