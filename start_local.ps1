param([string]$MailpitPath = '')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $Python) -or -not (Test-Path '.env')) { throw 'Run setup_local.ps1 first.' }
if (-not $MailpitPath) {
    if (Test-Path 'tools\mailpit.exe') { $MailpitPath = Join-Path $PSScriptRoot 'tools\mailpit.exe' }
    else { $found = Get-Command mailpit -ErrorAction SilentlyContinue; if ($found) { $MailpitPath = $found.Source } }
}
if (-not $MailpitPath) { throw 'Download Mailpit from its official GitHub release, extract mailpit.exe into tools\, or pass -MailpitPath. See README.md.' }
function Port-InUse([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1',$Port); return $true } catch { return $false } finally { $client.Dispose() }
}
foreach ($Port in @(8000,8025,1025)) { if (Port-InUse $Port) { throw "Port $Port is already in use. Stop the previous local stack first." } }
# Do not inherit Mailpit relay/forwarding options from a developer shell.
Get-ChildItem Env:MP_* | ForEach-Object { Remove-Item ("Env:" + $_.Name) }
$Children = @()
try {
    & $Python manage.py check; if ($LASTEXITCODE -ne 0) { throw 'Application configuration check failed.' }
    $Children += Start-Process -FilePath $MailpitPath -ArgumentList '--listen','127.0.0.1:8025','--smtp','127.0.0.1:1025','--disable-version-check' -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
    Start-Sleep -Seconds 2
    if ($Children[0].HasExited) { throw 'Mailpit did not start. Check its output.' }
    $Children += Start-Process -FilePath $Python -ArgumentList 'manage.py','runworker' -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
    Write-Host 'Application: http://localhost:8000 | Test inbox: http://localhost:8025'
    Write-Host 'Press Ctrl+C to stop the local processes started here.'
    & $Python manage.py runserver 127.0.0.1:8000 --noreload
} finally {
    foreach ($Child in $Children) { if (-not $Child.HasExited) { Stop-Process -Id $Child.Id -ErrorAction SilentlyContinue } }
}
