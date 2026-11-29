# 转换包装脚本：优先使用 .venv，否则回退到当前 python
# 兼容 Windows PowerShell 5.1 与 PowerShell 7
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$InputPath,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [ValidateSet("tree", "flow")][string]$Mode = "tree",
    [ValidateSet("TD", "TB", "LR", "RL", "BT")][string]$Direction = "TD",
    [ValidateSet("md", "mmd", "both", "json")][string]$Format = "md",
    [switch]$Recursive,
    [switch]$SplitSheets,
    [switch]$Overwrite
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $PythonExe = $VenvPython
} else {
    $PythonExe = "python"
}

$Arguments = @(
    "-m", "xmind2obsidian", "convert",
    "-i", $InputPath,
    "-o", $OutputPath,
    "--mode", $Mode,
    "--direction", $Direction,
    "--format", $Format
)
if ($Recursive) { $Arguments += "--recursive" }
if ($SplitSheets) { $Arguments += "--split-sheets" }
if ($Overwrite) { $Arguments += "--overwrite" }

$env:PYTHONPATH = Join-Path $RepoRoot "src"
& $PythonExe @Arguments
exit $LASTEXITCODE
