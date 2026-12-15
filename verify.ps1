#requires -Version 5.1
<#
只检查、不修改：python 依赖 / 插件目录 / 效果库 / PowerPoint / 配置 / healthcheck
用法：powershell -NoProfile -ExecutionPolicy Bypass -File verify.ps1
#>
param(
  [string]$Workspace = "$env:USERPROFILE\Documents\deepseek-harness\default-workspace",
  [string]$Library = "$env:USERPROFILE\DSH效果库\ppt-effects",
  [string]$Python = "python"
)

$ErrorActionPreference = "Continue"
$failed = 0
function Check($name, $ok, $detail = "") {
  if ($ok) { Write-Host "[PASS] $name $detail" -ForegroundColor Green }
  else { Write-Host "[FAIL] $name $detail" -ForegroundColor Red; $script:failed += 1 }
}

$libraryRoot = $Library
if (Test-Path (Join-Path $Library "ppt-effects\tools")) { $libraryRoot = Join-Path $Library "ppt-effects" }

Check "DSH 目录" (Test-Path "$env:USERPROFILE\.dsh") "$env:USERPROFILE\.dsh"
Check "ppt-master 技能" (Test-Path "$env:USERPROFILE\.dsh\skills\ppt-master\SKILL.md") "$env:USERPROFILE\.dsh\skills\ppt-master（缺它只能浏览，不能出稿）"
Check "插件目录" (Test-Path (Join-Path $Workspace "ppt-effects-workbench\client.js")) (Join-Path $Workspace "ppt-effects-workbench")
Check "效果库 tools" (Test-Path (Join-Path $libraryRoot "tools\refill_images.py")) $libraryRoot
Check "效果库 materials" (Test-Path (Join-Path $libraryRoot "effects\_materials")) (Join-Path $libraryRoot "effects\_materials")

$previewRoot = Join-Path $Workspace "free\previews\effects"
$previewCount = 0
if (Test-Path $previewRoot) {
  $previewCount = (Get-ChildItem $previewRoot -Recurse -Filter "p01.jpg" -ErrorAction SilentlyContinue | Measure-Object).Count
}
Check "动效预览资源" ($previewCount -gt 0) "$previewCount 个效果有 p01（没装 previews 包时点开大图会空白）"

$powerpnt = Get-ChildItem "C:\Program Files\Microsoft Office" -Recurse -Filter POWERPNT.EXE -ErrorAction SilentlyContinue | Select-Object -First 1
Check "PowerPoint" ($null -ne $powerpnt) $(if ($powerpnt) { $powerpnt.FullName } else { "未找到（WPS 不支持）" })

try {
  $mods = & $Python -c "import importlib.util as u;mods=['pptx','lxml','PIL','numpy','yaml','xlsxwriter','pathops','uharfbuzz','pymupdf'];print(','.join(m for m in mods if not u.find_spec(m)))"
  Check "Python 依赖" ([string]::IsNullOrWhiteSpace($mods)) $(if ($mods) { "缺: $mods" } else { "齐全" })
} catch { Check "Python 依赖" $false "Python 不可用: $Python" }

$configPath = Join-Path $env:USERPROFILE ".dsh\ppt-effects-workbench.json"
Check "工作台配置" (Test-Path $configPath) $configPath

$node = (Get-Command node -ErrorAction SilentlyContinue).Source
if (-not $node) {
  $candidate = Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
  if (Test-Path $candidate) { $node = $candidate }
}
$checker = Join-Path $Workspace "ppt-effects-workbench\tools\healthcheck.mjs"
if ($node -and (Test-Path $checker)) {
  & $node $checker --offline
  if ($LASTEXITCODE -ne 0) { Write-Host "[FAIL] healthcheck 有 FAIL" -ForegroundColor Red; $failed += 1 }
} else { Write-Host "[FAIL] 找不到 node 或 healthcheck.mjs" -ForegroundColor Red; $failed += 1 }

Write-Host ""
if ($failed -eq 0) { Write-Host "全部通过" -ForegroundColor Green; exit 0 }
Write-Host "有 $failed 项失败，请按上面 FAIL 修复" -ForegroundColor Red
exit 1
