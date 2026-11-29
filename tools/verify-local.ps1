# 问渠 CAD 测试版本机验证（Windows PowerShell 5 或 pwsh 都能跑）
#   用法：powershell -ExecutionPolicy Bypass -File verify-local.ps1 -Version 0.4.0-beta
#   做的事：从 GitHub 测试版下载安装包 → 核对 sha256 → 静默覆盖安装（装在原来的目录；会弹一次管理员确认）
#          → 无界面打开 → 书里 16 组 61 个回归测试 → AI 工作台端到端 → 0.4 多体新功能核对（只在 0.4 及以后）
#   结果写在 %USERPROFILE%\Downloads\wqcad-verify-<版本>\ 下，最后一行给“全部通过”或哪项没过。
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$InstallDir = "",
    [switch]$SkipInstall
)
$ErrorActionPreference = "Continue"   # FreeCADCmd 往 stderr 写字，Windows PowerShell 5 在 Stop 下会当成错误中断
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Repo = "https://github.com/eddiezgq/wenquest-cad"
$Raw = "https://raw.githubusercontent.com/eddiezgq/wenquest-cad/main"
$Work = Join-Path $env:USERPROFILE "Downloads\wqcad-verify-$Version"
New-Item -ItemType Directory -Force -Path $Work, "$Work\tests" | Out-Null
$bad = @()

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

if (-not $SkipInstall) {
    Step "1. 下载安装包（约 1.4 GB）"
    $exe = "$Work\WenQuestCAD-$Version-Setup.exe"
    $base = "$Repo/releases/download/v$Version/WenQuestCAD-$Version-Setup.exe"
    if (-not (Test-Path $exe)) { Invoke-WebRequest "$base" -OutFile $exe -UseBasicParsing -ErrorAction Stop }
    Invoke-WebRequest "$base.sha256" -OutFile "$exe.sha256" -UseBasicParsing -ErrorAction Stop
    $want = ((Get-Content "$exe.sha256" -Raw).Trim() -split '\s+')[0].ToLower()
    $got = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
    if ($want -ne $got) { Remove-Item $exe; throw "sha256 对不上（下载不完整，已删掉，请重跑）：要 $want，得 $got" }
    "sha256 对上了"

    Step "2. 静默安装（覆盖原来的版本；会弹一次管理员确认，点“是”）"
    $args_ = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$Work\install.log`"")
    if ($InstallDir) { $args_ += "/DIR=`"$InstallDir`"" }
    $p = Start-Process $exe -ArgumentList $args_ -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "安装程序退出码 $($p.ExitCode)，看 $Work\install.log" }
    "装好了"
}

