import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { EFFECT_CATALOG_FILENAME, validateEffectCatalog } from './effect-catalog.js'
import { buildEffectiveLibrary, isEffectiveLibrary } from './library-overlay.js'

/**
 * 把工作区里准备好的效果模块发布到用户库。
 *
 * 管理用户效果，并可覆盖/隐藏基础效果；不修改基础库：
 * - 校验 spec.json / recipe.md 和用户目录；
 * - 生成稳定用户 ID（效果U-<8 hex>）；
 * - 把模块复制到 userRoot/effects/U-<hex>，在副本里回写 spec.id / slug / name；
 * - 更新 userRoot/effect-catalog.json；
 * - 重建有效库，失败则回滚用户目录和效果文件。
 * 带 baseEffectId 时写基础覆盖条目；baseDeletions 提供隐藏/恢复基础效果。
 */

export const USER_EFFECT_ID_PREFIX = '效果U-'

export class UserEffectPublishError extends Error {
  constructor(message) {
    super(message)
    this.name = 'UserEffectPublishError'
  }
}

function sameOrInside(parent, child) {
  const relative = path.relative(parent, child)
  if (relative === '') return true
  if (path.isAbsolute(relative)) return false
  return relative.split(path.sep)[0] !== '..'
}

function readJson(file, required) {
  if (!fs.existsSync(file)) {
    if (required) throw new UserEffectPublishError('找不到文件：' + file)
    return null
  }
  let value
  try {
    value = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (error) {
    throw new UserEffectPublishError('JSON 无效：' + file + '：' + (error && error.message ? error.message : String(error)))
  }
  return value
}

function readCatalog(root, required) {
  const file = path.join(root, EFFECT_CATALOG_FILENAME)
  const value = readJson(file, required)
  if (value === null) return null
  const validation = validateEffectCatalog(value)
  if (!validation.ok) {
    throw new UserEffectPublishError('效果目录校验失败（' + file + '）：' + validation.errors.join('；'))
  }
  return value
}

function removeTree(dir) {
  if (!fs.existsSync(dir)) return
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const absolute = path.join(dir, entry.name)
    if (entry.isDirectory()) removeTree(absolute)
    else {
      try { fs.chmodSync(absolute, 0o666) } catch (_error) { /* ignore */ }
    }
  }
  try { fs.rmSync(dir, { recursive: true, force: true }) } catch (_error) { /* ignore */ }
}

function replaceFile(temp, target) {
  try {
    fs.renameSync(temp, target)
    return
  } catch (error) {
    if (!['EEXIST', 'EPERM', 'EACCES'].includes(error && error.code)) throw error
  }
  fs.copyFileSync(temp, target)
  fs.unlinkSync(temp)
}

function timestamp() {
  return new Date().toISOString().replace(/[-:.TZ]/g, '')
}

function newEffectIdentity(baseRoot, userRoot, baseCatalog, userCatalog) {
  const taken = new Set()
  for (const effect of baseCatalog.effects) taken.add(effect.id)
  if (userCatalog) for (const effect of userCatalog.effects) taken.add(effect.id)
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const hex = crypto.randomBytes(4).toString('hex').toUpperCase()
    const id = USER_EFFECT_ID_PREFIX + hex
    const folderName = 'U-' + hex
    if (taken.has(id)) continue
    if (fs.existsSync(path.join(baseRoot, 'effects', folderName))) continue
    if (fs.existsSync(path.join(userRoot, 'effects', folderName))) continue
    return {
      id,
      folderName,
      effectDir: 'effects/' + folderName,
    }
  }
  throw new UserEffectPublishError('无法生成未占用的用户效果 ID（尝试 100 次）')
}

export function previewFrames(dir) {
  const frames = []
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isFile()) continue
    const match = entry.name.match(/^p(\d+)\.jpg$/i)
    if (!match) continue
    frames.push({
      number: Number(match[1]),
      sourceName: entry.name,
      targetName: 'p' + String(Number(match[1])).padStart(2, '0') + '.jpg',
    })
  }
  if (!frames.length) throw new UserEffectPublishError('预览目录没有 pNN.jpg 帧：' + dir)
  frames.sort((a, b) => a.number - b.number)
  for (let index = 0; index < frames.length; index += 1) {
    if (frames[index].number !== index + 1) {
      throw new UserEffectPublishError('预览帧必须从 p01.jpg 开始连续编号：' + dir)
    }
  }
  return frames
}

function pathKey(value) {
  const resolved = path.resolve(String(value || ''))
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved
}

/**
 * 多版本作者格式：spec.json 的 versions[0] 必须指向主预览（preview）；
 * 其余版本放在作者目录内的相对路径里。发布时统一整理为
 * effectDir/versions/v2、v3...，不依赖版本标签做目录名。
 */
function versionPlansFor(sourceDir, sourceSpec, mainPreviewInput, mainFrames) {
  if (!sourceSpec || !Object.prototype.hasOwnProperty.call(sourceSpec, 'versions')) return null
  const raw = sourceSpec.versions
  if (!Array.isArray(raw)) throw new UserEffectPublishError('spec.versions 必须是数组')
  if (raw.length < 2) throw new UserEffectPublishError('spec.versions 至少需要两个版本（主预览 + 至少一个额外版本）')
  if (!mainPreviewInput || !mainFrames) {
    throw new UserEffectPublishError('多版本需要主预览 preview/pNN.jpg')
  }
  const labels = new Set()
  const dirs = new Set()
  const plans = raw.map((entry, index) => {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
      throw new UserEffectPublishError('spec.versions[' + index + '] 必须是对象')
    }
    const label = String(entry.label || '').trim()
    if (!label) throw new UserEffectPublishError('spec.versions[' + index + '].label 不能为空')
    if (labels.has(label)) throw new UserEffectPublishError('版本标签重复：' + label)
    labels.add(label)
    const rawDir = String(entry.previewDir || '').trim()
    if (!rawDir) throw new UserEffectPublishError('spec.versions[' + index + '].previewDir 不能为空')
    if (path.isAbsolute(rawDir)) {
      throw new UserEffectPublishError('spec.versions[' + index + '].previewDir 必须是作者目录内的相对路径：' + rawDir)
    }
    const previewDir = path.resolve(sourceDir, rawDir)
    if (!sameOrInside(sourceDir, previewDir)) {
      throw new UserEffectPublishError('spec.versions[' + index + '].previewDir 越出作者目录：' + rawDir)
    }
    if (!fs.existsSync(previewDir) || !fs.statSync(previewDir).isDirectory()) {
      throw new UserEffectPublishError('版本预览目录不存在或不是目录：' + previewDir)
    }
    const key = pathKey(previewDir)
    if (dirs.has(key)) throw new UserEffectPublishError('版本预览目录重复：' + rawDir)
    dirs.add(key)
    return {
      label,
      previewDir,
      frames: previewFrames(previewDir),
      folder: index === 0 ? 'preview' : 'versions/v' + (index + 1),
    }
  })
  if (pathKey(plans[0].previewDir) !== pathKey(mainPreviewInput)) {
    throw new UserEffectPublishError('spec.versions[0].previewDir 必须指向主预览 preview')
  }
  return plans
}

