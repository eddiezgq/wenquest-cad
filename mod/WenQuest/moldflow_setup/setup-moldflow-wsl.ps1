# 问渠 CAD 填充分析：在 Windows 上装求解器（一次就行，要几十分钟）。
# 用 WSL（Windows 自带的 Linux 子系统）装 Ubuntu 20.04，里面装 OpenFOAM 7、编译 openInjMoldSim。
# 用法：右键“用 PowerShell 运行”，或 powershell -ExecutionPolicy Bypass -File setup-moldflow-wsl.ps1
# 第一次启用 WSL 要管理员权限，可能要重启一次电脑，重启后再运行一次本脚本。
param([string]$Distro = "Ubuntu-20.04")
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$have = (wsl.exe -l -q 2>$null) -replace "`0", "" | Where-Object { $_.Trim() -eq $Distro }
if (-not $have) {
  Write-Host "安装 WSL 和 $Distro（要管理员权限；装完可能要重启，重启后再运行本脚本）……"
  wsl.exe --install -d $Distro --no-launch
  if ($LASTEXITCODE -ne 0) { throw "wsl --install 失败（退出码 $LASTEXITCODE）" }
  & "$env:LOCALAPPDATA\Microsoft\WindowsApps\ubuntu2004.exe" install --root 2>$null
}
$sh = (Join-Path $here "setup-moldflow.sh")
$wslPath = "/mnt/" + $sh.Substring(0, 1).ToLower() + $sh.Substring(2).Replace("\", "/")
Write-Host "在 $Distro 里装 OpenFOAM 7、编译 openInjMoldSim（几十分钟）……"
$wslPatch = $wslPath -replace 'setup-moldflow\.sh$', 'openInjMoldSim-of7-wq26.patch'
wsl.exe -d $Distro -u root -- bash -c "tr -d '\r' < '$wslPath' > /tmp/wq-setup-moldflow.sh && cp '$wslPatch' /tmp/openInjMoldSim-of7-wq26.patch && bash /tmp/wq-setup-moldflow.sh"
if ($LASTEXITCODE -ne 0) { throw "安装失败（退出码 $LASTEXITCODE）" }
Write-Host "装好了。回到问渠 CAD，“填充分析”页点“计算”。"
