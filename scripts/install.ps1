# 安装脚本：创建 .venv 并以可编辑模式安装本项目
# 兼容 Windows PowerShell 5.1 与 PowerShell 7
[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$SkipDev
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    $VenvPath = Join-Path $RepoRoot ".venv"
    if (-not (Test-Path $VenvPath)) {
        Write-Host "创建虚拟环境：$VenvPath"
        & $Python -m venv $VenvPath
        if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败，请确认 Python 3.11+ 可用" }
    }

    $VenvPython = Join-Path $VenvPath "Scripts\python.exe"
    if (-not (Test-Path $VenvPython)) { throw "未找到 $VenvPython" }

    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "升级 pip 失败" }

    if ($SkipDev) {
        & $VenvPython -m pip install -e .
    } else {
        & $VenvPython -m pip install -e ".[dev]"
    }
    if ($LASTEXITCODE -ne 0) { throw "安装失败" }

    Write-Host ""
    Write-Host "安装完成。激活环境：.\.venv\Scripts\Activate.ps1"
    Write-Host "运行示例：.\.venv\Scripts\python.exe -m xmind2obsidian --version"
}
finally {
    Pop-Location
}
