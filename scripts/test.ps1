# 质量门禁：ruff 检查 + 格式检查 + pytest
# 兼容 Windows PowerShell 5.1 与 PowerShell 7
[CmdletBinding()]
param(
    [switch]$NoLint
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    $VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $VenvPython) {
        $PythonExe = $VenvPython
    } else {
        $PythonExe = "python"
    }

    if (-not $NoLint) {
        & $PythonExe -m ruff check src tests
        if ($LASTEXITCODE -ne 0) { throw "ruff check 未通过" }

        & $PythonExe -m ruff format --check src tests
        if ($LASTEXITCODE -ne 0) { throw "ruff format 未通过" }
    }

    & $PythonExe -m pytest
    if ($LASTEXITCODE -ne 0) { throw "pytest 未通过" }

    Write-Host "质量门禁通过。"
}
finally {
    Pop-Location
}
