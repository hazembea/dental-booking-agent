# Start exactly one client bot and one secretary bot, with logs on E:.
# Kills ANY process polling the same bot modules — stale instances cause
# Telegram 409 "Conflict: terminated by other getUpdates request" and no replies.
param([switch]$Restart)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py   = Join-Path $root '.venv\Scripts\python.exe'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

if (!(Test-Path $py)) { throw "venv python not found: $py" }

$procs = @(
    @{ name = 'client';    module = 'src.bots.client_bot' },
    @{ name = 'secretary'; module = 'src.bots.secretary_bot' }
)

# Always kill stale polls (not only when -Restart) — duplicates break delivery.
foreach ($p in $procs) {
    $module = $p.module
    $stale = Get-CimInstance Win32_Process -Filter "name='python.exe'" |
        Where-Object { $_.CommandLine -like "*$module*" }
    foreach ($s in $stale) {
        Stop-Process -Id $s.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "killed stale $($p.name) PID $($s.ProcessId)"
    }
}
Start-Sleep -Seconds 2

foreach ($p in $procs) {
    $out = Join-Path $logDir "$($p.name).out.log"
    $err = Join-Path $logDir "$($p.name).err.log"
    $pidFile = Join-Path $logDir "$($p.name).pid"
    $env:PYTHONIOENCODING = 'utf-8'
    $proc = Start-Process -FilePath $py `
        -ArgumentList @('-u', '-m', $p.module) `
        -WorkingDirectory $root `
        -RedirectStandardOutput $out `
        -RedirectStandardError $err `
        -WindowStyle Hidden `
        -PassThru
    Set-Content -Path $pidFile -Value $proc.Id
    Write-Host "$($p.name): PID $($proc.Id)"
}
