param(
    [string]$StateFile = ".runtime\lan-stack.json"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$statePath = if ([IO.Path]::IsPathRooted($StateFile)) { $StateFile } else { Join-Path $root $StateFile }
if (-not (Test-Path $statePath)) {
    Write-Host "No state file ($StateFile); nothing started by start_lan_stack.ps1."
    exit 0
}

$state = Get-Content $statePath -Raw | ConvertFrom-Json
foreach ($entry in @(
    @{ name = "collector"; pid = $state.collector_pid },
    @{ name = "caddy"; pid = $state.caddy_pid },
    @{ name = "backend"; pid = $state.backend_pid }
)) {
    if ($entry.pid) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($entry.pid)" -ErrorAction SilentlyContinue
        if ($process) {
            $command = [string]$process.CommandLine
            $expectedPattern = switch ($entry.name) {
                "collector" { "codex_clock_collector" }
                "caddy" { "caddy" }
                "backend" { "uvicorn|app\.main" }
                default { "^$" }
            }
            $expected = $command -match $expectedPattern
            if (-not $expected) {
                Write-Warning ("skip {0} pid {1}: command line no longer matches" -f $entry.name, $entry.pid)
            } else {
                # Python launchers (venv / WindowsApps manager) may create a
                # child interpreter. Stop the validated child too.
                $children = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
                    Where-Object { $_.ParentProcessId -eq $entry.pid -and $_.CommandLine -match $expectedPattern }
                Stop-Process -Id $entry.pid -Force -ErrorAction SilentlyContinue
                foreach ($child in $children) {
                    Stop-Process -Id $child.ProcessId -Force -ErrorAction SilentlyContinue
                }
                Write-Host ("stopped {0} (pid {1})" -f $entry.name, $entry.pid)
            }
        } else {
            Write-Host ("{0} pid {1} was not running" -f $entry.name, $entry.pid)
        }
    }
}
Remove-Item $statePath -Force
Write-Host "LAN stack stopped. Caddy CA and firewall rules are unchanged."
