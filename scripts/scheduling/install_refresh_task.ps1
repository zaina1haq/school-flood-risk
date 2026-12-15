<#
.SYNOPSIS
  Windows Task Scheduler definition for the Step 8.2 forecast refresh (audit finding AUD2-F02).

.DESCRIPTION
  By default this script ONLY PRINTS the task XML and writes it to scripts\scheduling\refresh_task.generated.xml
  (git-ignored). It changes nothing on the computer. Nothing is registered unless -Install is given
  explicitly by the machine owner.

  The task (one per machine, per user):
    - runs  <project>\.venv\Scripts\pythonw.exe scripts\refresh_forecast.py --quiet
      in the project folder (no console window; the refresh writes its own logs);
    - every hour at minute 20, and 5 minutes after the user logs on;
    - StartWhenAvailable: a run missed while the laptop was asleep or off is started once when it
      is back (missed-run recovery); WakeToRun is OFF (the laptop is never woken);
    - MultipleInstances = IgnoreNew (no overlap; src.refresh also holds its own lock);
    - ExecutionTimeLimit 30 min; runs on battery; runs only while the user is logged on
      (InteractiveToken: no stored password), with the user's normal rights (LeastPrivilege).
  Why hourly: the refresh itself decides what to do (`choose_run`: newest ECMWF IFS run on
  Open-Meteo, 10 min after it appears). An hourly call costs one small metadata request when nothing
  is new (`up_to_date`), and publishes a new run at most about 1 h after Open-Meteo has it.
  Offline: each attempt is recorded (`kept_existing` / `no_forecast_available`) and retried next hour.

.PARAMETER Install    Register the task for the current user (asks Task Scheduler; needs the owner's consent).
.PARAMETER Uninstall  Remove the task.
.PARAMETER TaskName   Default: SchoolFloodRisk-ForecastRefresh (folder \SchoolFloodRisk\).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1            # print only
  powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1 -Install   # register
  schtasks /Run /TN "\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh"                             # run once now
  schtasks /Query /TN "\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh" /V /FO LIST              # last result
  powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1 -Uninstall
#>
param(
    [switch]$Install,
    [switch]$Uninstall,
    [string]$TaskName = "SchoolFloodRisk-ForecastRefresh"
)
$ErrorActionPreference = "Stop"
$TaskFolder = "\SchoolFloodRisk\"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Python = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Script = "scripts\refresh_forecast.py"

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -TaskPath $TaskFolder -Confirm:$true
    return
}
if (-not (Test-Path $Python)) { throw "virtual environment interpreter not found: .venv\Scripts\pythonw.exe" }
if (-not (Test-Path (Join-Path $Root $Script))) { throw "$Script not found under the project folder" }

$Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$Start = (Get-Date).Date.AddDays(1).AddMinutes(20).ToString("yyyy-MM-ddTHH:mm:ss")
function Escape([string]$s) { [System.Security.SecurityElement]::Escape($s) }

$Xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>School flood risk (An-Najah course project): Step 8.2 refresh of tomorrow's ECMWF IFS forecast, runoff and school screening. Logs: data\processed\forecast_refresh_log.jsonl and forecast_refresh_status.json. Read-only MCP tools never run this.</Description>
    <URI>$(Escape ($TaskFolder + $TaskName))</URI>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>$Start</StartBoundary>
      <Repetition><Interval>PT1H</Interval><Duration>P1D</Duration><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
      <Enabled>true</Enabled>
    </CalendarTrigger>
    <LogonTrigger>
      <UserId>$Sid</UserId>
      <Delay>PT5M</Delay>
      <Enabled>true</Enabled>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>$Sid</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <WakeToRun>false</WakeToRun>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <AllowHardTerminate>true</AllowHardTerminate>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$(Escape $Python)</Command>
      <Arguments>$Script --quiet</Arguments>
      <WorkingDirectory>$(Escape $Root)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@

$Out = Join-Path $PSScriptRoot "refresh_task.generated.xml"
$Xml | Out-File -FilePath $Out -Encoding unicode
if (-not $Install) {
    Write-Output $Xml
    Write-Output ""
    Write-Output "Nothing was registered. Task XML written to scripts\scheduling\refresh_task.generated.xml."
    Write-Output "To register it for the current user: add -Install (or: schtasks /Create /TN `"$TaskFolder$TaskName`" /XML <that file>)."
    return
}
Register-ScheduledTask -Xml $Xml -TaskName $TaskName -TaskPath $TaskFolder | Out-Null
Write-Output "Registered $TaskFolder$TaskName. Run once now: schtasks /Run /TN `"$TaskFolder$TaskName`""
