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

默认会先检查 GitHub 最新正式 Release，若套件版本比当前安装器所在套件更新，
下载并校验后运行新版套件的 install.ps1。离线 / 受控安装加 -NoSelfUpdate。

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

  [switch]$SkipHealth,

  [switch]$NoSelfUpdate,

  [switch]$SelfUpdateOnly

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

function Read-JsonFile([string]$path) {
  $text = [IO.File]::ReadAllText($path, [Text.Encoding]::UTF8)
  if ($text.Length -gt 0 -and $text[0] -eq [char]0xFEFF) { $text = $text.Substring(1) }
  return $text | ConvertFrom-Json
}

function Get-CurrentSuiteVersion {
  $root = $PSScriptRoot
  $suiteFile = Join-Path $root "suite.json"
  if (Test-Path -LiteralPath $suiteFile) {
    try {
      $suite = Read-JsonFile $suiteFile
      if ($suite.suiteVersion) { return [string]$suite.suiteVersion }
    } catch {
      Warn "suite.json 无法读取（$suiteFile），改用 package.json 判断当前版本"
    }
  }
  $packageFile = Join-Path $root "package.json"
  if (Test-Path -LiteralPath $packageFile) {
    try {
      $package = Read-JsonFile $packageFile
      if ($package.version) { return [string]$package.version }
    } catch {
      Warn "package.json 无法读取（$packageFile），当前版本按 0.0.0 处理"
    }
  }
  return "0.0.0"
}

function ConvertTo-SemVer([string]$version) {
  $text = ([string]$version).Trim()
  if (-not $text) { return $null }
  $text = $text -replace '^[vV]', ''
  $match = [regex]::Match($text, '^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$')
  if (-not $match.Success) { return $null }
  $pre = ""
  if ($match.Groups[4].Success) { $pre = $match.Groups[4].Value }
  return @{
    Major = [int]$match.Groups[1].Value
    Minor = [int]$match.Groups[2].Value
    Patch = [int]$match.Groups[3].Value
    Pre = $pre
  }
}

function Compare-SemVer([string]$left, [string]$right) {
  $a = ConvertTo-SemVer $left
  $b = ConvertTo-SemVer $right
  if (-not $a -and -not $b) { return 0 }
  if (-not $a) { return -1 }
  if (-not $b) { return 1 }
  foreach ($part in @("Major", "Minor", "Patch")) {
    if ($a[$part] -lt $b[$part]) { return -1 }
    if ($a[$part] -gt $b[$part]) { return 1 }
  }
  if ($a.Pre -eq $b.Pre) { return 0 }
  if (-not $a.Pre) { return 1 }
  if (-not $b.Pre) { return -1 }
  $leftParts = $a.Pre.Split(".")
  $rightParts = $b.Pre.Split(".")
  $count = [Math]::Max($leftParts.Length, $rightParts.Length)
  for ($i = 0; $i -lt $count; $i++) {
    if ($i -ge $leftParts.Length) { return -1 }
    if ($i -ge $rightParts.Length) { return 1 }
    $x = $leftParts[$i]
    $y = $rightParts[$i]
    $xNumber = $x -match '^\d+$'
    $yNumber = $y -match '^\d+$'
    if ($xNumber -and $yNumber) {
      if ([long]$x -lt [long]$y) { return -1 }
      if ([long]$x -gt [long]$y) { return 1 }
    } elseif ($xNumber) {
      return -1
    } elseif ($yNumber) {
      return 1
    } else {
      $order = [string]::CompareOrdinal($x, $y)
      if ($order -lt 0) { return -1 }
      if ($order -gt 0) { return 1 }
    }
  }
  return 0
}

