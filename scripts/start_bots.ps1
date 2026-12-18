# Start (or restart) both Telegram bots as detached processes with logs on E:.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\start_bots.ps1 [-Restart]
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

if ($Restart) {
    foreach ($p in $procs) {
        $pidFile = Join-Path $logDir "$($p.name).pid"
        if (Test-Path $pidFile) {
            $old = Get-Content $pidFile -Raw
            if ($old -match '^\d+$') {
                Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue
            }
            Remove-Item $pidFile -Force
        }
    }
    Start-Sleep -Seconds 2
}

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
    Write-Host "$($p.name): PID $($proc.Id)  out=$out  err=$err"
}
