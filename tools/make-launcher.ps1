# 问渠 CAD 开发版桌面快捷方式：不带黑色命令行窗口（0.7.5 补充第 8 条，2026-12-05 Eddie 确认）
# WenQuestCAD.cmd 经 pixi run 启动 FreeCAD，要等 FreeCAD 退出；Windows 11 默认用“终端”托管命令行，
# 快捷方式的“最小化”不起作用，黑框一直挡在屏幕中间，关掉它 CAD 也跟着关。
# 这里写一个 WenQuestCAD.vbs，用隐藏窗口运行 WenQuestCAD.cmd（输出写 logs\launch.log），桌面快捷方式指向它。
# 单独运行：powershell -ExecutionPolicy Bypass -File tools\make-launcher.ps1 [-Root C:\wqcad]
param([string]$Root = "C:\wqcad")
$ErrorActionPreference = "Stop"
$Launcher = Join-Path $Root "WenQuestCAD.cmd"
if (-not (Test-Path -LiteralPath $Launcher)) { throw "找不到 $Launcher（先运行 tests-wqcad.ps1）" }
$Exe = Join-Path $Root "FreeCAD\.pixi\envs\default\Library\bin\FreeCAD.exe"
New-Item -ItemType Directory -Force -Path (Join-Path $Root "logs") | Out-Null
$vbs = Join-Path $Root "WenQuestCAD.vbs"
$vbsText = @'
' WenQuest CAD launcher without a console window (0.7.5 item 8). Output goes to logs\launch.log.
Set fso = CreateObject("Scripting.FileSystemObject")
d = fso.GetParentFolderName(WScript.ScriptFullName)
q = Chr(34)
CreateObject("WScript.Shell").Run "cmd /c " & q & q & d & "\WenQuestCAD.cmd" & q & " > " & q & d & "\logs\launch.log" & q & " 2>&1" & q, 0, False
'@
[System.IO.File]::WriteAllText($vbs, ($vbsText -replace "`r?`n", "`r`n"), (New-Object System.Text.ASCIIEncoding))
# WScript.Shell 处理不了中文文件名：先用英文名建快捷方式，再改名
$desk = [Environment]::GetFolderPath("Desktop")
$tmpLnk = Join-Path $desk "WenQuestCAD.lnk"
$lnk = Join-Path $desk "问渠 CAD.lnk"
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($tmpLnk)
$sc.TargetPath = Join-Path $env:SystemRoot "System32\wscript.exe"
$sc.Arguments = "`"$vbs`""
$sc.WorkingDirectory = $Root
$sc.WindowStyle = 1
if (Test-Path -LiteralPath $Exe) { $sc.IconLocation = "$Exe,0" }
$sc.Save()
if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force }
Move-Item -LiteralPath $tmpLnk -Destination $lnk -Force
Write-Output "桌面快捷方式已更新：$lnk → $vbs（启动输出：$(Join-Path $Root 'logs\launch.log')）"
