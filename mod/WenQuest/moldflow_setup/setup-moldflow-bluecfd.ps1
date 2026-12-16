# 问渠 CAD 填充分析：在 Windows 上装求解器（一次就行，要半小时到一小时）。不用 WSL。
# 装 blueCFD-Core 2020-1（OpenFOAM 8 的 Windows 原生版，免费、GPL），再当场编译 openInjMoldSim（打问渠的 OpenFOAM 8 补丁）。
# 用法：右键“用 PowerShell 运行”，或 powershell -ExecutionPolicy Bypass -File setup-moldflow-bluecfd.ps1
# 装 blueCFD 要管理员权限（装到 C:\Program Files；路径用短名 C:\PROGRA~1，OpenFOAM 的编译工具不认带空格的路径）。
param([string]$Url = "https://github.com/blueCFD/Core/releases/download/blueCFD-Core-2020-1/blueCFD-Core-2020-1-win64-setup.exe",
      [string]$Dir = "C:\PROGRA~1\blueCFD-Core-2020", [string]$Ref = "v7.1")
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$bash = Join-Path $Dir "msys64\usr\bin\bash.exe"
if (-not (Test-Path $bash)) {
  $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  if (-not $isAdmin) {
    Write-Host "装 blueCFD 要管理员权限，弹出的窗口里点“是”……"
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`" -Url `"$Url`" -Dir `"$Dir`" -Ref $Ref"
    exit
  }
  $tmp = Join-Path $env:TEMP "wq-bluecfd"; New-Item -ItemType Directory -Force $tmp | Out-Null
  $exe = Join-Path $tmp "blueCFD-Core-2020-1-win64-setup.exe"; $log = Join-Path $tmp "install.log"
  Write-Host "下载 blueCFD-Core 2020-1（约 1 GB）……"
  curl.exe -sSL -o $exe $Url
  if ($LASTEXITCODE -ne 0) { throw "下载失败（$LASTEXITCODE）" }
  Write-Host "安装 blueCFD（20–40 分钟）……"
  $p = Start-Process $exe -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/DIR=$Dir", "/LOG=$log" -PassThru
  # 安装包最后会弹出 MS-MPI 的安装界面（静默安装也弹）：看到“Installation process succeeded”就收掉它，再静默装 MS-MPI
  $done = $false
  for ($i = 0; $i -lt 240 -and -not $p.HasExited; $i++) {
    Start-Sleep 15
    if ((Test-Path $log) -and (Select-String -Path $log -Pattern 'Installation process succeeded' -Quiet)) { $done = $true; break }
  }
  if ($done) {
    Start-Sleep 20
    Get-Process | Where-Object { $_.Name -like 'MSMpiSetup*' } | Stop-Process -Force -ErrorAction SilentlyContinue
    $m = Join-Path $Dir "AddOns\MSMPI71_MSMpiSetup.exe"
    if (Test-Path $m) { Start-Process $m -ArgumentList '-unattend' -Wait }
    if (-not $p.HasExited) { $p.WaitForExit(60000) | Out-Null; if (-not $p.HasExited) { $p.Kill() } }
  }
  if (-not (Test-Path $bash)) { throw "blueCFD 没装好，安装日志：$log" }
}
$brc = "/" + $Dir.Substring(0, 1).ToLower() + $Dir.Substring(2).Replace("\", "/") + "/OpenFOAM-8/etc/bashrc"
$sh = (Join-Path $here "build-moldflow-bluecfd.sh")
function MsysPath([string]$p) { "/" + $p.Substring(0, 1).ToLower() + $p.Substring(2).Replace("\", "/") }
$shm = MsysPath $sh
$pm = MsysPath (Join-Path $here "openInjMoldSim-of8.patch")
$env:MSYSTEM = "MINGW64"; $env:CHERE_INVOKING = "1"
& $bash -l -c "tr -d '\r' < '$shm' > /tmp/wq-build-moldflow.sh && cp '$pm' /tmp/openInjMoldSim-of8.patch && bash /tmp/wq-build-moldflow.sh '$brc' '$Ref'"
if ($LASTEXITCODE -ne 0) { throw "编译 openInjMoldSim 失败（退出码 $LASTEXITCODE）" }
Write-Host "装好了。回到问渠 CAD，“填充分析”页点“计算”。"
