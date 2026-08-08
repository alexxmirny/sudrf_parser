# Registers a Windows Scheduled Task that runs run.py once a day (09:00).
# Usage (PowerShell, as the user who should receive notifications):
#   powershell -ExecutionPolicy Bypass -File .\install_task.ps1

$ErrorActionPreference = "Stop"

$scriptDir = $PSScriptRoot
$venvPython = Join-Path $scriptDir ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $python = $venvPython
} else {
    $python = (Get-Command python).Source
    if (-not $python) { throw "python not found on PATH and no .venv present" }
}

$script = Join-Path $scriptDir "run.py"

$action    = New-ScheduledTaskAction -Execute $python -Argument $script -WorkingDirectory $scriptDir
$trigger   = New-ScheduledTaskTrigger -Daily -At 9:00AM
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopOnIdleEnd

Register-ScheduledTask `
    -TaskName "SudRFParser" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Daily sudrf.ru court case parser" `
    -Force | Out-Null

Write-Host "Registered task 'SudRFParser' to run daily at 09:00 using $python"
Write-Host "Run it now with:  Start-ScheduledTask -TaskName SudRFParser"
