# Registers ConsInt Daily Tender Scraper in Windows Task Scheduler
$TaskName = "ConsInt_Daily_Tender_Scraper"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BatPath = Join-Path $ScriptDir "run_daily_cron.bat"

Write-Host "Registering Windows Task: $TaskName"
Write-Host "Target script: $BatPath"

$Action = New-ScheduledTaskAction -Execute $BatPath
# Schedule to run every day at 06:00 AM IST
$Trigger = New-ScheduledTaskTrigger -Daily -At "06:00AM"
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Daily incremental scraper and ConsInt keyword matching engine" -Force

Write-Host "Task '$TaskName' registered successfully to run daily at 06:00 AM."
