# Windows installer: Python 3.12 and MSYS2 (for the Pango library WeasyPrint needs) via winget,
# then a Python virtual environment in .venv with the packages from requirements.txt.
# Run: powershell -ExecutionPolicy Bypass -File install.ps1
Set-Location $PSScriptRoot

function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Test-Python312 {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) { return $false }
    return [bool](py --list | Select-String '3\.12')
}

if (-not (Test-Python312)) {
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    Update-Path
    if (-not (Test-Python312)) { throw 'Python 3.12 is not available after install. Open a new terminal and run this script again.' }
}

# WeasyPrint looks for Pango in C:\msys64\ucrt64\bin by default.
if (-not (Test-Path 'C:\msys64\usr\bin\bash.exe')) {
    winget install -e --id MSYS2.MSYS2 --accept-package-agreements --accept-source-agreements
}
& 'C:\msys64\usr\bin\bash.exe' -lc 'pacman -S --needed --noconfirm mingw-w64-ucrt-x86_64-pango'
if ($LASTEXITCODE -ne 0) { throw 'Installing Pango with MSYS2 failed.' }

py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Creating .venv failed.' }
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Installing Python packages failed.' }
Write-Host 'Installed. Start the app with run.bat'
