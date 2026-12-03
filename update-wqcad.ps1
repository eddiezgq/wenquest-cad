# 问渠 CAD 本机升级（Eddie 12-03：“我不想每次下载安装”）：不下载安装包，一条命令升到最新测试版。
#   powershell -ExecutionPolicy Bypass -File $HOME\Projects\wenquest-cad\update-wqcad.ps1
# 做两件事：① git pull 更新本仓库（问渠界面层、脚本）；② 跑 ai-wqcad.ps1（AI 工作台取它写着的固定提交，并装问渠界面层）。
# 可重复运行。不调用 AI 模型，不读写密钥。升级前请先关掉问渠 CAD。
param([string]$Root = "C:\wqcad")

$Kit = $PSScriptRoot
Write-Host "[1/2] 更新 $Kit" -ForegroundColor Cyan
git -C $Kit pull --ff-only
if ($LASTEXITCODE -ne 0) { Write-Host "git pull 失败：把上面的字发给 Claude" -ForegroundColor Red; exit 1 }
Write-Host "[2/2] 装 AI 工作台和问渠界面层" -ForegroundColor Cyan
# 新开一个 PowerShell 跑，用的是刚拉下来的 ai-wqcad.ps1
powershell -ExecutionPolicy Bypass -File (Join-Path $Kit "ai-wqcad.ps1") -Root $Root
if ($LASTEXITCODE -ne 0) { Write-Host "升级失败：把 logs 里最新的 ai- 开头的文件发给 Claude" -ForegroundColor Red; exit 1 }
Write-Host "升级完成：重新打开问渠 CAD" -ForegroundColor Green