function normalizedVersionSpecs(plans) {
  if (!plans) return null
  return plans.map((plan) => ({ label: plan.label, previewDir: plan.folder }))
}

function catalogVersionsFor(plans, effectDir, mainFrames) {
  if (!plans) return null
  return plans.map((plan, index) => ({
    label: plan.label,
    dir: index === 0 ? effectDir : effectDir + '/' + plan.folder,
    frames: index === 0 ? mainFrames.length : plan.frames.length,
  }))
}

function copyVersionFrames(plans, effectRoot, previewRoot) {
  if (!plans) return
  for (let index = 1; index < plans.length; index += 1) {
    const plan = plans[index]
    const effectTarget = path.join(effectRoot, ...plan.folder.split('/'))
    const previewTarget = path.join(previewRoot, ...plan.folder.split('/'))
    fs.mkdirSync(effectTarget, { recursive: true })
    fs.mkdirSync(previewTarget, { recursive: true })
    for (const frame of plan.frames) {
      fs.copyFileSync(
        path.join(plan.previewDir, frame.sourceName),
        path.join(effectTarget, frame.targetName),
      )
      fs.copyFileSync(
        path.join(plan.previewDir, frame.sourceName),
        path.join(previewTarget, frame.targetName),
      )
    }
  }
}

function sourceDraftField(sourceDir, workspaceRoot) {
  if (!workspaceRoot) return ''
  const relative = path.relative(workspaceRoot, sourceDir)
  if (!relative || relative.startsWith('..') || path.isAbsolute(relative)) return ''
  return relative.split(path.sep).join('/')
}

