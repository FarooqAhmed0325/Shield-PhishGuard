param([switch]$ExistingDatabase)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run-Checked { param([string]$Program,[string[]]$Arguments) & $Program @Arguments; if ($LASTEXITCODE -ne 0) { throw "Command failed: $Program" } }
try {
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        $PythonVersion = $null
        $Launcher = if (Get-Command py -ErrorAction SilentlyContinue) { 'py' } else { 'python' }
        foreach ($Candidate in @('-3.14','-3.12')) {
            if ($Launcher -eq 'python') { if ($Candidate -ne '-3.14') { continue }; & python --version *> $null } else { & py $Candidate --version *> $null }
            if ($LASTEXITCODE -eq 0) { $PythonVersion = $Candidate; break }
        }
        if (-not $PythonVersion) { throw 'Install Python 3.14 (recommended) or Python 3.12, 64-bit. The Python launcher is optional when the `python` command points to Python 3.14.' }
        Write-Host "Creating the virtual environment with Python $PythonVersion"
        if ($Launcher -eq 'python') { Run-Checked 'python' @('-m','venv','.venv') } else { Run-Checked 'py' @($PythonVersion,'-m','venv','.venv') }
    }
    $Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $PythonVersionOutput = & $Python --version
    if ($LASTEXITCODE -ne 0) { throw 'The project virtual environment could not start.' }
    Write-Host "Using $PythonVersionOutput"
    Run-Checked $Python @('-m','pip','install','--upgrade','pip')
    Run-Checked $Python @('-m','pip','install','-r','requirements.txt')
    if ($ExistingDatabase) { Run-Checked $Python @('scripts/configure.py','--existing') } else { Run-Checked $Python @('scripts/configure.py') }
    Run-Checked $Python @('scripts/fetch_mailpit.py')
    Run-Checked $Python @('manage.py','check')
    Run-Checked $Python @('manage.py','migrate','--noinput')
    Run-Checked $Python @('manage.py','seed_demo')
    Write-Host 'Create your private platform-owner account (no default administrator password).'
    Run-Checked $Python @('manage.py','createplatformadmin')
    Write-Host 'Setup complete. Run .\start_local.ps1. Demo company credentials: .demo-credentials.txt'
} catch { Write-Error $_; exit 1 }
