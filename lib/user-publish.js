import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { EFFECT_CATALOG_FILENAME, validateEffectCatalog } from './effect-catalog.js'
import { buildEffectiveLibrary, isEffectiveLibrary } from './library-overlay.js'

/**
 * 把工作区里准备好的效果模块发布到用户库。
 *
 * 只新增用户效果，不覆盖基础库或已有用户效果：
 * - 校验 spec.json / recipe.md 和用户目录；
 * - 生成稳定用户 ID（效果U-<8 hex>）；
 * - 把模块复制到 userRoot/effects/U-<hex>，在副本里回写 spec.id / slug / name；
 * - 更新 userRoot/effect-catalog.json；
 * - 重建有效库，失败则回滚用户目录和效果文件。
 * 预览帧与 workbench 就绪状态留给后续审核/预览流程。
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

export function publishUserEffect(options) {
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const sourceDir = path.resolve(String(options.sourceDir || ''))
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
  const identity = newEffectIdentity(baseRoot, userRoot, baseCatalog, userCatalog)
  const name = String(options.name || sourceSpec.name || '').trim()
  const summary = String(options.summary || sourceSpec.summary || sourceSpec.description || '').trim()
  const group = String(options.group || sourceSpec.group || 'motion').trim()
  const kind = String(options.kind || sourceSpec.kind || 'page').trim()
  if (!name) throw new UserEffectPublishError('发布需要效果名称（options.name 或 spec.name）')
  if (!summary) throw new UserEffectPublishError('发布需要效果说明（options.summary 或 spec.summary / spec.description）')
  if (!group || !kind) throw new UserEffectPublishError('发布需要 group / kind')

  const effect = {
    id: identity.id,
    name,
    group,
    kind,
    summary,
    status: { library: 'ready', skill: 'ready', workbench: 'pending' },
    skill: {
      spec: identity.effectDir + '/spec.json',
      recipe: identity.effectDir + '/recipe.md',
    },
    effectDir: identity.effectDir,
  }
  const baseEffects = baseCatalog.effects || []
  const userEffects = userCatalog ? (userCatalog.effects || []) : []
  if (baseEffects.some((item) => item.id === effect.id) || userEffects.some((item) => item.id === effect.id)) {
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
    }, null, 2) + '\n', 'utf8')
    fs.renameSync(stagedEffect, targetDir)
    moved = true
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
      userCatalog: catalogPath,
      backupCatalog: hadCatalog ? backupCatalog : null,
      effective,
    }
  } catch (error) {
    if (moved) removeTree(targetDir)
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