if (-not $InstallDir) {
    # 安装位置从卸载登记里读（AppId {7E2A5B0C-…}）
    foreach ($k in "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7E2A5B0C-6C1F-4F2B-9C3E-5A1D2E8B9F10}_is1",
                   "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7E2A5B0C-6C1F-4F2B-9C3E-5A1D2E8B9F10}_is1") {
        $v = (Get-ItemProperty $k -ErrorAction SilentlyContinue).InstallLocation
        if ($v) { $InstallDir = $v.TrimEnd("\"); break }
    }
    if (-not $InstallDir) { $InstallDir = "$env:ProgramFiles\WenQuestCAD" }
}
"安装目录：$InstallDir"
$Env = "$InstallDir\env"
$Cmd = "$Env\Library\bin\FreeCADCmd.exe"
if (-not (Test-Path $Cmd)) { throw "找不到 $Cmd（装到别的目录了？用 -InstallDir 指定）" }

Step "3. 无界面打开"
$o = & $Cmd -c "import FreeCAD,Part;print('WQCAD-OK', FreeCAD.Version()[:3], Part.makeBox(1,2,3).Volume)" 2>&1 | Out-String
if ($o -notmatch "WQCAD-OK.*6\.0") { $bad += "无界面打开"; $o } else { ($o -split "`n" | Select-String "WQCAD-OK").Line }

Step "4. 取测试脚本（仓库 main）"
$names = "TestBSplineSurfaceGrid", "TestImportApp", "TestMeshBooleanNearCoincident", "TestMeshFixDegenerations",
    "TestMeshFlatteningDistortion", "TestPartBooleanFarFromOrigin", "TestPartErrorMessages", "TestPartFaceCurvatureSign",
    "TestPartMatrixTransform", "TestPartParameterAtDistance", "TestPartSewAndCheck", "TestPathAreaOffset",
    "TestReenSampleConsensus", "TestUndoMemSize", "book_regression_tests", "shape_immutability_tests"
foreach ($n in $names) { Invoke-WebRequest "$Raw/tests/$n.py" -OutFile "$Work\tests\$n.py" -UseBasicParsing -ErrorAction Stop }
foreach ($n in "run_book_tests.py", "run_ai_e2e.py", "run_mbd04_check.py") { Invoke-WebRequest "$Raw/$n" -OutFile "$Work\$n" -UseBasicParsing -ErrorAction Stop }
"取好了"

Step "5. 书里 16 组回归测试"
$runs = 0
foreach ($f in Get-ChildItem "$Work\tests" -Filter *.py) {
    $env:WQCAD_TEST_FILE = $f.FullName
    $env:WQCAD_OUT = "$Work\book-$($f.BaseName).json"
    Remove-Item $env:WQCAD_OUT -ErrorAction SilentlyContinue
    & $Cmd "$Work\run_book_tests.py" 2>&1 | Out-Null
    if (-not (Test-Path $env:WQCAD_OUT)) { $bad += "$($f.BaseName) 没有结果"; continue }
    $r = Get-Content $env:WQCAD_OUT -Raw -Encoding UTF8 | ConvertFrom-Json
    $runs += $r.run
    "  $($f.BaseName)：运行 $($r.run)，失败 $($r.failures)，出错 $($r.errors)"
    if (($r.failures + $r.errors) -gt 0) { $bad += "$($f.BaseName) 失败 $($r.failures)、出错 $($r.errors)" }
}
"  合计运行 $runs 个（应为 61）"
if ($runs -lt 61) { $bad += "书的测试只运行了 $runs 个" }

Step "6. AI 工作台端到端"
$env:WQCAD_AI_LIB = "$Env\Library\Mod\FreeCADAIParts\lib"
$env:WQCAD_OUT = "$Work\ai-e2e.json"
Remove-Item $env:WQCAD_OUT -ErrorAction SilentlyContinue
& $Cmd "$Work\run_ai_e2e.py" 2>&1 | Out-Null
$e = if (Test-Path $env:WQCAD_OUT) { Get-Content $env:WQCAD_OUT -Raw -Encoding UTF8 | ConvertFrom-Json } else { $null }
if ($e -and $e.ok) { "  ok（出报告、MuJoCo、装配体多体动力学）" } else { $bad += "AI 端到端"; "  没过，看 $Work\ai-e2e.json" }

if ([version]($Version -replace '-.*$', '') -ge [version]"0.4.0") {
    Step "7. 0.4 多体新功能（抽屉效应、丝杠自锁、齿轮传动误差、控制器延迟）"
    $env:WQCAD_OUT = "$Work\mbd04-check.json"
    Remove-Item $env:WQCAD_OUT -ErrorAction SilentlyContinue
    & $Cmd "$Work\run_mbd04_check.py" 2>&1 | Out-Null
    $m = if (Test-Path $env:WQCAD_OUT) { Get-Content $env:WQCAD_OUT -Raw -Encoding UTF8 | ConvertFrom-Json } else { $null }
    if (-not $m) { $bad += "0.4 核对没有结果" }
    else {
        foreach ($p in $m.checks.PSObject.Properties) {
            $c = $p.Value
            "  $($p.Name)：$(if ($c.ok) { '通过' } else { '没过' })  算得 $($c.value | ConvertTo-Json -Compress)  参考 $($c.ref | ConvertTo-Json -Compress)"
            if (-not $c.ok) { $bad += "0.4 $($p.Name)" }
        }
    }
}

Write-Host ""
if ($bad) { Write-Host ("没过：" + ($bad -join "；")) -ForegroundColor Red; Write-Host "细节在 $Work"; exit 1 }
Write-Host "全部通过（$Version）。界面上再打开问渠 CAD 看一眼：开始菜单或桌面“问渠 CAD”。" -ForegroundColor Green
