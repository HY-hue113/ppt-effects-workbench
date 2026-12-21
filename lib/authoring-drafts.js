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
