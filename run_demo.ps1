# Run Threadkeeper (fbvault.py) on the bundled demo data (10 fake conversations) and open the result.
#   powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python demo\make_demo.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python fbvault\fbvault.py scan --src demo\data
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python fbvault\fbvault.py build --src demo\data --out demo\vault
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python fbvault\fbvault.py verify --out demo\vault --media
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Start-Process (Join-Path $PSScriptRoot "demo\vault\index.html")
