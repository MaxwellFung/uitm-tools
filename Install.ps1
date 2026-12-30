param([switch]$PrivateRepo,[ValidatePattern('^[a-z0-9-]+[.]duckdns[.]org$')][string]$Domain='uitm-tools.duckdns.org')
& {
$ErrorActionPreference='Stop'
$account="$env:COMPUTERNAME\readonly"
$root='C:\Program Files\UITM Uptime'
$py='C:\AutoCount-Invoices\runtime\python.exe'
$caddy='C:\Caddy\caddy-duckdns.exe'
$config='C:\Caddy\Caddyfile-duckdns'
$names=@('UITM Forecast','UITM Caddy')
if (!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Open Windows PowerShell as administrator.' }
if ($env:COMPUTERNAME -ne 'DB-SERVER') {throw 'Run on DB-SERVER.'}
foreach($f in @($py,$caddy,$config,'C:\AutoCount-Invoices\api.py')) {if(!(Test-Path -LiteralPath $f -PathType Leaf)){throw "Missing $f"}}
if ((Get-Content $config -Raw) -notmatch 'DUCKDNS_API_TOKEN'){throw 'Unexpected Caddy configuration.'}
$reader=Get-LocalUser readonly
if (!$reader.Enabled -or (Get-LocalGroupMember -SID 'S-1-5-32-544' | Where-Object {$_.SID -eq $reader.SID})){throw 'Expected standard readonly user.'}
if(Get-ScheduledTask -TaskName $names -ErrorAction SilentlyContinue){throw 'UITM task already exists. See recovery notes.'}
if(Test-Path $root){throw 'Uptime folder already exists. See recovery notes.'}
$files='commission.py','site_server.py','forecast.py','passwords.py','excel.py','portal.js','app.css','index.html','uitm-logo.png'
foreach($file in $files){if(!(Test-Path (Join-Path $PSScriptRoot $file))){throw 'Extract the entire ZIP first.'}}
$readerPassword=Read-Host "Windows password for $account (password only)" -AsSecureString
if ($null -eq $readerPassword -or $readerPassword.Length -eq 0) {throw 'No Windows password entered. No changes made.'}
$cred=[System.Management.Automation.PSCredential]::new($account,$readerPassword)
# DuckDNS input
while ($true) {
    Write-Host 'In Edge on this Windows server, copy ONLY the DuckDNS token.'
    $entry=Read-Host 'Press Enter to read the clipboard, or type the token here (hidden)' -AsSecureString
    if ($null -eq $entry -or $entry.Length -eq 0) {
        try { $token=([string](Get-Clipboard -Raw -ErrorAction Stop)).Trim() }
        catch { $token='' }
    } else {
        $token=([System.Net.NetworkCredential]::new('', $entry)).Password.Trim()
    }
    if ($token -match '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$') {break}
    Write-Warning 'No valid token found. Copy the 36 characters including hyphens and try again. Ctrl+C cancels.'
}
Write-Host 'Token format OK. You can now copy something else.'
Write-Host 'Stop the two OLD console processes with Ctrl+C (website and Caddy). Leave SQL Server running.'
[void](Read-Host 'Press Enter when both are stopped')
if(Get-NetTCPConnection -State Listen -LocalPort 8443,8766 -ErrorAction SilentlyContinue){throw 'A port is still in use. No changes made.'}
$created=@()
try {
 New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
 & icacls.exe $root /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "${account}:(OI)(CI)RX" | Out-Null
 if($LASTEXITCODE){throw 'Cannot restrict folder permissions.'}
 foreach($file in $files){Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $root}
 if(Test-Path "$PSScriptRoot\website.auth"){
    Copy-Item "$PSScriptRoot\website.auth" $root
 }else{
    & $py -B "$root\passwords.py"
    if($LASTEXITCODE){throw 'Could not set password.'}
 }
 $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
 function New-UitmSecret {
   $b=New-Object byte[] 32
   $rng.GetBytes($b)
   return [Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_')
 }
 $keys=@{invoice=(New-UitmSecret)}
 $rng.Dispose()
 $keys | ConvertTo-Json | Set-Content "$root\keys.json" -Encoding ASCII
 "DUCKDNS_API_TOKEN=$token" | Set-Content "$root\dns.env" -Encoding ASCII
 @'
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import site_server as site
keys=json.loads(Path(__file__).with_name('keys.json').read_text('ascii'))
site.password_record=Path(__file__).with_name('website.auth').read_text('ascii').strip()
site.api.secret=keys['invoice']
site.calculate(*site.snapshot(),3)
site.api.uvicorn.run(site.app,host='127.0.0.1',port=8766,access_log=False,proxy_headers=False)
'@ | Set-Content "$root\start.py" -Encoding ASCII
 $act1=New-ScheduledTaskAction -Execute $py -Argument '-B "C:\Program Files\UITM Uptime\start.py"' -WorkingDirectory $root
 $act2=New-ScheduledTaskAction -Execute $caddy -Argument 'run --config C:\Caddy\Caddyfile-duckdns --adapter caddyfile --envfile "C:\Program Files\UITM Uptime\dns.env"' -WorkingDirectory 'C:\Caddy'
 $boot=New-ScheduledTaskTrigger -AtStartup
 $repeat=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)
 $settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
 $settings.ExecutionTimeLimit='PT0S'
 $actions=@($act1,$act2)
 for($i=0;$i -lt 2;$i++){
    Register-ScheduledTask -TaskName $names[$i] -Action $actions[$i] -Trigger @($boot,$repeat) -Settings $settings -User $account -Password ($cred.GetNetworkCredential().Password) -RunLevel Limited -Description 'UITM office forecast. At boot and every two minutes if stopped.' | Out-Null
    $created+=$names[$i]
 }
 foreach($name in $names){Start-ScheduledTask -TaskName $name}
} catch {
 foreach($name in $created){Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue}
 Write-Warning 'Setup failed. Review the error. The old launchers remain unchanged.'
 throw
}
Write-Host "Tasks installed. Checking SQL forecast and HTTPS..."
$verified=$false
for($i=0;$i -lt 15;$i++){
 Start-Sleep -Seconds 3
 try {
   $result=Invoke-RestMethod -Uri 'http://127.0.0.1:8766/health' -TimeoutSec 10
   $online=Invoke-RestMethod -Uri "https://${Domain}:8443/health" -TimeoutSec 5
   if($online.api -eq 'running' -and $result.api -eq 'running'){
      $verified=$true
      Write-Host "PASS: Website and HTTPS are up. Sign in to test the forecast." -ForegroundColor Green
      Write-Host "New invoice key saved in $root\keys.json. Do not share this file."
      break
   }
 }catch{ $why=$_.Exception.Message }
}
if($verified){
 & "$PSScriptRoot\Enable-Deploy.ps1" -PrivateRepo:$PrivateRepo
 return
}
Get-ScheduledTask -TaskName $names | Format-Table TaskName,State
Write-Warning "Tasks registered but verification failed. $why"
}
