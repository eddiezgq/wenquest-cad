# 导出动画用的 ffmpeg（freecad-ai-parts ADR-0175）：BtbN 的 LGPL 静态版，核对同一发布里的 checksums.sha256，
# 装进 AI 工作台的 lib\third_party\ffmpeg\bin（单独进程调用、不链接），附 LICENSE.txt 和 SOURCE.txt（确切文件名、SHA-256）。
#   powershell -ExecutionPolicy Bypass -File tools\get-ffmpeg.ps1 -Lib <...\Mod\FreeCADAIParts\lib> [-Work <临时目录>] [-Optional]
# -Optional：下载不了（国内网络、离线）时只警告、不报错——问渠照常用，导出动画只出 PNG 图片序列。已经装了就跳过。
param(
    [Parameter(Mandatory = $true)][string]$Lib,
    [string]$Work = $env:TEMP,
    [switch]$Optional
)
$ProgressPreference = "SilentlyContinue"
$Name = "ffmpeg-n8.1-latest-win64-lgpl-8.1.zip"
$Dest = Join-Path $Lib "third_party\ffmpeg\bin"
if (Test-Path (Join-Path $Dest "ffmpeg.exe")) { Write-Host "ffmpeg 已经在 $Dest"; exit 0 }
try {
    $headers = @{ "User-Agent" = "wenquest-cad" }
    if ($env:GITHUB_TOKEN) { $headers["Authorization"] = "Bearer $env:GITHUB_TOKEN" }
    $rel = Invoke-RestMethod -ErrorAction Stop -Headers $headers "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/tags/latest"
    $asset = $rel.assets | Where-Object { $_.name -eq $Name }
    $sums = $rel.assets | Where-Object { $_.name -eq "checksums.sha256" }
    if (-not $asset -or -not $sums) { throw "BtbN/FFmpeg-Builds 的 latest 发布里没有 $Name 或 checksums.sha256" }
    $zip = Join-Path $Work $Name
    Invoke-WebRequest -ErrorAction Stop -UseBasicParsing $asset.browser_download_url -OutFile $zip
    $text = [Text.Encoding]::UTF8.GetString((Invoke-WebRequest -ErrorAction Stop -UseBasicParsing $sums.browser_download_url).Content)
    $expected = (($text -split "`n" | Where-Object { $_ -match [regex]::Escape($Name) } | Select-Object -First 1) -split "\s+")[0]
    $actual = (Get-FileHash $zip -Algorithm SHA256).Hash
    if (-not $expected -or $actual -ne $expected.ToUpper()) { throw "SHA-256 不符：期望 $expected，实际 $actual" }
    $unpack = Join-Path $Work "wq-ffmpeg"
    if (Test-Path $unpack) { Remove-Item -Recurse -Force $unpack }
    Expand-Archive -ErrorAction Stop -Path $zip -DestinationPath $unpack
    $exe = Get-ChildItem $unpack -Recurse -Filter ffmpeg.exe | Select-Object -First 1
    $lic = Get-ChildItem $unpack -Recurse -Filter LICENSE.txt | Select-Object -First 1
    if (-not $exe) { throw "压缩包里没有 ffmpeg.exe" }
    New-Item -ItemType Directory -Force -Path $Dest -ErrorAction Stop | Out-Null
    Copy-Item -ErrorAction Stop $exe.FullName $Dest
    if ($lic) { Copy-Item -ErrorAction Stop $lic.FullName (Join-Path $Lib "third_party\ffmpeg\LICENSE.txt") }
    $info = "$Name`nSHA-256 $actual`n$($rel.name)`nsource: https://github.com/BtbN/FFmpeg-Builds (LGPL build of FFmpeg n8.1, https://ffmpeg.org)"
    [IO.File]::WriteAllText((Join-Path $Lib "third_party\ffmpeg\SOURCE.txt"), $info, (New-Object Text.UTF8Encoding $false))
    Remove-Item -Recurse -Force $unpack, $zip -ErrorAction SilentlyContinue
    Write-Host "ffmpeg 装好：$Dest（$actual，$($rel.name)）"
} catch {
    if ($Optional) { Write-Warning "ffmpeg 没装上：$($_.Exception.Message)。问渠照常用，导出动画只出 PNG 图片序列"; exit 0 }
    Write-Error "ffmpeg 没装上：$($_.Exception.Message)"
    exit 1
}