function Find-SuiteAsset($release) {
  $assets = @()
  if ($release -and $release.assets) { $assets = @($release.assets) }
  $candidates = @()
  foreach ($asset in $assets) {
    $name = [string]$asset.name
    $match = [regex]::Match($name, '^dsh-ppt-suite-(\d+\.\d+\.\d+)\.zip$', [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($match.Success) {
      $candidates += [pscustomobject]@{ Asset = $asset; Name = $name; Version = $match.Groups[1].Value }
    }
  }
  if ($candidates.Count -eq 0) { return $null }
  $tagVersion = ([string]$release.tag_name).Trim() -replace '^[vV]', ''
  foreach ($candidate in $candidates) {
    if ($candidate.Version -eq $tagVersion) { return $candidate }
  }
  $best = $candidates[0]
  foreach ($candidate in $candidates) {
    if ((Compare-SemVer $candidate.Version $best.Version) -gt 0) { $best = $candidate }
  }
  return $best
}

function Invoke-InstallerSelfUpdate($BoundParameters) {
  $repo = [string]$env:PPT_EFFECTS_UPDATE_REPO
  if (-not $repo) { $repo = "HY-hue113/ppt-effects-workbench" }
  $apiBase = [string]$env:PPT_EFFECTS_INSTALLER_API_BASE
  if (-not $apiBase) { $apiBase = "https://api.github.com" }
  $apiBase = $apiBase.Trim().TrimEnd("/")
  $currentVersion = Get-CurrentSuiteVersion
  $releaseUrl = "$apiBase/repos/$($repo.Trim())/releases/latest"
  Step "检查在线更新（当前套件 $currentVersion）"
  try {
    try {
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch { }
    $oldProgress = $ProgressPreference
    $ProgressPreference = "SilentlyContinue"
    try {
      $release = Invoke-RestMethod -Uri $releaseUrl -Headers @{ "User-Agent" = "ppt-effects-workbench-installer"; "Accept" = "application/vnd.github+json" } -TimeoutSec 20
    } finally {
      $ProgressPreference = $oldProgress
    }
  } catch {
    Warn "检查 GitHub 最新 Release 失败（$($_.Exception.Message)），继续使用本地安装包"
    return @{ Action = "continue" }
  }
  $suiteAsset = Find-SuiteAsset $release
  if (-not $suiteAsset) {
    Warn "最新 Release 没有 dsh-ppt-suite-<版本>.zip 资产，继续使用本地安装包"
    return @{ Action = "continue" }
  }
  if ((Compare-SemVer $suiteAsset.Version $currentVersion) -le 0) {
    Ok "当前套件已是最新（$currentVersion，最新 $($suiteAsset.Version)）"
    return @{ Action = "continue" }
  }
  Step "发现新版套件 $($suiteAsset.Version)，下载校验后运行新版安装器"
  $asset = $suiteAsset.Asset
  $downloadUrl = [string]$asset.browser_download_url
  if (-not $downloadUrl) { $downloadUrl = [string]$asset.url }
  if (-not $downloadUrl) { throw "套件资产缺少下载地址：$($suiteAsset.Name)" }
  $tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("ppt-effects-self-update-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force -Path $tempRoot | Out-Null
  try {
    $zipPath = Join-Path $tempRoot "suite.zip"
    $extractDir = Join-Path $tempRoot "suite"
    $oldProgress = $ProgressPreference
    $ProgressPreference = "SilentlyContinue"
    try {
      Invoke-WebRequest -Uri $downloadUrl -OutFile $zipPath -UseBasicParsing -Headers @{ "User-Agent" = "ppt-effects-workbench-installer"; "Accept" = "application/octet-stream" } -TimeoutSec 900
    } catch {
      throw "下载套件失败（$($_.Exception.Message)）：$($suiteAsset.Name)"
    } finally {
      $ProgressPreference = $oldProgress
    }
    $actualSize = (Get-Item -LiteralPath $zipPath).Length
    if ($asset.size -and $actualSize -ne [int64]$asset.size) {
      throw "套件下载大小不匹配（期望 $($asset.size)，实际 $actualSize）：$($suiteAsset.Name)"
    }
    $digest = [string]$asset.digest
    if ($digest) {
      if ($digest -notmatch '^sha256:([0-9a-fA-F]{64})$') { throw "套件资产摘要格式无法校验（不是 sha256）：$($suiteAsset.Name)" }
      $expected = $Matches[1].ToLowerInvariant()
      $actual = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
      if ($actual -ne $expected) { throw "套件 sha256 校验失败：$($suiteAsset.Name)" }
    } else {
      throw "Release 资产未提供 sha256 摘要，拒绝执行未校验的套件：$($suiteAsset.Name)"
    }
    Expand-Archive -LiteralPath $zipPath -DestinationPath $extractDir -Force
    $suiteJson = Get-ChildItem -LiteralPath $extractDir -Recurse -File -Filter "suite.json" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $suiteJson) {
      Warn "下载的套件里找不到 suite.json，继续使用本地安装包"
      return @{ Action = "continue" }
    }
    $suiteDir = Split-Path -Parent $suiteJson.FullName
    $childInstaller = Join-Path $suiteDir "install.ps1"
    if (-not (Test-Path -LiteralPath $childInstaller)) {
      Warn "下载的套件里找不到 install.ps1（$suiteDir），继续使用本地安装包"
      return @{ Action = "continue" }
    }
    $excluded = @("PluginZip", "LibraryZip", "PreviewsZip", "SkillZip", "NoSelfUpdate", "SelfUpdateOnly")
    $childArgs = @()
    foreach ($key in @($BoundParameters.Keys)) {
      if ($excluded -contains $key) { continue }
      $value = $BoundParameters[$key]
      if ($value -is [System.Management.Automation.SwitchParameter]) {
        if ($value.IsPresent) { $childArgs += "-$key" }
      } else {
        $childArgs += "-$key"
        $childArgs += [string]$value
      }
    }
    $childArgs += "-NoSelfUpdate"
    $hostExe = (Get-Process -Id $PID).Path
    if (-not $hostExe) { $hostExe = "powershell.exe" }
    Push-Location -LiteralPath $suiteDir
    try {
      & $hostExe -NoProfile -ExecutionPolicy Bypass -File $childInstaller @childArgs
      $childExit = $LASTEXITCODE
    } finally {
      Pop-Location
    }
    if ($null -eq $childExit) { $childExit = 0 }
    return @{ Action = "exit"; Code = [int]$childExit }
  } finally {
    if (Test-Path -LiteralPath $tempRoot) { Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue }
  }
}


if (-not $NoSelfUpdate) {
  $selfUpdate = Invoke-InstallerSelfUpdate $PSBoundParameters
  if ($selfUpdate.Action -eq "exit") { exit $selfUpdate.Code }
}
if ($SelfUpdateOnly) {
  if ($NoSelfUpdate) { Warn "已跳过在线更新（-NoSelfUpdate）" }
  exit 0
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
