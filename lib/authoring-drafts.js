import fs from 'node:fs'
import path from 'node:path'
import { EFFECT_CATALOG_FILENAME } from './effect-catalog.js'
import { previewFrames } from './user-publish.js'

function normalizeKey(value) {
  const normalized = String(value || '').replace(/\\/g, '/').replace(/^\.\/+/, '').replace(/\/+$/, '')
  return process.platform === 'win32' ? normalized.toLowerCase() : normalized
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (_error) {
    return null
  }
}

function publishedMap(userRoot) {
  const map = new Map()
  if (!userRoot) return map
  const catalog = readJson(path.join(userRoot, EFFECT_CATALOG_FILENAME))
  if (!catalog || !Array.isArray(catalog.effects)) return map
  for (const effect of catalog.effects) {
    if (!effect || typeof effect !== 'object') continue
    if (typeof effect.sourceDraft !== 'string' || !effect.sourceDraft.trim()) continue
    const key = normalizeKey(effect.sourceDraft)
    if (!map.has(key)) map.set(key, effect.id)
  }
  return map
}

/**
 * 扫描工作区的作者草稿，供工作台审核。
 * 返回的 sourceDir 相对工作区；previewRels 相对 workspace/free（供 free-shot 使用）。
 */
export function listAuthoringDrafts(options = {}) {
  const workspaceRoot = path.resolve(String(options.workspaceRoot || ''))
  const userRoot = options.userRoot ? path.resolve(String(options.userRoot)) : ''
  if (!options.workspaceRoot || !fs.existsSync(workspaceRoot)) return []
  const root = path.join(workspaceRoot, 'free', 'authoring')
  if (!fs.existsSync(root) || !fs.statSync(root).isDirectory()) return []
  const freeRoot = path.join(workspaceRoot, 'free')
  const published = publishedMap(userRoot)
  const drafts = []

  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue
    const dir = path.join(root, entry.name)
    const specFile = path.join(dir, 'spec.json')
    const recipeFile = path.join(dir, 'recipe.md')
    const sourceDir = path.relative(workspaceRoot, dir).split(path.sep).join('/')
    const spec = fs.existsSync(specFile) ? readJson(specFile) : null
    const previewDir = path.join(dir, 'preview')
    let frames = []
    let previewError = ''
    if (!fs.existsSync(previewDir)) {
      previewError = '缺少 preview/pNN.jpg'
    } else {
      try {
        frames = previewFrames(previewDir)
      } catch (error) {
        previewError = error && error.message ? error.message : String(error)
      }
    }
    const specObject = spec && typeof spec === 'object' && !Array.isArray(spec) ? spec : null
    const versionCount = specObject && Array.isArray(specObject.versions) ? specObject.versions.length : 0
    const name = specObject && typeof specObject.name === 'string' ? specObject.name.trim() : ''
    const summary = specObject && typeof specObject.summary === 'string'
      ? specObject.summary.trim()
      : (specObject && typeof specObject.description === 'string' ? specObject.description.trim() : '')
    const group = specObject && typeof specObject.group === 'string' && specObject.group.trim()
      ? specObject.group.trim()
      : 'motion'
    const kind = specObject && typeof specObject.kind === 'string' && specObject.kind.trim()
      ? specObject.kind.trim()
      : 'page'
    const authoringSessionId = specObject && typeof specObject.authoringSessionId === 'string'
      ? specObject.authoringSessionId.trim()
      : ''
    const recipeOk = fs.existsSync(recipeFile) && fs.statSync(recipeFile).isFile()
    const specOk = Boolean(specObject)
    const statFile = fs.existsSync(specFile) ? specFile : dir
    let updatedAt = 0
    try { updatedAt = fs.statSync(statFile).mtimeMs } catch (_error) { /* ignore */ }
    drafts.push({
      folder: entry.name,
      sourceDir,
      name,
      displayName: name || entry.name,
      summary,
      group,
      kind,
      authoringSessionId,
      specOk,
      recipeOk,
      error: specObject ? '' : '缺少或无法解析 spec.json',
      previewCount: frames.length,
      versionCount,
      previewError,
      previewRels: frames.map((frame) => {
        const relative = path.relative(freeRoot, path.join(previewDir, frame.sourceName))
        return relative.split(path.sep).join('/')
      }),
      publishable: Boolean(specOk && recipeOk && frames.length > 0 && name && summary),
      publishedEffectId: published.get(normalizeKey(sourceDir)) || '',
      updatedAt,
    })
  }
  drafts.sort((left, right) => right.updatedAt - left.updatedAt)
  return drafts
}

/**
 * 删除作者草稿：不直接销毁，而是整目录移到 free/authoring/.trash/。
 * 只处理工作区草稿；已发布的用户效果不会被动到。
 */
export function trashAuthoringDraft(options = {}) {
  const workspaceRoot = path.resolve(String(options.workspaceRoot || ''))
  const sourceInput = String(options.sourceDir || '').trim()
  if (!options.workspaceRoot || !fs.existsSync(workspaceRoot)) {
    throw new Error('工作区不存在：' + (options.workspaceRoot || ''))
  }
  if (!sourceInput) throw new Error('缺少作者草稿目录')
  const authoringRoot = path.join(workspaceRoot, 'free', 'authoring')
  const source = path.isAbsolute(sourceInput)
    ? path.resolve(sourceInput)
    : path.resolve(workspaceRoot, sourceInput)
  if (normalizeKey(path.dirname(source)) !== normalizeKey(authoringRoot)) {
    throw new Error('只能删除 free/authoring 下的一级作者草稿目录：' + sourceInput)
  }
  const folder = path.basename(source)
  if (!folder || folder.startsWith('.')) throw new Error('不能删除隐藏目录或作者根目录：' + sourceInput)
  if (!fs.existsSync(source)) throw new Error('作者草稿目录不存在：' + sourceInput)
  const stat = fs.lstatSync(source)
  if (!stat.isDirectory() || stat.isSymbolicLink()) {
    throw new Error('只能删除普通作者草稿目录：' + sourceInput)
  }
  const trashRoot = path.join(authoringRoot, '.trash')
  fs.mkdirSync(trashRoot, { recursive: true })
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 17)
  let trashDir = path.join(trashRoot, stamp + '-' + folder)
  let suffix = 1
  while (fs.existsSync(trashDir)) {
    suffix += 1
    trashDir = path.join(trashRoot, stamp + '-' + folder + '-' + suffix)
  }
  fs.renameSync(source, trashDir)
  return {
    deleted: true,
    folder,
    sourceDir: path.relative(workspaceRoot, source).split(path.sep).join('/'),
    trashDir: path.relative(workspaceRoot, trashDir).split(path.sep).join('/'),
  }
}
