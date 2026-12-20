#requires -Version 5.1

<#

安装 ppt-effects 工作台



用法：

  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 `

    -PluginZip .\ppt-effects-workbench-0.1.0.zip `

    -LibraryZip .\ppt-effects-library-full-0.1.0.zip `

    -PreviewsZip .\ppt-effects-previews-0.1.0.zip `

    -SkillZip .\ppt-master-6.7.3.zip



参数都可省略，默认用当前目录下的 zip 和用户目录；已有 ppt-master 时默认沿用，
加 -UpdateSkill 才会用 SkillZip 替换（旧技能先备份）。

#>

param(

  [string]$PluginZip = "",

  [string]$LibraryZip = "",
  [string]$PreviewsZip = "",
  [string]$SkillZip = "",
  [switch]$SkipPreviews,
  [switch]$AllowMissingSkill,
  [switch]$UpdateSkill,
  [string]$DshHome = "$env:USERPROFILE\.dsh",

  [string]$Workspace = "$env:USERPROFILE\Documents\deepseek-harness\default-workspace",

  [string]$Library = "$env:USERPROFILE\DSH效果库\ppt-effects",

  [string]$Python = "python",

  [string]$Profile = "desktop",

  [switch]$SkipDeps,

  [switch]$SkipHealth

)



$ErrorActionPreference = "Stop"

function Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

function Ok($text) { Write-Host "OK  $text" -ForegroundColor Green }

function Warn($text) { Write-Host "WARN $text" -ForegroundColor Yellow }



if (-not $PluginZip) {

  $candidate = Get-ChildItem -Filter "ppt-effects-workbench-*.zip" | Sort-Object LastWriteTime -Descending | Select-Object -First 1

  if ($candidate) { $PluginZip = $candidate.FullName }

}

if (-not $LibraryZip) {

  # 优先完整库，其次 core；多个版本时取最新的，避免第一次匹配到旧版 zip
  $candidate = Get-ChildItem -Filter "ppt-effects-library-full-*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if (-not $candidate) { $candidate = Get-ChildItem -Filter "ppt-effects-library-*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1 }

  if ($candidate) { $LibraryZip = $candidate.FullName }

}

if (-not $PreviewsZip) {

  $candidate = Get-ChildItem -Filter "ppt-effects-previews-*.zip" | Sort-Object LastWriteTime -Descending | Select-Object -First 1

  if ($candidate) { $PreviewsZip = $candidate.FullName }

}

if (-not $SkillZip) {

  $candidate = Get-ChildItem -Filter "ppt-master-*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1

  if ($candidate) { $SkillZip = $candidate.FullName }

}

if (-not $PreviewsZip -and -not $SkipPreviews) {
  throw "找不到预览包 ppt-effects-previews-*.zip。没有它：效果卡能看，但点开大图 / 播放动效会空白。确实不装请加 -SkipPreviews。"
}

if (-not (Test-Path $PluginZip)) { throw "找不到插件包：$PluginZip" }

if (-not (Test-Path $LibraryZip)) { throw "找不到效果库包：$LibraryZip" }



Step "检查前置条件"

if (-not (Test-Path $DshHome)) { throw "没有找到 DSH（$DshHome），请先安装 DeepSeek Harness" }

$skillDir = Join-Path $DshHome "skills\ppt-master"
if (-not (Test-Path (Join-Path $skillDir "SKILL.md"))) {
  if (-not $SkillZip -and -not $AllowMissingSkill) { throw "没有找到 ppt-master 技能（$skillDir），也没有提供 ppt-master-*.zip。工作台 13 个 pm_* 工具与生成路线都依赖它；请提供 -SkillZip、先安装 ppt-master，或确认只做浏览后加 -AllowMissingSkill。" }
  if (-not $SkillZip -and $AllowMissingSkill) { Write-Host "[WARN] 未安装 ppt-master：只能浏览，不能出稿。" -ForegroundColor Yellow }
}
if ($SkillZip -and -not (Test-Path $SkillZip)) { throw "找不到 ppt-master 技能包：$SkillZip" }

$powerpnt = @("C:\Program Files\Microsoft Office", "C:\Program Files (x86)\Microsoft Office") | ForEach-Object { if (Test-Path $_) { Get-ChildItem $_ -Recurse -Filter POWERPNT.EXE -ErrorAction SilentlyContinue } } | Select-Object -First 1

if (-not $powerpnt) { Warn "没找到 POWERPNT.EXE：生成/渲染会失败，请装 Microsoft PowerPoint 桌面版（WPS 不行）" }

else { Ok "PowerPoint: $($powerpnt.FullName)" }

try { $pyVersion = & $Python -c "import sys;print(sys.version.split()[0])" } catch { throw "Python 不可用：$Python" }

Ok "Python $pyVersion"



Step "解压插件到工作区"

New-Item -ItemType Directory -Force -Path $Workspace | Out-Null

