# 装好以后真把界面打开（11-22：之前只在打包机上检查，打包机上路径正好存在，“找不到 Qt 界面插件”没查出来）。
# 静默安装 → 按启动器的办法设环境 → FreeCAD.exe 跑一个小宏（8 秒后写一个文件、关窗口）→ 等那个文件。
#   pwsh installer/gui-check.ps1 -Setup <安装包.exe> [-Dir <装到哪里>] [-Hide <打包机环境目录：检查时先改名藏起来>]
#   -Macro <宏文件> -MaxWait <秒>：改跑这个宏（对标实测 tools/bench_sw.py），宏跑完自己写 $env:WQ_FLAG
#   -AddMod <目录[;目录…]>：装好后把这些模块目录拷进 Library\Mod（对标实测：不重新打包，测仓库里最新的 mod\WenQuest）
param(
  [Parameter(Mandatory = $true)][string]$Setup,
  [string]$Dir = "",
  [string]$Hide = "",
  [string]$Macro = "",     # 给了就跑这个宏，不跑默认的小宏
  [int]$MaxWait = 300,
  [string]$AddMod = "",
  [string]$PipReq = "",    # 第 187 轮：装好后用装好的 Python 装这个 requirements（问渠电子、问渠轴承要的包）
  [string]$AiLib = "",     # 给了就把这个目录（freecad_addon.bundle 生成的 AI 工作台包）盖到装好的 Mod\FreeCADAIParts\lib 上：测待测提交，不重新打包
  [switch]$WaitExit,       # 宏写完标志以后等程序自己退出，退出码不是 0 就算不过（tools/quit_check.py）
  [string]$Cdb = "",       # 给了文件名就挂上调试器：每次非法内存访问记一份本机栈（模块 + 函数），程序照常往下跑；崩掉时另记 ==FATAL
  [switch]$SoftGL          # GitHub 的 Windows 机器没有显卡驱动（只有 OpenGL 1.1）：检查时临时放 Mesa 软件渲染，查完删掉
)
$ErrorActionPreference = "Stop"
$userMacro = $Macro        # PowerShell 变量不分大小写：下面的 $macro 会盖掉参数，先存一份
$sargs = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=$env:RUNNER_TEMP\gui-setup.log")
if ($Dir) { $sargs += "/DIR=$Dir" }
$p = Start-Process -FilePath $Setup -ArgumentList $sargs -Wait -PassThru
if ($p.ExitCode -ne 0) { Get-Content "$env:RUNNER_TEMP\gui-setup.log" -Tail 30; throw "安装失败 $($p.ExitCode)" }
if (-not $Dir) {
  $Dir = @("WenQuestCAD", "WenQuest FEA", "WenQuest MBD") | ForEach-Object { Join-Path $env:ProgramFiles $_ } | Where-Object { Test-Path $_ } | Select-Object -First 1
}
Write-Host "装在：$Dir"
$bin = Join-Path $Dir "bin"
if (Test-Path "$Dir\WenQuestCAD.cmd") {          # 问渠 CAD：照启动器设环境
  $cp = "$Dir\env"; $bin = "$cp\Library\bin"
  $env:CONDA_PREFIX = $cp; $env:PYTHONHOME = $cp; $env:PYTHONUTF8 = "1"
  $env:PATH = "$cp;$cp\Library\mingw-w64\bin;$cp\Library\usr\bin;$cp\Library\bin;$cp\Scripts;$cp\bin;$env:PATH"
  $line = Select-String -Path "$Dir\WenQuestCAD.cmd" -Pattern 'set "QT_PLUGIN_PATH=' -List
  if ($line) { $env:QT_PLUGIN_PATH = "$cp\Library\lib\qt6\plugins" }
}
if ($AddMod) {
  foreach ($one in ($AddMod -split ";" | Where-Object { $_ })) {   # 几个模块用分号隔开（第十八轮：问渠钣金扩展也要换新）
    $modDst = Join-Path (Split-Path $bin) ("Mod\" + (Split-Path $one -Leaf))
    if (Test-Path $modDst) { Remove-Item -Recurse -Force $modDst }
    Copy-Item -Recurse $one $modDst
    Remove-Item -Recurse -Force (Join-Path $modDst "tests") -ErrorAction SilentlyContinue
    Write-Host "拷进模块：$modDst"
  }
}
if ($PipReq) {
  $py = Join-Path (Split-Path $bin) "..\python.exe"
  if (-not (Test-Path $py)) { $py = Join-Path (Split-Path (Split-Path $bin)) "python.exe" }
  & $py -m pip install --disable-pip-version-check --no-warn-script-location -r $PipReq
  if ($LASTEXITCODE -ne 0) { throw "pip install -r $PipReq" }
  Write-Host "装好 Python 包：$PipReq（$py）"
}
Get-ChildItem $Dir -Recurse -Include qt.conf, qt6.conf, qt5.conf -ErrorAction SilentlyContinue | ForEach-Object {
  Write-Host "--- $($_.FullName)"; Get-Content $_.FullName | Select-Object -First 4 | ForEach-Object { Write-Host "  $_" }
}
if ($AiLib) {
  $libDst = Join-Path (Split-Path $bin) "Mod\FreeCADAIParts\lib"
  if (-not (Test-Path $libDst)) { throw "没找到 AI 工作台：$libDst" }
  Copy-Item -Recurse -Force (Join-Path $AiLib "*") $libDst     # 源码 .py 比旁边的字节码 .pyc 先被导入
  Write-Host "AI 工作台换成：$AiLib"
}
$added = @()
if ($SoftGL) {
  $h = @{}; if ($env:GH_TOKEN) { $h.Authorization = "Bearer $env:GH_TOKEN" }
  $rel = Invoke-RestMethod -Headers $h https://api.github.com/repos/pal1000/mesa-dist-win/releases/latest
  $a = $rel.assets | Where-Object { $_.name -match '^mesa3d-.*-release-msvc\.7z$' } | Select-Object -First 1
  if (-not $a) { throw "没找到 Mesa 软件渲染包" }
  $z = "$env:RUNNER_TEMP\mesa.7z"; Invoke-WebRequest -UseBasicParsing $a.browser_download_url -OutFile $z
  & 7z x $z "-o$env:RUNNER_TEMP\mesa" -y | Out-Null
  foreach ($f in Get-ChildItem "$env:RUNNER_TEMP\mesa\x64" -Filter *.dll) {
    if (-not (Test-Path (Join-Path $bin $f.Name))) { Copy-Item $f.FullName $bin; $added += (Join-Path $bin $f.Name) }
  }
  $env:GALLIUM_DRIVER = "llvmpipe"
  Write-Host "临时放了 Mesa（$($a.name)）：$($added.Count) 个 dll"
}
$hidden = $null
if ($Hide -and (Test-Path $Hide)) { $hidden = "$Hide.hidden-for-gui-check"; Rename-Item $Hide $hidden; Write-Host "暂时藏起：$Hide" }
try {
  $flag = "$env:RUNNER_TEMP\gui_ok.txt"
  Remove-Item $flag -ErrorAction SilentlyContinue
  $macro = "$env:RUNNER_TEMP\guicheck.FCMacro"
  $env:WQ_FLAG = $flag
  $py = @(
    "import FreeCAD, FreeCADGui",
    "from PySide import QtCore",
    "def done():",
    "    open(r'$flag', 'w').write('ok ' + '.'.join(FreeCAD.Version()[:3]))",
    "    FreeCADGui.getMainWindow().close()",
    "QtCore.QTimer.singleShot(8000, done)"
  )
  [IO.File]::WriteAllLines($macro, $py, (New-Object Text.UTF8Encoding $false))
  if ($userMacro) { $macro = (Resolve-Path $userMacro).Path; Write-Host "跑宏：$macro" }
  $fc = Start-Process -FilePath "$bin\FreeCAD.exe" -ArgumentList "`"$macro`"" -WorkingDirectory $bin -PassThru `
        -RedirectStandardOutput "$env:RUNNER_TEMP\fc_out.txt" -RedirectStandardError "$env:RUNNER_TEMP\fc_err.txt"
  $null = $fc.Handle       # 先取一次，进程退出以后才拿得到退出码
  if ($Cdb) {
    $exe = "${env:ProgramFiles(x86)}\Windows Kits\10\Debuggers\x64\cdb.exe"
    if (-not (Test-Path $exe)) { throw "这台机器没有 cdb" }
    New-Item -ItemType Directory -Force (Split-Path $Cdb) | Out-Null
    Start-Job -ArgumentList $exe, $Cdb, $fc.Id -ScriptBlock {
      param($exe, $log, $id)
      while (-not (Get-Process -Id $id).MainWindowTitle) { Start-Sleep 1 }
      & $exe -p $id -logo $log -c 'sxi eh; sxi ld; sxi ud; sxi *; sxe -c ".echo ==AV; .exr -1; r; kn 60; gn" -c2 ".echo ==FATAL; kn 80; q" av; sxe -c ".echo ==BP; kn 60; gn" bpe; g'
    } | Out-Null
  }
  $t = 0
  Add-Type -AssemblyName Microsoft.VisualBasic, System.Windows.Forms
  $lic = $false
  while (-not (Test-Path $flag) -and -not $fc.HasExited -and $t -lt $MaxWait) {
    Start-Sleep 2; $t += 2
    $title = (Get-Process -Id $fc.Id -ErrorAction SilentlyContinue).MainWindowTitle
    if ($title -like "*WenQuest licence*") {     # 问渠 CAD 没有授权时启动会问授权码：说明界面已经起来了；按 Esc 跳过，接着启动
      if (-not $lic) { Write-Host "启动时弹出授权对话框（$t 秒）：界面已起来，按 Esc 跳过" }
      $lic = $true
      try { [Microsoft.VisualBasic.Interaction]::AppActivate($fc.Id) | Out-Null; Start-Sleep 1; [System.Windows.Forms.SendKeys]::SendWait("{ESC}") } catch { Write-Host "按键失败：$_" }
    }
  }
  Start-Sleep 3
  Write-Host "--- stderr"; Get-Content "$env:RUNNER_TEMP\fc_err.txt" -Tail 120 -ErrorAction SilentlyContinue
  if (-not (Test-Path $flag)) {
    # 打不开：截个屏、列出窗口标题（多半是有对话框挡住了），工作流把截图存成附件
    $wins = Get-Process | Where-Object { $_.MainWindowTitle } | ForEach-Object { "$($_.ProcessName): $($_.MainWindowTitle)" }
    Write-Host "--- 窗口"; $wins | ForEach-Object { Write-Host "  $_" }
    Write-Host "--- stdout"; Get-Content "$env:RUNNER_TEMP\fc_out.txt" -Tail 30 -ErrorAction SilentlyContinue
    try {
      Add-Type -AssemblyName System.Windows.Forms, System.Drawing
      $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
      $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
      [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
      $bmp.Save("$env:RUNNER_TEMP\gui-fail.png")
      Write-Host "截图：$env:RUNNER_TEMP\gui-fail.png"
    } catch { Write-Host "截图失败：$_" }
    throw "界面没打开（$t 秒）"
  }
  Write-Host "界面打开了：$(Get-Content $flag)"
  if ($WaitExit) {
    if ((Get-Content $flag -Raw) -notlike "ok*") { throw "宏出错" }
    if (-not $fc.WaitForExit(120000)) { throw "关了主窗口，120 秒还没退出" }
    Write-Host "RESULT 退出码 $($fc.ExitCode)（0x$('{0:X8}' -f $fc.ExitCode)）"
    if ($fc.ExitCode -ne 0) { throw "退出时出错" }
  }
} finally {
  if ($fc -and -not $fc.HasExited) { Stop-Process -Id $fc.Id -Force -ErrorAction SilentlyContinue; Start-Sleep 2 }
  if ($hidden) { Rename-Item $hidden (Split-Path $Hide -Leaf); Write-Host "已放回：$Hide" }
  foreach ($f in $added) { Remove-Item $f -Force -ErrorAction SilentlyContinue }
}
