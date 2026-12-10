$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$djangoFolder = Join-Path $projectRoot "lostandfound"
$python = Join-Path $projectRoot "venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python was not found at '$python'. Create the venv and install requirements first."
}

$action = New-ScheduledTaskAction `
    -Execute $python `
    -Argument "manage.py refresh_matches" `
    -WorkingDirectory $djangoFolder
$trigger = New-ScheduledTaskTrigger -Daily -At "2:00 AM"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal `
    -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName "CampusLostAndFoundMatchRefresh" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "Refresh Campus Lost and Found match suggestions each day." `
    -Force | Out-Null

Write-Output "Registered daily match refresh at 2:00 AM for the current Windows user."
