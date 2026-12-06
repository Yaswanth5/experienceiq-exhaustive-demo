<#
.SYNOPSIS
  ExperienceIQ demo V2: one entry point for the local demonstration. Everything runs on 127.0.0.1.

.EXAMPLE
  .\scripts\demo.ps1 check       # V1 integrity guard and the demo V2 tests
  .\scripts\demo.ps1 dashboard   # review dashboard at http://127.0.0.1:8765
  .\scripts\demo.ps1 smoke       # 14-visit development run on a new database
  .\scripts\demo.ps1 release10   # full 70-visit release 1.0 run, evidence pack and score
  .\scripts\demo.ps1 agents      # four-agent sessions (Claude Code subscription login only)
  .\scripts\demo.ps1 release11   # rerun with exactly the changes approved in the review log
  .\scripts\demo.ps1 compare     # before/after comparison
  .\scripts\demo.ps1 report      # submission report (Markdown, HTML, PDF)
#>
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("check", "dashboard", "smoke", "release10", "agents", "release11", "compare", "report")]
  [string]$Step,
  [string]$Label = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Python environment not found: $py" }

function Get-Latest([string]$Pattern) {
  $file = Get-ChildItem $Pattern -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
  if (-not $file) { throw "Nothing matches $Pattern" }
  return $file
}

function Get-RunPack([string]$RunLabel) {
  $report = Get-Latest "demo\v2\simulation\runs\$RunLabel-RUN-*.json"
  $run = $report.BaseName.Substring($RunLabel.Length + 1)
  $pack = Get-Latest "demo\v2\evidence\$run-*.json"
  return @($report, $run, $pack)
}

switch ($Step) {
  "check" { & $py -m pytest -W error -q tests/test_demo_integrity.py tests/test_demo_v2.py tests/test_plan_isolation.py }
  "dashboard" { & $py -m backend.demo_v2.dashboard }
  "smoke" {
    if (-not $Label) { $Label = "smoke-" + (Get-Date -Format "yyyyMMddHHmmss") }
    & $py -m backend.demo_v2.pipeline --label $Label --release 1.0 --smoke
  }
  "release10" {
    if (-not $Label) { $Label = "release-1.0" }
    & $py -m backend.demo_v2.pipeline --label $Label --release 1.0
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $report, $run, $pack = Get-RunPack $Label
    & $py -m backend.demo_v2.score --report $report.FullName --pack $pack.FullName
  }
  "agents" {
    $report, $run, $pack = Get-RunPack "release-1.0"
    & $py -m backend.demo_v2.agent_sessions --run $run --pack $pack.FullName
  }
  "release11" {
    if (-not $Label) { $Label = "release-1.1" }
    & $py -m backend.demo_v2.pipeline --label $Label --release 1.1 --from-decisions
  }
  "compare" { & $py -m backend.demo_v2.compare }
  "report" { & $py -m backend.demo_v2.report }
}
exit $LASTEXITCODE
