# Builds dist\SpinClicker.exe: one file, no console window.
#   powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --quiet -e ".[dev]"
& $py -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed; not building." }

& $py packaging\make_icon.py build\spinclicker.ico
& $py -m PyInstaller --noconfirm --clean packaging\SpinClicker.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$exe = Get-Item dist\SpinClicker.exe
"Built $($exe.FullName) ({0:N1} MB)" -f ($exe.Length / 1MB)
