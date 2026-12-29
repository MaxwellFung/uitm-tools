# Run in 64-bit Windows PowerShell as administrator on the AutoCount host.
[CmdletBinding()]
param([switch]$PrivateRepo,[ValidatePattern('^[a-z0-9-]+[.]duckdns[.]org$')][string]$Domain='uitm-tools.duckdns.org',
      [ipaddress]$Address='192.168.1.13')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$src=$PSScriptRoot
$base='C:\AutoCount-Invoices'
$homeDir='C:\Program Files\UITM Uptime'
$names=@('UITM Forecast','UITM Caddy')
$python="$base\runtime\python.exe"
$proxy='C:\Caddy\caddy-duckdns.exe'
$conf='C:\Caddy\Caddyfile-duckdns'
if(![Environment]::Is64BitProcess -or $env:COMPUTERNAME -ne 'DB-SERVER' -or !([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){
 throw 'Run 64-bit Windows PowerShell as Administrator on DB-SERVER.'
}
if(!(Get-NetIPAddress -IPAddress $Address.IPAddressToString -AddressFamily IPv4 -ErrorAction SilentlyContinue)){throw "Server address $Address is missing. Check the LAN address."}
if($Address.IPAddressToString -notlike '192.168.1.*'){throw 'Expected the office 192.168.1.0/24 subnet.'}
if([Net.Dns]::GetHostAddresses($Domain).IPAddressToString -notcontains $Address.IPAddressToString){throw "Set $Domain to $Address in DuckDNS or the office DNS server first."}
if((Get-Service 'MSSQL$A2006').Status -ne 'Running'){throw 'Start the AutoCount SQL Server A2006 instance first.'}
$found=@(Get-ScheduledTask -TaskPath '\' -TaskName $names -ErrorAction SilentlyContinue)
if($found.Count){
 if($found.Count -ne 2 -or !(Test-Path "$homeDir\keys.json")){throw 'Incomplete installation. See Recovery.txt. No tasks changed.'}
 foreach($t in $found){
  if($t.Principal.UserId -ne (Get-LocalUser readonly).SID.Value -and $t.Principal.UserId -notmatch '(^|\\)readonly$' -or $t.Actions[0].Execute -notin @($python,$proxy)){throw 'Unexpected task identity or executable. No changes made.'}
 }
 if(!(Test-Path "$homeDir\before-deploy.py") -or $PrivateRepo -or (Get-FileHash "$homeDir\start.py").Hash -ne (Get-FileHash "$src\deploy.py").Hash){
    & "$src\Enable-Deploy.ps1" -PrivateRepo:$PrivateRepo
    return
 }
 Write-Host 'Restarting the two existing UITM tasks. Passwords and SQL configuration stay unchanged.'
 foreach($t in $found){if($t.State -eq 'Running'){Stop-ScheduledTask -InputObject $t}}
 Start-Sleep 3
 foreach($t in $found){Start-ScheduledTask -InputObject $t}
 for($i=0;$i -lt 25;$i++){
   Start-Sleep 3
   try {if((Invoke-RestMethod "https://${Domain}:8443/health" -TimeoutSec 5).api -eq 'running'){Write-Host "PASS https://${Domain}:8443/";return}}catch{$last=$_.Exception.Message}
 }
 throw "Restart attempted. Check Task Scheduler and Recovery.txt. $last"
}
if(Test-Path $homeDir){throw 'Uptime directory already present without tasks. See Recovery.txt. No files overwritten.'}
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
function Get-UitmFile($uri,$dest,$sha){
 Invoke-WebRequest -Uri $uri -OutFile $dest -UseBasicParsing -TimeoutSec 600
 if($sha -and (Get-FileHash $dest -Algorithm SHA256).Hash -ne $sha){throw "Checksum failed for $dest"}
}
$temp=New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
try {
 if(!(Get-OdbcDriver -Name 'ODBC Driver 18 for SQL Server' -Platform '64-bit' -ErrorAction SilentlyContinue)){
  $msi=Join-Path $temp.FullName 'driver.msi'
  Get-UitmFile 'https://go.microsoft.com/fwlink/?linkid=2378279' $msi
  $sig=Get-AuthenticodeSignature $msi
  if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation,'){throw 'Driver signature invalid'}
  $proc=Start-Process msiexec.exe -ArgumentList "/i `"$msi`" /norestart" -Wait -PassThru
  if($proc.ExitCode -ne 0){throw "ODBC installer returned $($proc.ExitCode). Complete installation and retry."}
 }
 if(!(Test-Path $python)){
  Write-Host 'Downloading Python and locked Windows libraries...'
  $zip=Join-Path $temp.FullName 'package.zip'
  Get-UitmFile 'https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip' $zip '76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0'
  $rt=Join-Path $temp.FullName 'runtime'
  Expand-Archive $zip $rt
  foreach($wheel in (Get-Content "$src\runtime-lock.json" -Raw | ConvertFrom-Json)){
    Get-UitmFile $wheel.url $zip $wheel.hash
    Expand-Archive $zip "$rt\packages" -Force
  }
  # Wheel-specific DLLs must sit alongside the ODBC extension.
  foreach($folder in (Get-ChildItem "$rt\packages" -Directory -Filter '*.data')){
    foreach($part in 'platlib','purelib'){
      $lib=Join-Path $folder.FullName $part
      if(Test-Path $lib){Copy-Item "$lib\*" "$rt\packages" -Recurse -Force}
    }
  }
  @('python313.zip','.','packages','..') | Set-Content "$rt\python313._pth" -Encoding ASCII
  if(Test-Path "$base\runtime"){throw 'Incomplete runtime folder. Inspect before retrying.'}
  if(!(Test-Path $base)){New-Item -Type Directory -Path $base | Out-Null}
  Copy-Item $rt "$base\runtime" -Recurse
 }
 if(!(Test-Path "$base\api.py")){Copy-Item "$src\api.py" "$base\api.py"}
 & $python -B -c 'import api, pyodbc, fastapi, uvicorn'
 if($LASTEXITCODE){throw 'Runtime check failed.'}
 if(!(Test-Path 'C:\Caddy')){New-Item -Type Directory -Path 'C:\Caddy' | Out-Null}
 if(!(Test-Path $proxy)){
  $exe=Join-Path $temp.FullName 'caddy.exe'
  Get-UitmFile 'https://caddyserver.com/api/download?os=windows&arch=amd64&p=github.com%2Fcaddy-dns%2Fduckdns' $exe
  if((Get-Item $exe).Length -lt 1000000){throw "Caddy download failed"}
  Copy-Item $exe $proxy
 }
 if(!(& $proxy list-modules | Select-String '^dns[.]providers[.]duckdns\s*$')){throw 'Caddy needs the DuckDNS module.'}
 if(!(Test-Path $conf)){
   (Get-Content "$src\Caddyfile.template" -Raw).Replace('__IP__',$Address.IPAddressToString).Replace('__DOMAIN__',$Domain) | Set-Content $conf -Encoding ASCII
 }
 if(!(Get-LocalUser readonly -ErrorAction SilentlyContinue)){
   New-LocalUser -Name readonly -Password (Read-Host 'Choose a new Windows password for readonly' -AsSecureString) -Description 'UITM forecast reader' | Out-Null
   Add-LocalGroupMember -SID 'S-1-5-32-545' -Member "$env:COMPUTERNAME\readonly"
 }
 & $python -B "$src\prepare_database.py"
 if($LASTEXITCODE){throw 'Reporting setup did not complete.'}
 if(!(Get-NetFirewallRule -DisplayName 'UITM Trusted HTTPS' -ErrorAction SilentlyContinue)){
    New-NetFirewallRule -DisplayName 'UITM Trusted HTTPS' -Direction Inbound -Action Allow -Protocol TCP -Program $proxy -LocalPort 8443 -LocalAddress $Address.IPAddressToString -RemoteAddress '192.168.1.0/24' | Out-Null
 }
 & "$src\Install.ps1" -Domain $Domain -PrivateRepo:$PrivateRepo
} finally {
 Remove-Item -LiteralPath $temp.FullName -Recurse -Force
}
