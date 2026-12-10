<#
.SYNOPSIS
    Register a daily Windows Scheduled Task for Majsoul Daily Automation.
.DESCRIPTION
    Reads `.env` (if present) to determine whether to use a fixed run time
    (`MAJSOUL_FIXED_RUN_TIME`) or a randomized window (`MAJSOUL_RANDOM_WINDOW_START`
    to `MAJSOUL_RANDOM_WINDOW_END`, default 11:00 - 13:00).
#>

param(
    [string]$TaskName = "MajsoulDailyAutomation"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $ProjectRoot ".env"
$BatFile = Join-Path $PSScriptRoot "run_daily.bat"

if (-not (Test-Path $BatFile)) {
    throw "Cannot find launcher script: $BatFile"
}

$FixedTime = ""
$WindowStart = "14:00"

if (Test-Path $EnvFile) {
    Get-Content $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim().Trim('"').Trim("'")
            if ($key -eq "MAJSOUL_FIXED_RUN_TIME") { $FixedTime = $val }
            if ($key -eq "MAJSOUL_RANDOM_WINDOW_START" -and $val) { $WindowStart = $val }
        }
    }
}

if ($FixedTime) {
    $TriggerTime = $FixedTime
    $Arguments = ""
    Write-Host "Using fixed schedule mode: daily at $TriggerTime"
} else {
    $TriggerTime = $WindowStart
    $Arguments = "--random-delay"
    Write-Host "Using randomized window mode: triggers at $TriggerTime with --random-delay"
}

$Action = New-ScheduledTaskAction `
    -Execute "cmd.exe" `
    -Argument "/c `"$BatFile`" $Arguments" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $TriggerTime
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Mahjong Soul daily gift purchase, revive coin claim, and email report" `
    -Force | Out-Null

Write-Host "Scheduled task '$TaskName' registered successfully."
