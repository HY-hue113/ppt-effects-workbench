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

可选 -UseLayers：基础库、用户库、有效库三层。此时 -BaseLibrary / -UserLibrary 为源，
-Library 为生成的有效库；未加时保持原来的单一效果库安装。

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

  [string]$BaseLibrary = "$env:USERPROFILE\DSH效果库\ppt-effects-base",

  [string]$UserLibrary = "$env:USERPROFILE\DSH效果库\ppt-effects-user",

  [string]$NodeExe = "",

  [switch]$UseLayers,

  [string]$Python = "python",

  [string]$Profile = "desktop",

  [switch]$SkipDeps,

  [switch]$SkipHealth

)



$ErrorActionPreference = "Stop"

function Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

function Ok($text) { Write-Host "OK  $text" -ForegroundColor Green }

function Warn($text) { Write-Host "WARN $text" -ForegroundColor Yellow }

function Test-PathWithin($child, $parent) {

  $c = [IO.Path]::GetFullPath([string]$child).TrimEnd('\')

  $p = [IO.Path]::GetFullPath([string]$parent).TrimEnd('\')

  if ($c -eq $p) { return $true }

  return $c.StartsWith($p + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)

}

function Resolve-Node {

  if ($NodeExe) {
    if (Test-Path -LiteralPath $NodeExe) { return $NodeExe }
    throw "Node 不存在：$NodeExe"
  }

  $cmd = Get-Command node -ErrorAction SilentlyContinue

  if ($cmd) { return $cmd.Source }

  $candidate = Join-Path $DshHome "dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"

  if (Test-Path -LiteralPath $candidate) { return $candidate }

  return ""

}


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

$baseConfigRoot = ""

$userConfigRoot = ""

if ($UseLayers) {

  $Library = [IO.Path]::GetFullPath($Library)

  $BaseLibrary = [IO.Path]::GetFullPath($BaseLibrary)

  $UserLibrary = [IO.Path]::GetFullPath($UserLibrary)

  foreach ($pair in @(@($Library, $BaseLibrary), @($Library, $UserLibrary), @($BaseLibrary, $UserLibrary))) {

    if ((Test-PathWithin $pair[0] $pair[1]) -or (Test-PathWithin $pair[1] $pair[0])) {

      throw "基础库、用户库、有效库不能相同或互相包含：$($pair[0]) / $($pair[1])"

    }

  }

  if (Test-Path -LiteralPath $BaseLibrary) {

    if (-not (Test-Path -LiteralPath $BaseLibrary -PathType Container)) { throw "基础库路径不是目录：$BaseLibrary" }

    $baseValid = (Test-Path (Join-Path $BaseLibrary "effect-catalog.json")) -and (Test-Path (Join-Path $BaseLibrary "SKILL.md")) -and (Test-Path (Join-Path $BaseLibrary "index.md"))

    if (-not $baseValid) {

      $baseItems = @(Get-ChildItem -LiteralPath $BaseLibrary -Force -ErrorAction SilentlyContinue)

      if ($baseItems.Count -gt 0) { throw "基础库目录存在但不是有效基础库（需要 effect-catalog.json、SKILL.md、index.md），拒绝覆盖：$BaseLibrary" }

    }

  }

  if (Test-Path -LiteralPath $UserLibrary -PathType Leaf) { throw "用户库路径是文件：$UserLibrary" }

  if (Test-Path -LiteralPath $Library) {

    if (-not (Test-Path -LiteralPath (Join-Path $Library "effective-library.json"))) {

      throw "有效库路径已存在但不是叠加库（缺 effective-library.json），拒绝覆盖：$Library。请换 -Library 路径或先手动迁移。"

    }

  }

  $nodeExe = Resolve-Node

  if (-not $nodeExe) { throw "叠加模式需要 node.exe；请加 -NodeExe 指定，或确认 Node 已安装。" }

  $baseConfigRoot = $BaseLibrary

  $userConfigRoot = $UserLibrary

}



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

if ($UseLayers) {

  $baseReady = (Test-Path (Join-Path $BaseLibrary "effect-catalog.json")) -and (Test-Path (Join-Path $BaseLibrary "SKILL.md")) -and (Test-Path (Join-Path $BaseLibrary "index.md"))

  if (-not $baseReady) {

    Step "解压基础库到只读快照"

    if (Test-Path -LiteralPath $BaseLibrary) { Remove-Item -LiteralPath $BaseLibrary -Force }

    $baseParent = Split-Path -Parent $BaseLibrary

    New-Item -ItemType Directory -Force -Path $baseParent | Out-Null

    $baseStage = Join-Path $baseParent ("ppt-effects-base-stage-" + [guid]::NewGuid().ToString("N"))

    try {

      New-Item -ItemType Directory -Force -Path $baseStage | Out-Null

      Expand-Archive -Path $LibraryZip -DestinationPath $baseStage -Force

      $extracted = Join-Path $baseStage "ppt-effects"

      if (-not (Test-Path (Join-Path $extracted "effect-catalog.json"))) {
        if (Test-Path (Join-Path $baseStage "effect-catalog.json")) { $extracted = $baseStage }
        else { throw "基础库包结构不对：找不到 effect-catalog.json" }
      }

      Move-Item -LiteralPath $extracted -Destination $BaseLibrary

    } finally {

      if (Test-Path -LiteralPath $baseStage) { Remove-Item -LiteralPath $baseStage -Recurse -Force -ErrorAction SilentlyContinue }

    }

  } else {

    Step "使用已有基础库"

    Warn "基础库已存在，本次不会用 LibraryZip 覆盖：$BaseLibrary"

  }

  if (-not (Test-Path (Join-Path $BaseLibrary "effect-catalog.json"))) { throw "基础库安装失败：$BaseLibrary" }

  Step "锁定基础库为只读"

  Get-ChildItem -LiteralPath $BaseLibrary -Recurse -File -Force | ForEach-Object { $_.IsReadOnly = $true }

  Ok "基础库: $BaseLibrary"

  Step "准备用户库"

  New-Item -ItemType Directory -Force -Path $UserLibrary | Out-Null

  $userCatalog = Join-Path $UserLibrary "effect-catalog.json"

  if (-not (Test-Path -LiteralPath $userCatalog)) {

    $catalogVersion = 1

    try {

      $baseCatalog = Get-Content -LiteralPath (Join-Path $BaseLibrary "effect-catalog.json") -Raw -Encoding UTF8 | ConvertFrom-Json

      if ($baseCatalog.catalogVersion) { $catalogVersion = $baseCatalog.catalogVersion }

    } catch { }

    $emptyUserCatalog = [ordered]@{

      catalogVersion = $catalogVersion

      generatedAt = (Get-Date).ToUniversalTime().ToString("o")

      effects = @()

    }

    [IO.File]::WriteAllText(

      $userCatalog,

      (($emptyUserCatalog | ConvertTo-Json -Depth 5) + "`n"),

      (New-Object System.Text.UTF8Encoding($false))

    )

  }

  Ok "用户库: $UserLibrary"

  Step "构建有效库（基础库 + 用户库）"

  $overlayScript = Join-Path $pluginTarget "lib\library-overlay.js"

  if (-not (Test-Path -LiteralPath $overlayScript)) { throw "插件缺少库叠加构建器：$overlayScript" }

  $buildArgs = @($overlayScript, "--base", $BaseLibrary, "--user", $UserLibrary, "--out", $Library)

  if (Test-Path (Join-Path $Library "effective-library.json")) { $buildArgs += "--replace" }

  & $nodeExe @buildArgs

  if ($LASTEXITCODE -ne 0) { throw "有效库构建失败，见上面输出。" }

  $libraryRoot = $Library

  Ok "有效库: $libraryRoot"

} else {

  Step "解压效果库（core）"

  New-Item -ItemType Directory -Force -Path $Library | Out-Null

  Expand-Archive -Path $LibraryZip -DestinationPath $Library -Force

  $libraryRoot = $Library

  if (Test-Path (Join-Path $Library "ppt-effects\tools")) { $libraryRoot = Join-Path $Library "ppt-effects" }

  Ok "效果库: $libraryRoot"

}



if (-not $SkipDeps) {

  Step "安装 Python 依赖"

  & $Python -m pip install --user --disable-pip-version-check python-pptx lxml pillow numpy pyyaml xlsxwriter skia-pathops uharfbuzz "pymupdf<2"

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

  baseLibraryRoot = $baseConfigRoot

  userLibraryRoot = $userConfigRoot

  pythonPath = (Get-Command $Python).Source

  skillDir = $skillDir

}

$configJson = $config | ConvertTo-Json
[IO.File]::WriteAllText(
  (Join-Path $configDir "ppt-effects-workbench.json"),
  $configJson + "`n",
  (New-Object System.Text.UTF8Encoding($false))
)

Ok "配置: $configDir\ppt-effects-workbench.json"



Step "运行健康检查"

if ($SkipHealth) {
  Warn "已跳过健康检查（-SkipHealth）"
} else {
  $node = Resolve-Node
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
