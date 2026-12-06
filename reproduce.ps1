# Reproduce the results:  powershell -ExecutionPolicy Bypass -File .\reproduce.ps1
# Runs the test suite, the robustness test (rule-generated gold), the DEVELOPMENT real-case comparison
# and the metamorphic suite (every arm; llm, consensus and b1 need Ollama).
# It never scores the held-out test split. Results are copied to results\<timestamp>\.
Set-Location $PSScriptRoot
$ErrorActionPreference = "Stop"
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Run setup.ps1 first (.venv not found)." }
Remove-Item Env:\RADS_RUN_TEST -ErrorAction SilentlyContinue        # make sure the test guard stays closed
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path "results" $stamp
New-Item -ItemType Directory -Force $out | Out-Null

Write-Host "1/4 Test suite" -ForegroundColor Green
& $py -m pytest -q 2>&1 | Tee-Object -FilePath (Join-Path $out "pytest.txt")
if ($LASTEXITCODE -ne 0) { throw "Tests failed; see $out\pytest.txt" }
# The two CT-geometry tests need numpy, which lives only in .venv-data (the app's .venv stays without it),
# so they skip above and are run here instead. If .venv-data is missing, say so rather than pass silently.
$pyData = ".\.venv-data\Scripts\python.exe"
if (Test-Path $pyData) {
    & $pyData -m pytest -q -rs tests\test_data_acquisition.py -k "max_axial or nrrd" 2>&1 | Tee-Object -Append -FilePath (Join-Path $out "pytest.txt")
    if ($LASTEXITCODE -ne 0) { throw "numpy tests failed; see $out\pytest.txt" }
} else {
    Write-Host "  .venv-data not found: the 2 numpy tests (CT geometry, NRRD reader) were NOT run" -ForegroundColor Yellow
}

Write-Host "2/4 Robustness test (rule-generated gold), 200 reports" -ForegroundColor Green
& $py -m radsenvelope.evaluation.benchmark --n 200 --seed 7 --compare 2>&1 | Tee-Object -FilePath (Join-Path $out "robustness.txt")
Copy-Item data\benchmark\results_comparison.json $out

Write-Host "3/4 Real cases, development split" -ForegroundColor Green
& $py -m radsenvelope.evaluation.real_cases --compare --split dev 2>&1 | Tee-Object -FilePath (Join-Path $out "real_dev.txt")
Copy-Item data\real\results.comparison.dev.json $out

Write-Host "4/4 Metamorphic suite (real reports, every arm)" -ForegroundColor Green
foreach ($arm in @(@("--extractor", "lexicon"), @("--extractor", "llm"), @("--extractor", "consensus"), @("--arm", "b1"))) {
    & $py -m radsenvelope.evaluation.metamorphic_run @arm 2>&1 | Tee-Object -FilePath (Join-Path $out "metamorphic.txt") -Append
    if ($LASTEXITCODE -ne 0) { throw "Metamorphic run failed ($($arm -join ' ')); see $out\metamorphic.txt" }
}
Copy-Item data\metamorphic\*.json $out

Write-Host "Done. Results in $out" -ForegroundColor Green
