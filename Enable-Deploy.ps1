[CmdletBinding()]
param([switch]$PrivateRepo,[switch]$Disable)
$ErrorActionPreference='Stop'
$root='C:\Program Files\UITM Uptime'
$taskName='UITM Forecast'
$live=Join-Path $root 'start.py'
$backup=Join-Path $root 'before-deploy.py'
$releases=Join-Path $root 'releases'
$task=Get-ScheduledTask -TaskPath '\' -TaskName $taskName
$reader=Get-LocalUser readonly
if(!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Administrator required'}
if($task.Principal.UserId -notin @('readonly',"$env:COMPUTERNAME\readonly",$reader.SID.Value) -or $task.Principal.RunLevel -ne 'Limited' -or $task.Actions[0].Arguments -notlike '*UITM Uptime\start.py*'){throw 'Unexpected task. No changes made.'}
if(!$Disable -and !(Test-Path "$root\api.py")){
 Copy-Item "$PSScriptRoot\api.py" "$root\api.py"
}
if($Disable){
 if(!(Test-Path $backup)){throw 'No manual launcher backup found.'}
 $source=$backup
}else{
 $source=Join-Path $PSScriptRoot 'deploy.py'
 if(!(Test-Path $source)){throw 'Missing deploy.py'}
 if(!(Test-Path $releases)){New-Item -Type Directory $releases | Out-Null}
 & icacls.exe $releases /grant:r "$env:COMPUTERNAME\readonly:(OI)(CI)M" | Out-Null
 if($LASTEXITCODE){throw 'Could not grant release directory permissions.'}
 if($PrivateRepo){
   $pat=(New-Object System.Net.NetworkCredential('',(Read-Host 'GitHub fine-grained token for this repository only, Actions and Contents read-only' -AsSecureString))).Password.Trim()
   if(!$pat.StartsWith('github_pat_')){throw 'Expected a fine-grained GitHub token.'}
   $headers=@{Authorization="Bearer $pat";Accept='application/vnd.github+json'}
   $api='https://api.github.com/repos/MaxwellFung/uitm-tools'
   try {
     $runs=Invoke-RestMethod -Uri "$api/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1" -Headers $headers -TimeoutSec 15 -MaximumRedirection 0
     $branch=Invoke-RestMethod -Uri "$api/branches/main" -Headers $headers -TimeoutSec 15 -MaximumRedirection 0
     if(!$runs.workflow_runs -or $branch.commit.sha -notmatch '^[0-9a-f]{40}$'){throw 'No release data'}
   } catch {
     throw 'GitHub access check failed. Check the token, network and permissions. No task restarted.'
   } finally { $headers=$null }
   $pat | Set-Content "$root\github.token" -Encoding ASCII
   $pat=$null
   Write-Host 'GitHub access verified. Fast checks enabled with the updated supervisor.'
 }
 if(!(Test-Path $backup)){Copy-Item $live $backup}
}
if((Get-FileHash $live).Hash -eq (Get-FileHash $source).Hash){Write-Host 'Deployment configuration is current.';return}
$old=[IO.File]::ReadAllBytes($live)
function Start-UitmAndCheck {
 Enable-ScheduledTask -TaskName $taskName | Out-Null
 Start-ScheduledTask -TaskName $taskName
 foreach($n in 1..45){
   Start-Sleep 2
   try {
     $result=Invoke-RestMethod 'http://127.0.0.1:8766/health' -TimeoutSec 3
     if($result.api -eq 'running'){return}
   } catch {}
 }
 throw 'Startup failed.'
}
function Stop-UitmForChange {
 Disable-ScheduledTask -TaskName $taskName | Out-Null
 Stop-ScheduledTask -TaskName $taskName
 Start-Sleep 3
 if(Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue){throw 'Port 8766 still in use.'}
}
try {
 Stop-UitmForChange
 Copy-Item -LiteralPath $source -Destination $live -Force
 Start-UitmAndCheck
} catch {
 $reason=$_.Exception.Message
 try {
   Stop-UitmForChange
   [IO.File]::WriteAllBytes($live,$old)
   Start-UitmAndCheck
 } finally {Enable-ScheduledTask -TaskName $taskName | Out-Null}
 throw "Launcher restored. $reason"
}
if($Disable){Write-Host 'Automatic deployments disabled. Original app restored.'}
else{Write-Host 'Automatic deployments enabled. Inspect releases\deploy.log or /health/version for the deployed commit.'}