export function publishUserEffect(options) {
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const sourceDir = path.resolve(String(options.sourceDir || ''))
  const workspaceRoot = options.workspaceRoot ? path.resolve(String(options.workspaceRoot)) : ''
  if (!options.baseRoot || !options.userRoot || !options.effectiveRoot) {
    throw new UserEffectPublishError('未配置基础库 / 用户库 / 有效库，无法发布用户效果')
  }
  for (const [label, root] of [['基础库', baseRoot], ['用户库', userRoot], ['有效库', effectiveRoot]]) {
    if (!fs.existsSync(root) && label === '基础库') {
      throw new UserEffectPublishError('基础库不存在：' + root)
    }
    if (fs.existsSync(root) && !fs.statSync(root).isDirectory()) {
      throw new UserEffectPublishError(label + '不是目录：' + root)
    }
  }
  const roots = [baseRoot, userRoot, effectiveRoot]
  for (let i = 0; i < roots.length; i += 1) {
    for (let j = i + 1; j < roots.length; j += 1) {
      if (sameOrInside(roots[i], roots[j]) || sameOrInside(roots[j], roots[i])) {
        throw new UserEffectPublishError('基础库、用户库、有效库不能相同或互相包含')
      }
    }
  }
  if (!fs.existsSync(sourceDir) || !fs.statSync(sourceDir).isDirectory()) {
    throw new UserEffectPublishError('源效果目录不存在或不是目录：' + sourceDir)
  }
  if (workspaceRoot) {
    if (!fs.existsSync(workspaceRoot) || !fs.statSync(workspaceRoot).isDirectory()) {
      throw new UserEffectPublishError('工作区不存在或不是目录：' + workspaceRoot)
    }
    if (!sameOrInside(workspaceRoot, sourceDir)) {
      throw new UserEffectPublishError('源效果目录必须在工作区内：' + sourceDir)
    }
  }
  for (const [label, root] of [['基础库', baseRoot], ['用户库', userRoot], ['有效库', effectiveRoot]]) {
    if (sameOrInside(root, sourceDir)) {
      throw new UserEffectPublishError('源效果目录不能放在' + label + '里面：' + sourceDir)
    }
  }
  const specFile = path.join(sourceDir, 'spec.json')
  const recipeFile = path.join(sourceDir, 'recipe.md')
  if (!fs.existsSync(specFile) || !fs.statSync(specFile).isFile()) {
    throw new UserEffectPublishError('源效果目录缺少 spec.json：' + specFile)
  }
  if (!fs.existsSync(recipeFile) || !fs.statSync(recipeFile).isFile()) {
    throw new UserEffectPublishError('源效果目录缺少 recipe.md：' + recipeFile)
  }
  const sourceSpec = readJson(specFile, true)
  if (!sourceSpec || typeof sourceSpec !== 'object' || Array.isArray(sourceSpec)) {
    throw new UserEffectPublishError('spec.json 必须是对象：' + specFile)
  }

  if (fs.existsSync(effectiveRoot) && !isEffectiveLibrary(effectiveRoot)) {
    throw new UserEffectPublishError('有效库路径已存在但不是叠加库（缺 effective-library.json），拒绝发布：' + effectiveRoot)
  }
  const baseCatalog = readCatalog(baseRoot, true)
  const userCatalog = readCatalog(userRoot, false)
  const baseEffectId = String(options.baseEffectId || '').trim()
  const baseEffect = baseEffectId
    ? (baseCatalog.effects || []).find((item) => item.id === baseEffectId)
    : null
  if (baseEffectId && !baseEffect) {
    throw new UserEffectPublishError('要覆盖的基础效果不存在：' + baseEffectId)
  }
  if (baseEffectId) {
    const existing = userCatalog && Array.isArray(userCatalog.effects) ? userCatalog.effects : []
    if (existing.some((item) => item.id === baseEffectId)) {
      throw new UserEffectPublishError('基础效果已有用户覆盖，请用 effectId 更新或先删除覆盖：' + baseEffectId)
    }
    if (Array.isArray(userCatalog && userCatalog.baseDeletions)
      && userCatalog.baseDeletions.includes(baseEffectId)) {
      throw new UserEffectPublishError('该基础效果已被隐藏，请先恢复再覆盖：' + baseEffectId)
    }
  }
  const identity = newEffectIdentity(baseRoot, userRoot, baseCatalog, userCatalog)
  if (baseEffectId) identity.id = baseEffectId
  let previewInput = ''
  if (options.previewDir) {
    const rawPreview = path.isAbsolute(String(options.previewDir))
      ? path.resolve(String(options.previewDir))
      : path.resolve(sourceDir, String(options.previewDir))
    if (!fs.existsSync(rawPreview) || !fs.statSync(rawPreview).isDirectory()) {
      throw new UserEffectPublishError('预览目录不存在或不是目录：' + rawPreview)
    }
    previewInput = rawPreview
  } else {
    const autoPreview = path.join(sourceDir, 'preview')
    if (fs.existsSync(autoPreview)) {
      if (!fs.statSync(autoPreview).isDirectory()) throw new UserEffectPublishError('预览路径不是目录：' + autoPreview)
      previewInput = autoPreview
    }
  }
  let frames = null
  let previewTargetDir = ''
  if (previewInput) {
    if (!workspaceRoot) throw new UserEffectPublishError('发布预览帧需要 workspaceRoot')
    if (!sameOrInside(workspaceRoot, previewInput)) {
      throw new UserEffectPublishError('预览目录必须在工作区内：' + previewInput)
    }
    frames = previewFrames(previewInput)
    const previewRoot = String(baseCatalog.previewRoot || '').trim().replace(/\\/g, '/')
    const normalizedPreviewRoot = previewRoot ? path.posix.normalize(previewRoot) : ''
    if (!previewRoot || path.isAbsolute(previewRoot)
      || !(normalizedPreviewRoot === 'free' || normalizedPreviewRoot.startsWith('free/'))) {
      throw new UserEffectPublishError('基础库 previewRoot 必须是 free/...，当前：' + (previewRoot || '（缺失）'))
    }
    const previewPackRoot = path.resolve(workspaceRoot, normalizedPreviewRoot)
    if (!sameOrInside(workspaceRoot, previewPackRoot)) {
      throw new UserEffectPublishError('预览包路径越出工作区：' + previewPackRoot)
    }
    previewTargetDir = path.resolve(previewPackRoot, identity.effectDir)
    if (!sameOrInside(workspaceRoot, previewTargetDir)) {
      throw new UserEffectPublishError('用户预览目录越出工作区：' + previewTargetDir)
    }
    if (fs.existsSync(previewTargetDir)) {
      throw new UserEffectPublishError('用户预览目录已存在：' + previewTargetDir)
    }
  }
  const name = String(options.name || sourceSpec.name || (baseEffect && baseEffect.name) || '').trim()
  const summary = String(options.summary || sourceSpec.summary || sourceSpec.description
    || (baseEffect && baseEffect.summary) || '').trim()
  const group = String(options.group || sourceSpec.group || (baseEffect && baseEffect.group) || 'motion').trim()
  const kind = String(options.kind || sourceSpec.kind || (baseEffect && baseEffect.kind) || 'page').trim()
  if (!name) throw new UserEffectPublishError('发布需要效果名称（options.name 或 spec.name）')
  if (!summary) throw new UserEffectPublishError('发布需要效果说明（options.summary 或 spec.summary / spec.description）')
  if (!group || !kind) throw new UserEffectPublishError('发布需要 group / kind')
  const sourceDraft = sourceDraftField(sourceDir, workspaceRoot)
  const versionPlans = versionPlansFor(sourceDir, sourceSpec, previewInput, frames)

  const effect = {
    id: identity.id,
    name,
    group,
    kind,
    summary,
    status: { library: 'ready', skill: 'ready', workbench: frames ? 'ready' : 'pending' },
    skill: {
      spec: identity.effectDir + '/spec.json',
      recipe: identity.effectDir + '/recipe.md',
    },
    effectDir: identity.effectDir,
    ...(baseEffectId ? { baseOverride: true } : {}),
    ...(baseEffect && baseEffect.libraryId ? { libraryId: baseEffect.libraryId } : {}),
    ...(sourceSpec.layout || (baseEffect && baseEffect.layout)
      ? { layout: sourceSpec.layout || baseEffect.layout } : {}),
    ...(sourceSpec.palette || (baseEffect && baseEffect.palette)
      ? { palette: sourceSpec.palette || baseEffect.palette } : {}),
    ...(sourceDraft ? { sourceDraft } : {}),
    ...(frames ? { frames: frames.length, shotDir: identity.effectDir } : {}),
    ...(versionPlans ? {
      versions: catalogVersionsFor(versionPlans, identity.effectDir, frames),
    } : {}),
  }
  const baseEffects = baseCatalog.effects || []
  const userEffects = userCatalog ? (userCatalog.effects || []) : []
  if (baseEffectId) {
    if (userEffects.some((item) => item.id === effect.id)) {
      throw new UserEffectPublishError('基础效果已有用户覆盖：' + effect.id)
    }
  } else if (baseEffects.some((item) => item.id === effect.id) || userEffects.some((item) => item.id === effect.id)) {
    throw new UserEffectPublishError('用户效果 ID 冲突：' + effect.id)
  }
  const catalog = {
    ...(userCatalog || {}),
    catalogVersion: 1,
    generatedAt: new Date().toISOString(),
    effects: [...userEffects, effect],
  }
  const validation = validateEffectCatalog(catalog)
  if (!validation.ok) {
    throw new UserEffectPublishError('用户效果目录校验失败：' + validation.errors.join('；'))
  }

  const userEffectRoot = path.join(userRoot, 'effects')
  const targetDir = path.join(userEffectRoot, identity.folderName)
  if (fs.existsSync(targetDir)) throw new UserEffectPublishError('用户效果目录已存在：' + targetDir)
  const catalogPath = path.join(userRoot, EFFECT_CATALOG_FILENAME)
  const hadCatalog = fs.existsSync(catalogPath)
  const oldCatalog = hadCatalog ? fs.readFileSync(catalogPath, 'utf8') : null
  const backupsRoot = path.join(userRoot, '_backups')
  const backupName = 'user-catalog-' + timestamp() + '-' + identity.id + '.json'
  const backupCatalog = path.join(backupsRoot, backupName)
  const stagingRoot = path.join(backupsRoot, '.publish-' + crypto.randomUUID())
  const tempCatalog = path.join(backupsRoot, '.catalog-' + crypto.randomUUID() + '.json')
  let moved = false
  let previewCreated = false
  let catalogTouched = false
  try {
    fs.mkdirSync(userEffectRoot, { recursive: true })
    fs.mkdirSync(backupsRoot, { recursive: true })
    if (hadCatalog) fs.copyFileSync(catalogPath, backupCatalog)
    const stagedEffect = path.join(stagingRoot, identity.folderName)
    fs.mkdirSync(stagingRoot, { recursive: true })
    fs.cpSync(sourceDir, stagedEffect, { recursive: true })
    const stagedSpec = path.join(stagedEffect, 'spec.json')
    try { fs.chmodSync(stagedSpec, 0o666) } catch (_error) { /* ignore */ }
    fs.writeFileSync(stagedSpec, JSON.stringify({
      ...sourceSpec,
      id: identity.id,
      slug: identity.folderName,
      name,
      ...(baseEffectId ? { baseOverrideOf: baseEffectId } : {}),
      ...(versionPlans ? { versions: normalizedVersionSpecs(versionPlans) } : {}),
    }, null, 2) + '\n', 'utf8')
    if (frames) {
      const stagedPreview = path.join(stagedEffect, 'preview')
      if (fs.existsSync(stagedPreview)) removeTree(stagedPreview)
      const stagedVersions = path.join(stagedEffect, 'versions')
      if (fs.existsSync(stagedVersions)) removeTree(stagedVersions)
      fs.mkdirSync(stagedPreview, { recursive: true })
      for (const frame of frames) {
        fs.copyFileSync(path.join(previewInput, frame.sourceName), path.join(stagedPreview, frame.targetName))
      }
    }
    fs.renameSync(stagedEffect, targetDir)
    moved = true
    if (frames) {
      fs.mkdirSync(previewTargetDir, { recursive: true })
      previewCreated = true
      for (const frame of frames) {
        fs.copyFileSync(path.join(targetDir, 'preview', frame.targetName), path.join(previewTargetDir, frame.targetName))
      }
      copyVersionFrames(versionPlans, targetDir, previewTargetDir)
    }
    fs.writeFileSync(tempCatalog, JSON.stringify(catalog, null, 2) + '\n', 'utf8')
    catalogTouched = true
    replaceFile(tempCatalog, catalogPath)
    const effective = buildEffectiveLibrary({
      baseRoot,
      userRoot,
      effectiveRoot,
      replace: isEffectiveLibrary(effectiveRoot),
    })
    removeTree(stagingRoot)
    return {
      effectId: identity.id,
      folderName: identity.folderName,
      effectDir: identity.effectDir,
      effect,
      preview: frames ? {
        frames: frames.length,
        shotDir: identity.effectDir,
        previewRoot: baseCatalog.previewRoot,
        previewTarget: previewTargetDir,
        versions: versionPlans ? versionPlans.length : 0,
      } : null,
      userCatalog: catalogPath,
      backupCatalog: hadCatalog ? backupCatalog : null,
      effective,
    }
  } catch (error) {
    if (moved) removeTree(targetDir)
    if (previewCreated) removeTree(previewTargetDir)
    if (catalogTouched) {
      if (hadCatalog) {
        try { fs.writeFileSync(catalogPath, oldCatalog, 'utf8') } catch (_error) { /* ignore */ }
      } else {
        try { fs.rmSync(catalogPath, { force: true }) } catch (_error) { /* ignore */ }
      }
    }
    try { fs.rmSync(tempCatalog, { force: true }) } catch (_error) { /* ignore */ }
    removeTree(stagingRoot)
    if (error instanceof UserEffectPublishError) throw error
    throw new UserEffectPublishError('发布失败：' + (error && error.message ? error.message : String(error)))
  }
}