$pluginTarget = Join-Path $Workspace "ppt-effects-workbench"

if (Test-Path $pluginTarget) {

  $backup = $pluginTarget + ".bak-" + (Get-Date -Format "yyyyMMdd-HHmmss")

  Move-Item $pluginTarget $backup

  Warn "已有插件目录，旧版本备份到 $backup"

}

Expand-Archive -Path $PluginZip -DestinationPath $Workspace -Force

Ok "插件: $pluginTarget"


$hasSkill = Test-Path (Join-Path $skillDir "SKILL.md")
if (-not $hasSkill -or $UpdateSkill) {
  if ($SkillZip) {
    Step "安装 ppt-master 技能"
    if (Test-Path $skillDir) {
      $skillBackup = $skillDir + ".bak-" + (Get-Date -Format "yyyyMMdd-HHmmss")
      Move-Item $skillDir $skillBackup
      Warn "已有 ppt-master 技能，旧版本备份到 $skillBackup"
    }
    $skillsParent = Split-Path -Parent $skillDir
    New-Item -ItemType Directory -Force -Path $skillsParent | Out-Null
    Expand-Archive -Path $SkillZip -DestinationPath $skillsParent -Force
    if (-not (Test-Path (Join-Path $skillDir "SKILL.md"))) { throw "ppt-master 技能包结构不对：解压后找不到 $skillDir\SKILL.md" }
    Ok "ppt-master 技能: $skillDir"
  } elseif ($UpdateSkill) {
    throw "要更新 ppt-master 技能，需要提供 -SkillZip。"
  } elseif (-not $AllowMissingSkill) {
    throw "没有找到 ppt-master 技能，也没有提供 -SkillZip。"
  }
} else {
  Step "使用已有 ppt-master 技能"
  Ok "ppt-master 技能: $skillDir"
}



if ($PreviewsZip) {
  Step "解压预览资源（素材图 / 动效视频）"
  if (-not (Test-Path $PreviewsZip)) { throw "找不到预览包：$PreviewsZip" }
  Expand-Archive -Path $PreviewsZip -DestinationPath $Workspace -Force
  Ok "预览资源: $Workspace\free\previews"
}

Step "解压效果库（core）"

New-Item -ItemType Directory -Force -Path $Library | Out-Null

Expand-Archive -Path $LibraryZip -DestinationPath $Library -Force

$libraryRoot = $Library

if (Test-Path (Join-Path $Library "ppt-effects\tools")) { $libraryRoot = Join-Path $Library "ppt-effects" }

Ok "效果库: $libraryRoot"



if (-not $SkipDeps) {

  Step "安装 Python 依赖"

  & $Python -m pip install --user --disable-pip-version-check python-pptx lxml pillow numpy pyyaml xlsxwriter pathops uharfbuzz "pymupdf<2"

  if ($LASTEXITCODE -ne 0) { throw "pip 安装失败，见上面的输出" }

  Ok "Python 依赖已安装"

}



Step "写入工作台配置"

$configDir = $DshHome

New-Item -ItemType Directory -Force -Path $configDir | Out-Null

$config = [ordered]@{

  workspaceRoot = $Workspace

  desktopDir = (Join-Path ([Environment]::GetFolderPath("Desktop")) "Deepseek的ppt")

  libraryRoot = $libraryRoot

  pythonPath = (Get-Command $Python).Source

  skillDir = $skillDir

}

$config | ConvertTo-Json | Set-Content -Path (Join-Path $configDir "ppt-effects-workbench.json") -Encoding UTF8

Ok "配置: $configDir\ppt-effects-workbench.json"



Step "运行健康检查"

if ($SkipHealth) {
  Warn "已跳过健康检查（-SkipHealth）"
} else {
  $node = (Get-Command node -ErrorAction SilentlyContinue).Source
  if (-not $node) {
    $candidate = Join-Path $DshHome "dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
    if (Test-Path $candidate) { $node = $candidate }
  }
  $checker = Join-Path $pluginTarget "tools\healthcheck.mjs"
  if ($node -and (Test-Path $checker)) {
    & $node $checker --offline --preinstall
    if ($LASTEXITCODE -ne 0) { Warn "健康检查有 FAIL，请按输出逐项修复后再用" }
    else { Ok "健康检查通过（offline 警告可忽略）" }
  } else { Warn "找不到 node 或 healthcheck.mjs，跳过检查" }
}



Write-Host ""

Write-Host "下一步：在 DSH 插件管理里安装/启用这个 bundle（或按 README 手动链接），然后打开「PPT 工作台」。" -ForegroundColor Cyan

Write-Host "上面的自检如果提示 profile 未登记/未链接，是还没装进 DSH：装好后再跑 verify.ps1 复查即可。" -ForegroundColor Yellow

Write-Host "如果插件已在 DSH 里，重启 DSH 或刷新页面即可。" -ForegroundColor Cyan
