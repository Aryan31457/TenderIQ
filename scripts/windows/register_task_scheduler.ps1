# Registers ConsInt Daily Tender Scraper in Windows Task Scheduler
param(
    [string]$RunAt = "10:00AM",
    [int]$LimitPerPortal = 10
)

$TaskName = "ConsInt_Daily_Tender_Scraper"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$BatPath = Join-Path $ScriptDir "run_daily_cron.bat"

Write-Host "Registering Windows Task: $TaskName"
Write-Host "Working directory: $RootDir"
Write-Host "Target script: $BatPath (limit=$LimitPerPortal)"

$Action = New-ScheduledTaskAction -Execute $BatPath -Argument "$LimitPerPortal" -WorkingDirectory $RootDir
# Schedule to run every day at $RunAt (and catch up immediately on first wake if missed)
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunAt
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -WakeToRun `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Daily all-portal tender sync (background_sync.py --worker $LimitPerPortal) into cloud PostgreSQL" `
    -Force

Write-Host "Task '$TaskName' registered successfully to run daily at $RunAt."