function layerRootsFor(options) {
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const workspaceRoot = options.workspaceRoot ? path.resolve(String(options.workspaceRoot)) : ''
  if (!options.baseRoot || !options.userRoot || !options.effectiveRoot) {
    throw new UserEffectPublishError('未配置基础库 / 用户库 / 有效库')
  }
  if (!fs.existsSync(baseRoot) || !fs.statSync(baseRoot).isDirectory()) {
    throw new UserEffectPublishError('基础库不存在或不是目录：' + baseRoot)
  }
  if (fs.existsSync(userRoot) && !fs.statSync(userRoot).isDirectory()) {
    throw new UserEffectPublishError('用户库不是目录：' + userRoot)
  }
  if (fs.existsSync(effectiveRoot) && !fs.statSync(effectiveRoot).isDirectory()) {
    throw new UserEffectPublishError('有效库不是目录：' + effectiveRoot)
  }
  if (workspaceRoot && (!fs.existsSync(workspaceRoot) || !fs.statSync(workspaceRoot).isDirectory())) {
    throw new UserEffectPublishError('工作区不存在或不是目录：' + workspaceRoot)
  }
  const roots = [baseRoot, userRoot, effectiveRoot]
  for (let i = 0; i < roots.length; i += 1) {
    for (let j = i + 1; j < roots.length; j += 1) {
      if (sameOrInside(roots[i], roots[j]) || sameOrInside(roots[j], roots[i])) {
        throw new UserEffectPublishError('基础库、用户库、有效库不能相同或互相包含')
      }
    }
  }
  if (fs.existsSync(effectiveRoot) && !isEffectiveLibrary(effectiveRoot)) {
    throw new UserEffectPublishError('有效库路径已存在但不是叠加库（缺 effective-library.json）：' + effectiveRoot)
  }
  return { baseRoot, userRoot, effectiveRoot, workspaceRoot }
}

function readSourceSpec(sourceDir) {
  if (!fs.existsSync(sourceDir) || !fs.statSync(sourceDir).isDirectory()) {
    throw new UserEffectPublishError('源效果目录不存在或不是目录：' + sourceDir)
  }
  const specFile = path.join(sourceDir, 'spec.json')
  const recipeFile = path.join(sourceDir, 'recipe.md')
  if (!fs.existsSync(specFile) || !fs.statSync(specFile).isFile()) {
    throw new UserEffectPublishError('源效果目录缺少 spec.json：' + specFile)
  }
  if (!fs.existsSync(recipeFile) || !fs.statSync(recipeFile).isFile()) {
    throw new UserEffectPublishError('源效果目录缺少 recipe.md：' + recipeFile)
  }
  const spec = readJson(specFile, true)
  if (!spec || typeof spec !== 'object' || Array.isArray(spec)) {
    throw new UserEffectPublishError('spec.json 必须是对象：' + specFile)
  }
  return spec
}

function userEffectDirOf(entry) {
  const specDir = entry && entry.skill && entry.skill.spec
    ? path.posix.dirname(String(entry.skill.spec).replace(/\\/g, '/'))
    : ''
  const raw = String((entry && entry.effectDir) || specDir || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
  const normalized = raw ? path.posix.normalize(raw) : ''
  if (!normalized || normalized === 'effects' || !normalized.startsWith('effects/')
    || normalized.split('/').includes('..')) {
    throw new UserEffectPublishError('用户效果目录无效：' + (entry && entry.id ? entry.id : '（未知 ID）'))
  }
  return normalized
}

function previewPackTarget(baseCatalog, effectDir, workspaceRoot) {
  if (!workspaceRoot) throw new UserEffectPublishError('管理用户预览包需要 workspaceRoot')
  const previewRoot = String(baseCatalog.previewRoot || '').trim().replace(/\\/g, '/')
  const normalizedPreviewRoot = previewRoot ? path.posix.normalize(previewRoot) : ''
  if (!previewRoot || path.isAbsolute(previewRoot)
    || !(normalizedPreviewRoot === 'free' || normalizedPreviewRoot.startsWith('free/'))) {
    throw new UserEffectPublishError('基础库 previewRoot 必须是 free/...，当前：' + (previewRoot || '（缺失）'))
  }
  const packRoot = path.resolve(workspaceRoot, normalizedPreviewRoot)
  if (!sameOrInside(workspaceRoot, packRoot)) throw new UserEffectPublishError('预览包路径越出工作区：' + packRoot)
  const target = path.resolve(packRoot, ...effectDir.split('/'))
  if (!sameOrInside(workspaceRoot, target)) throw new UserEffectPublishError('用户预览目录越出工作区：' + target)
  return target
}

function previewFramesFor(sourceDir, options, workspaceRoot) {
  let previewInput = ''
  if (options.previewDir) {
    const rawPreview = path.isAbsolute(String(options.previewDir))
      ? path.resolve(String(options.previewDir))
      : path.resolve(sourceDir, String(options.previewDir))
    if (!fs.existsSync(rawPreview) || !fs.statSync(rawPreview).isDirectory()) {
      throw new UserEffectPublishError('预览目录不存在或不是目录：' + rawPreview)
    }
    previewInput = rawPreview
  } else {
    const autoPreview = path.join(sourceDir, 'preview')
    if (fs.existsSync(autoPreview)) {
      if (!fs.statSync(autoPreview).isDirectory()) throw new UserEffectPublishError('预览路径不是目录：' + autoPreview)
      previewInput = autoPreview
    }
  }
  if (!previewInput) return null
  if (!workspaceRoot) throw new UserEffectPublishError('发布预览帧需要 workspaceRoot')
  if (!sameOrInside(workspaceRoot, previewInput)) {
    throw new UserEffectPublishError('预览目录必须在工作区内：' + previewInput)
  }
  return { input: previewInput, frames: previewFrames(previewInput) }
}

export function updateUserEffect(options) {
  const effectId = String(options.effectId || '').trim()
  if (!effectId) throw new UserEffectPublishError('更新用户效果需要 effectId')
  if (!options.workspaceRoot) throw new UserEffectPublishError('更新用户效果需要 workspaceRoot')
  const { baseRoot, userRoot, effectiveRoot, workspaceRoot } = layerRootsFor(options)
  const sourceDir = path.resolve(String(options.sourceDir || ''))
  if (!fs.existsSync(sourceDir) || !fs.statSync(sourceDir).isDirectory()) {
    throw new UserEffectPublishError('源效果目录不存在或不是目录：' + sourceDir)
  }
  if (!sameOrInside(workspaceRoot, sourceDir)) {
    throw new UserEffectPublishError('源效果目录必须在工作区内：' + sourceDir)
  }
  for (const [label, root] of [['基础库', baseRoot], ['用户库', userRoot], ['有效库', effectiveRoot]]) {
    if (sameOrInside(root, sourceDir)) throw new UserEffectPublishError('源效果目录不能放在' + label + '里面：' + sourceDir)
  }
  const sourceSpec = readSourceSpec(sourceDir)
  const baseCatalog = readCatalog(baseRoot, true)
  const userCatalog = readCatalog(userRoot, true)
  if (!userCatalog) throw new UserEffectPublishError('找不到用户效果目录')
  const effectIndex = userCatalog.effects.findIndex((effect) => effect.id === effectId)
  const baseExists = baseCatalog.effects.some((effect) => effect.id === effectId)
  if (effectIndex < 0) {
    if (baseExists) {
      throw new UserEffectPublishError('基础效果尚未被用户覆盖，请先用 baseEffectId 发布覆盖：' + effectId)
    }
    throw new UserEffectPublishError('用户效果不存在：' + effectId)
  }
  const previous = userCatalog.effects[effectIndex]
  if (baseExists && previous.baseOverride !== true) {
    throw new UserEffectPublishError('用户目录中的基础 ID 条目不是覆盖条目：' + effectId)
  }
  const effectDir = userEffectDirOf(previous)
  const folderName = path.posix.basename(effectDir)
  const targetDir = path.resolve(userRoot, ...effectDir.split('/'))
  if (!fs.existsSync(targetDir) || !fs.statSync(targetDir).isDirectory()) {
    throw new UserEffectPublishError('用户效果目录不存在：' + targetDir)
  }
  for (const other of userCatalog.effects) {
    if (other.id === effectId) continue
    let otherDir = ''
    try { otherDir = userEffectDirOf(other) } catch (_error) { /* ignore malformed other entry for duplicate check */ }
    if (otherDir && otherDir === effectDir) throw new UserEffectPublishError('多个用户效果引用同一目录：' + effectDir)
  }
  const previewPlan = previewFramesFor(sourceDir, options, workspaceRoot)
  const frames = previewPlan ? previewPlan.frames : null
  const versionPlans = versionPlansFor(sourceDir, sourceSpec, previewPlan && previewPlan.input, frames)
  const previewTargetDir = previewPackTarget(baseCatalog, effectDir, workspaceRoot)
  const oldPreviewExists = fs.existsSync(previewTargetDir)
  if (oldPreviewExists && !fs.statSync(previewTargetDir).isDirectory()) {
    throw new UserEffectPublishError('用户预览路径不是目录：' + previewTargetDir)
  }
  const name = String(options.name || sourceSpec.name || previous.name || '').trim()
  const summary = String(options.summary || sourceSpec.summary || sourceSpec.description || previous.summary || '').trim()
  const group = String(options.group || sourceSpec.group || previous.group || 'motion').trim()
  const kind = String(options.kind || sourceSpec.kind || previous.kind || 'page').trim()
  if (!name) throw new UserEffectPublishError('更新需要效果名称')
  if (!summary) throw new UserEffectPublishError('更新需要效果说明')
  if (!group || !kind) throw new UserEffectPublishError('更新需要 group / kind')
  const sourceDraft = sourceDraftField(sourceDir, workspaceRoot)
  const nextEntry = {
    ...previous,
    id: effectId,
    name,
    group,
    kind,
    summary,
    status: { library: 'ready', skill: 'ready', workbench: frames ? 'ready' : 'pending' },
    skill: { spec: effectDir + '/spec.json', recipe: effectDir + '/recipe.md' },
    effectDir,
    ...(sourceDraft ? { sourceDraft } : {}),
  }
  if (frames) {
    nextEntry.frames = frames.length
    nextEntry.shotDir = effectDir
  } else {
    delete nextEntry.frames
    delete nextEntry.shotDir
  }
  if (versionPlans) {
    nextEntry.versions = catalogVersionsFor(versionPlans, effectDir, frames)
  } else {
    delete nextEntry.versions
  }
  const nextCatalog = {
    ...userCatalog,
    generatedAt: new Date().toISOString(),
    effects: userCatalog.effects.slice(),
  }
  nextCatalog.effects[effectIndex] = nextEntry
  const validation = validateEffectCatalog(nextCatalog)
  if (!validation.ok) throw new UserEffectPublishError('更新后的用户目录校验失败：' + validation.errors.join('；'))

  const catalogPath = path.join(userRoot, EFFECT_CATALOG_FILENAME)
  const oldCatalog = fs.readFileSync(catalogPath, 'utf8')
  const backupsRoot = path.join(userRoot, '_backups')
  const stamp = timestamp() + '-' + crypto.randomBytes(3).toString('hex')
  const backupCatalog = path.join(backupsRoot, 'user-catalog-' + stamp + '.json')
  const backupEffectDir = path.join(backupsRoot, 'effect-' + effectId + '-' + stamp)
  const backupPreviewDir = oldPreviewExists ? path.join(backupsRoot, 'preview-' + effectId + '-' + stamp) : ''
  const stagingRoot = path.join(backupsRoot, '.update-' + crypto.randomUUID())
  const tempCatalog = path.join(backupsRoot, '.catalog-' + crypto.randomUUID() + '.json')
  let oldEffectMoved = false
  let newEffectPlaced = false
  let catalogTouched = false
  let previewBackedUp = false
  let previewChanged = false
  try {
    fs.mkdirSync(backupsRoot, { recursive: true })
    const stagedEffect = path.join(stagingRoot, folderName)
    fs.mkdirSync(stagingRoot, { recursive: true })
    fs.cpSync(sourceDir, stagedEffect, { recursive: true })
    const stagedSpec = path.join(stagedEffect, 'spec.json')
    try { fs.chmodSync(stagedSpec, 0o666) } catch (_error) { /* ignore */ }
    fs.writeFileSync(stagedSpec, JSON.stringify({
      ...sourceSpec,
      id: effectId,
      slug: folderName,
      name,
      ...(previous.baseOverride === true ? { baseOverrideOf: effectId } : {}),
      ...(versionPlans ? { versions: normalizedVersionSpecs(versionPlans) } : {}),
    }, null, 2) + '\n', 'utf8')
    if (frames) {
      const stagedPreview = path.join(stagedEffect, 'preview')
      if (fs.existsSync(stagedPreview)) removeTree(stagedPreview)
      const stagedVersions = path.join(stagedEffect, 'versions')
      if (fs.existsSync(stagedVersions)) removeTree(stagedVersions)
      fs.mkdirSync(stagedPreview, { recursive: true })
      for (const frame of frames) {
        fs.copyFileSync(path.join(previewPlan.input, frame.sourceName), path.join(stagedPreview, frame.targetName))
      }
    }
    fs.copyFileSync(catalogPath, backupCatalog)
    if (oldPreviewExists) {
      fs.cpSync(previewTargetDir, backupPreviewDir, { recursive: true })
      previewBackedUp = true
    }
    fs.renameSync(targetDir, backupEffectDir)
    oldEffectMoved = true
    fs.renameSync(stagedEffect, targetDir)
    newEffectPlaced = true
    if (oldPreviewExists) {
      removeTree(previewTargetDir)
      previewChanged = true
    }
    if (frames) {
      fs.mkdirSync(previewTargetDir, { recursive: true })
      previewChanged = true
      for (const frame of frames) {
        fs.copyFileSync(path.join(targetDir, 'preview', frame.targetName), path.join(previewTargetDir, frame.targetName))
      }
      copyVersionFrames(versionPlans, targetDir, previewTargetDir)
    }
    fs.writeFileSync(tempCatalog, JSON.stringify(nextCatalog, null, 2) + '\n', 'utf8')
    catalogTouched = true
    replaceFile(tempCatalog, catalogPath)
    const effective = buildEffectiveLibrary({
      baseRoot,
      userRoot,
      effectiveRoot,
      replace: isEffectiveLibrary(effectiveRoot),
    })
    removeTree(stagingRoot)
    return {
      updated: true,
      effectId,
      effectDir,
      effect: nextEntry,
      preview: frames ? {
        frames: frames.length,
        shotDir: effectDir,
        previewRoot: baseCatalog.previewRoot,
        previewTarget: previewTargetDir,
        versions: versionPlans ? versionPlans.length : 0,
      } : null,
      userCatalog: catalogPath,
      backupCatalog,
      backupEffectDir,
      backupPreviewDir: oldPreviewExists ? backupPreviewDir : null,
      effective,
    }
  } catch (error) {
    if (newEffectPlaced) removeTree(targetDir)
    if (oldEffectMoved) {
      if (fs.existsSync(targetDir)) removeTree(targetDir)
      try { fs.renameSync(backupEffectDir, targetDir) } catch (_error) { /* ignore */ }
    }
    if (catalogTouched) {
      try { fs.writeFileSync(catalogPath, oldCatalog, 'utf8') } catch (_error) { /* ignore */ }
    }
    if (oldPreviewExists && previewBackedUp) {
      removeTree(previewTargetDir)
      try { fs.cpSync(backupPreviewDir, previewTargetDir, { recursive: true }) } catch (_error) { /* ignore */ }
    } else if (!oldPreviewExists && previewChanged) {
      removeTree(previewTargetDir)
    }
    try { fs.rmSync(tempCatalog, { force: true }) } catch (_error) { /* ignore */ }
    removeTree(stagingRoot)
    if (error instanceof UserEffectPublishError) throw error
    throw new UserEffectPublishError('更新失败：' + (error && error.message ? error.message : String(error)))
  }
}

export function deleteUserEffect(options) {
  const effectId = String(options.effectId || '').trim()
  if (!effectId) throw new UserEffectPublishError('删除用户效果需要 effectId')
  if (!options.workspaceRoot) throw new UserEffectPublishError('删除用户效果需要 workspaceRoot')
  const { baseRoot, userRoot, effectiveRoot, workspaceRoot } = layerRootsFor(options)
  const baseCatalog = readCatalog(baseRoot, true)
  const userCatalog = readCatalog(userRoot, true)
  if (!userCatalog) throw new UserEffectPublishError('找不到用户效果目录')
  const effectIndex = userCatalog.effects.findIndex((effect) => effect.id === effectId)
  if (effectIndex < 0) {
    if (baseCatalog.effects.some((effect) => effect.id === effectId)) {
      throw new UserEffectPublishError('不能删除基础效果文件；请用 hide_base_effect 隐藏：' + effectId)
    }
    throw new UserEffectPublishError('用户效果不存在：' + effectId)
  }
  const previous = userCatalog.effects[effectIndex]
  const effectDir = userEffectDirOf(previous)
  const targetDir = path.resolve(userRoot, ...effectDir.split('/'))
  if (!fs.existsSync(targetDir) || !fs.statSync(targetDir).isDirectory()) {
    throw new UserEffectPublishError('用户效果目录不存在：' + targetDir)
  }
  for (const other of userCatalog.effects) {
    if (other.id === effectId) continue
    let otherDir = ''
    try { otherDir = userEffectDirOf(other) } catch (_error) { /* ignore */ }
    if (otherDir && otherDir === effectDir) throw new UserEffectPublishError('多个用户效果引用同一目录：' + effectDir)
  }
  const previewTargetDir = previewPackTarget(baseCatalog, effectDir, workspaceRoot)
  const oldPreviewExists = fs.existsSync(previewTargetDir)
  if (oldPreviewExists && !fs.statSync(previewTargetDir).isDirectory()) {
    throw new UserEffectPublishError('用户预览路径不是目录：' + previewTargetDir)
  }
  const nextCatalog = {
    ...userCatalog,
    generatedAt: new Date().toISOString(),
    effects: userCatalog.effects.filter((effect) => effect.id !== effectId),
  }
  const validation = validateEffectCatalog(nextCatalog)
  if (!validation.ok) throw new UserEffectPublishError('删除后的用户目录校验失败：' + validation.errors.join('；'))
  const catalogPath = path.join(userRoot, EFFECT_CATALOG_FILENAME)
  const oldCatalog = fs.readFileSync(catalogPath, 'utf8')
  const backupsRoot = path.join(userRoot, '_backups')
  const stamp = timestamp() + '-' + crypto.randomBytes(3).toString('hex')
  const backupCatalog = path.join(backupsRoot, 'user-catalog-' + stamp + '.json')
  const backupEffectDir = path.join(backupsRoot, 'effect-' + effectId + '-' + stamp)
  const backupPreviewDir = oldPreviewExists ? path.join(backupsRoot, 'preview-' + effectId + '-' + stamp) : ''
  const tempCatalog = path.join(backupsRoot, '.catalog-' + crypto.randomUUID() + '.json')
  let effectMoved = false
  let catalogTouched = false
  let previewBackedUp = false
  let previewChanged = false
  try {
    fs.mkdirSync(backupsRoot, { recursive: true })
    fs.copyFileSync(catalogPath, backupCatalog)
    if (oldPreviewExists) {
      fs.cpSync(previewTargetDir, backupPreviewDir, { recursive: true })
      previewBackedUp = true
    }
    fs.renameSync(targetDir, backupEffectDir)
    effectMoved = true
    if (oldPreviewExists) {
      removeTree(previewTargetDir)
      previewChanged = true
    }
    fs.writeFileSync(tempCatalog, JSON.stringify(nextCatalog, null, 2) + '\n', 'utf8')
    catalogTouched = true
    replaceFile(tempCatalog, catalogPath)
    const effective = buildEffectiveLibrary({
      baseRoot,
      userRoot,
      effectiveRoot,
      replace: isEffectiveLibrary(effectiveRoot),
    })
    return {
      deleted: true,
      effectId,
      effectDir,
      effect: previous,
      userCatalog: catalogPath,
      backupCatalog,
      backupEffectDir,
      backupPreviewDir: oldPreviewExists ? backupPreviewDir : null,
      effective,
    }
  } catch (error) {
    if (effectMoved) {
      if (fs.existsSync(targetDir)) removeTree(targetDir)
      try { fs.renameSync(backupEffectDir, targetDir) } catch (_error) { /* ignore */ }
    }
    if (catalogTouched) {
      try { fs.writeFileSync(catalogPath, oldCatalog, 'utf8') } catch (_error) { /* ignore */ }
    }
    if (oldPreviewExists && previewBackedUp) {
      removeTree(previewTargetDir)
      try { fs.cpSync(backupPreviewDir, previewTargetDir, { recursive: true }) } catch (_error) { /* ignore */ }
    } else if (!oldPreviewExists && previewChanged) {
      removeTree(previewTargetDir)
    }
    try { fs.rmSync(tempCatalog, { force: true }) } catch (_error) { /* ignore */ }
    if (error instanceof UserEffectPublishError) throw error
    throw new UserEffectPublishError('删除失败：' + (error && error.message ? error.message : String(error)))
  }
}

function setBaseEffectHidden(options, hidden) {
  const effectId = String(options.effectId || '').trim()
  if (!effectId) throw new UserEffectPublishError((hidden ? '隐藏' : '恢复') + '基础效果需要 effectId')
  const { baseRoot, userRoot, effectiveRoot, workspaceRoot } = layerRootsFor(options)
  const baseCatalog = readCatalog(baseRoot, true)
  const userCatalog = readCatalog(userRoot, true)
  if (!userCatalog) throw new UserEffectPublishError('找不到用户效果目录')
  const baseEffect = baseCatalog.effects.find((effect) => effect.id === effectId)
  if (!baseEffect) throw new UserEffectPublishError('基础效果不存在：' + effectId)
  if (userCatalog.effects.some((effect) => effect.id === effectId)) {
    throw new UserEffectPublishError('该基础效果已有用户覆盖，请先删除覆盖再' + (hidden ? '隐藏' : '恢复') + '：' + effectId)
  }
  const deletions = Array.isArray(userCatalog.baseDeletions)
    ? userCatalog.baseDeletions.slice()
    : []
  const index = deletions.indexOf(effectId)
  if (hidden) {
    if (index >= 0) throw new UserEffectPublishError('基础效果已经隐藏：' + effectId)
    deletions.push(effectId)
  } else {
    if (index < 0) throw new UserEffectPublishError('基础效果没有被隐藏：' + effectId)
    deletions.splice(index, 1)
  }
  const nextCatalog = {
    ...userCatalog,
    generatedAt: new Date().toISOString(),
    effects: userCatalog.effects.slice(),
  }
  if (deletions.length) nextCatalog.baseDeletions = deletions
  else delete nextCatalog.baseDeletions
  const validation = validateEffectCatalog(nextCatalog)
  if (!validation.ok) {
    throw new UserEffectPublishError('修改基础效果可见性后的用户目录校验失败：' + validation.errors.join('；'))
  }
  const catalogPath = path.join(userRoot, EFFECT_CATALOG_FILENAME)
  const oldCatalog = fs.readFileSync(catalogPath, 'utf8')
  const backupsRoot = path.join(userRoot, '_backups')
  const stamp = timestamp() + '-' + crypto.randomBytes(3).toString('hex')
  const backupCatalog = path.join(backupsRoot, 'user-catalog-' + stamp + '.json')
  const tempCatalog = path.join(backupsRoot, '.catalog-' + crypto.randomUUID() + '.json')
  let catalogTouched = false
  try {
    fs.mkdirSync(backupsRoot, { recursive: true })
    fs.copyFileSync(catalogPath, backupCatalog)
    fs.writeFileSync(tempCatalog, JSON.stringify(nextCatalog, null, 2) + '\n', 'utf8')
    catalogTouched = true
    replaceFile(tempCatalog, catalogPath)
    const effective = buildEffectiveLibrary({
      baseRoot,
      userRoot,
      effectiveRoot,
      replace: isEffectiveLibrary(effectiveRoot),
    })
    return {
      hidden,
      effectId,
      effect: baseEffect,
      baseDeletions: deletions,
      userCatalog: catalogPath,
      backupCatalog,
      effective,
      workspaceRoot,
    }
  } catch (error) {
    if (catalogTouched) {
      try { fs.writeFileSync(catalogPath, oldCatalog, 'utf8') } catch (_error) { /* ignore */ }
    }
    try { fs.rmSync(tempCatalog, { force: true }) } catch (_error) { /* ignore */ }
    if (error instanceof UserEffectPublishError) throw error
    throw new UserEffectPublishError((hidden ? '隐藏' : '恢复') + '基础效果失败：' + (error && error.message ? error.message : String(error)))
  }
}

export function hideBaseEffect(options = {}) {
  return setBaseEffectHidden(options, true)
}

export function restoreBaseEffect(options = {}) {
  return setBaseEffectHidden(options, false)
}
