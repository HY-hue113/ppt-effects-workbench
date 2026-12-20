import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { readEffectCatalog } from './effect-catalog.js'
import { compareVersions, updateLibraryFromSuite } from './library-update.js'
import { isEffectiveLibrary } from './library-overlay.js'
import { compareSourceSnapshot } from '../tools/source-snapshot-diff.mjs'

/**
 * 原效果库 → 基础库快照的显式同步。
 *
 * 只用现有基础库更新引擎写回：先把原库和预览包打成临时 suite，再交给
 * updateLibraryFromSuite 做版本/目录校验、备份、覆盖和回滚。
 * 不修改原库，不绕过预览校验，不删除用户效果。
 */
export class SourceSyncError extends Error {
  constructor(message) {
    super(message)
    this.name = 'SourceSyncError'
  }
}

const SOURCE_SKIP_DIRS = ['.git', '_backups', '__pycache__', 'node_modules', '.venv', 'venv']
const PREVIEW_ROOT = 'free/previews'

function sameOrInside(parent, child) {
  const relative = path.relative(parent, child)
  if (relative === '') return true
  if (path.isAbsolute(relative)) return false
  return relative.split(path.sep)[0] !== '..'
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

function timestamp() {
  return new Date().toISOString().replace(/[-:.TZ]/g, '')
}

function sha256File(file) {
  const hash = crypto.createHash('sha256')
  const handle = fs.openSync(file, 'r')
  const buffer = Buffer.alloc(1024 * 1024)
  try {
    let read = 0
    while ((read = fs.readSync(handle, buffer, 0, buffer.length, null)) > 0) {
      hash.update(buffer.subarray(0, read))
    }
  } finally {
    fs.closeSync(handle)
  }
  return hash.digest('hex')
}

function userPreviewDirs(userCatalog) {
  const dirs = new Set()
  if (!userCatalog) return dirs
  for (const effect of userCatalog.effects || []) {
    const values = [
      effect.effectDir,
      effect.shotDir,
      effect.skill && effect.skill.spec ? path.posix.dirname(String(effect.skill.spec).replace(/\\/g, '/')) : '',
    ]
    if (Array.isArray(effect.versions)) {
      for (const version of effect.versions) values.push(version && version.dir)
    }
    for (const value of values) {
      const normalized = String(value || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
      if (normalized) dirs.add(normalized)
    }
  }
  return dirs
}

function previewInUser(relative, protectedDirs) {
  for (const dir of protectedDirs) {
    if (relative === dir || relative.startsWith(dir + '/')) return true
  }
  return false
}

function countPreviewFiles(root, protectedDirs) {
  let count = 0
  const visit = (dir, prefix) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const relative = prefix ? prefix + '/' + entry.name : entry.name
      if (previewInUser(relative, protectedDirs)) continue
      const absolute = path.join(dir, entry.name)
      if (entry.isDirectory()) visit(absolute, relative)
      else if (entry.isFile()) count += 1
    }
  }
  visit(root, '')
  return count
}

function requireFrames(dir, frames, label) {
  for (let index = 1; index <= frames; index += 1) {
    const frame = path.join(dir, 'p' + String(index).padStart(2, '0') + '.jpg')
    if (!fs.existsSync(frame) || !fs.statSync(frame).isFile()) {
      throw new SourceSyncError('原库预览缺少 ' + label + ' 的 ' + path.basename(frame) + '：' + dir)
    }
  }
}

function validatePreviews(sourceCatalog, previewRootAbs) {
  let readyEffects = 0
  let versions = 0
  for (const effect of sourceCatalog.effects || []) {
    if (!effect || !effect.status || effect.status.workbench !== 'ready') continue
    const shotDir = String(effect.shotDir || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
    if (!shotDir) throw new SourceSyncError('原库 ready 效果缺少 shotDir：' + (effect.id || '?'))
    const dir = path.resolve(previewRootAbs, ...shotDir.split('/'))
    if (!sameOrInside(previewRootAbs, dir) || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
      throw new SourceSyncError('原库预览目录不存在：' + effect.id + ' → ' + shotDir)
    }
    requireFrames(dir, effect.frames, effect.id + ' ' + shotDir)
    readyEffects += 1
    if (Array.isArray(effect.versions)) {
      for (const version of effect.versions) {
        const versionDir = String(version && version.dir || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
        if (!versionDir) throw new SourceSyncError('原库版本缺少 dir：' + effect.id)
        const full = path.resolve(previewRootAbs, ...versionDir.split('/'))
        if (!sameOrInside(previewRootAbs, full) || !fs.existsSync(full) || !fs.statSync(full).isDirectory()) {
          throw new SourceSyncError('原库版本目录不存在：' + effect.id + ' → ' + versionDir)
        }
        requireFrames(full, version.frames, effect.id + ' ' + versionDir)
        versions += 1
      }
    }
  }
  return { readyEffects, versions }
}

async function catalogAt(root, required, label) {
  const result = await readEffectCatalog(root)
  if (!result.ok) {
    if (!required && result.code === 'missing') return null
    const detail = result.error || (result.errors || []).join('；')
    throw new SourceSyncError(label + '效果目录无效：' + detail)
  }
  return result.catalog
}

function validateRoots(options) {
  const sourceRoot = path.resolve(String(options.sourceRoot || ''))
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const workspaceRoot = path.resolve(String(options.workspaceRoot || ''))
  if (!options.sourceRoot || !options.baseRoot || !options.userRoot
    || !options.effectiveRoot || !options.workspaceRoot) {
    throw new SourceSyncError('同步需要 sourceRoot / baseRoot / userRoot / effectiveRoot / workspaceRoot')
  }
  for (const [label, root] of [['原效果库', sourceRoot], ['基础库', baseRoot], ['用户库', userRoot], ['工作区', workspaceRoot]]) {
    if (!fs.existsSync(root) || !fs.statSync(root).isDirectory()) {
      throw new SourceSyncError(label + '不存在或不是目录：' + root)
    }
  }
  if (path.resolve(sourceRoot) === path.resolve(baseRoot)) {
    throw new SourceSyncError('原效果库和基础库不能是同一个目录')
  }
  if (fs.existsSync(effectiveRoot) && !isEffectiveLibrary(effectiveRoot)) {
    throw new SourceSyncError('有效库路径已存在但不是叠加库（缺 effective-library.json）：' + effectiveRoot)
  }
  const layers = [baseRoot, userRoot, effectiveRoot]
  for (let left = 0; left < layers.length; left += 1) {
    for (let right = left + 1; right < layers.length; right += 1) {
      if (sameOrInside(layers[left], layers[right]) || sameOrInside(layers[right], layers[left])) {
        throw new SourceSyncError('基础库、用户库、有效库不能相同或互相包含')
      }
    }
    if (sameOrInside(layers[left], sourceRoot) || sameOrInside(sourceRoot, layers[left])) {
      throw new SourceSyncError('原效果库不能与基础库/用户库/有效库互相包含：' + sourceRoot)
    }
  }
  return { sourceRoot, baseRoot, userRoot, effectiveRoot, workspaceRoot }
}

export async function planSourceSync(options = {}) {
  const roots = validateRoots(options)
  const sourceCatalog = await catalogAt(roots.sourceRoot, true, '原库')
  const baseCatalog = await catalogAt(roots.baseRoot, true, '基础库')
  const userCatalog = await catalogAt(roots.userRoot, false, '用户库')
  const previewRoot = String(sourceCatalog.previewRoot || '').trim().replace(/\\/g, '/')
  if (previewRoot !== PREVIEW_ROOT) {
    throw new SourceSyncError('原库 previewRoot 必须为 ' + PREVIEW_ROOT + '，当前：' + (previewRoot || '（缺失）'))
  }
  if (String(sourceCatalog.previewRoot) !== String(baseCatalog.previewRoot)) {
    throw new SourceSyncError('原库和基础库 previewRoot 不一致，需要迁移：'
      + baseCatalog.previewRoot + ' → ' + sourceCatalog.previewRoot)
  }
  if (!fs.existsSync(path.join(roots.sourceRoot, 'SKILL.md'))
    || !fs.existsSync(path.join(roots.sourceRoot, 'index.md'))) {
    throw new SourceSyncError('原效果库缺少 SKILL.md 或 index.md')
  }
  const sourceVersion = String(sourceCatalog.library && sourceCatalog.library.version || '')
  const baseVersion = String(baseCatalog.library && baseCatalog.library.version || '')
  const versionCompare = compareVersions(sourceVersion, baseVersion)
  if (versionCompare !== null && versionCompare < 0 && options.force !== true) {
    throw new SourceSyncError('拒绝降级基础库：' + baseVersion + ' → ' + sourceVersion)
  }
  const previewRootAbs = path.resolve(roots.workspaceRoot, previewRoot)
  if (!sameOrInside(roots.workspaceRoot, previewRootAbs)
    || !fs.existsSync(previewRootAbs) || !fs.statSync(previewRootAbs).isDirectory()) {
    throw new SourceSyncError('工作区预览目录不存在：' + previewRootAbs)
  }
  const previewChecks = validatePreviews(sourceCatalog, previewRootAbs)
  const protectedDirs = userPreviewDirs(userCatalog)
  const previewFiles = countPreviewFiles(previewRootAbs, protectedDirs)
  const diff = compareSourceSnapshot({ sourceRoot: roots.sourceRoot, baseRoot: roots.baseRoot })
  const warnings = []
  if (versionCompare === 0) warnings.push('原库与基础库版本相同：' + baseVersion + '；仍会按当前文件内容同步')
  if (diff.identical) warnings.push('原库与基础库文件内容一致；将刷新预览包')
  warnings.push('会替换基础库快照并重建有效库；用户库和用户预览保持不动')
  return {
    sourceRoot: roots.sourceRoot,
    baseRoot: roots.baseRoot,
    userRoot: roots.userRoot,
    effectiveRoot: roots.effectiveRoot,
    workspaceRoot: roots.workspaceRoot,
    sourceVersion,
    sourceGitHead: String(sourceCatalog.library && sourceCatalog.library.gitHead || ''),
    baseVersion,
    catalogVersion: sourceCatalog.catalogVersion,
    previewRoot,
    previewFiles,
    readyEffects: previewChecks.readyEffects,
    versionedPreviews: previewChecks.versions,
    diff: {
      sourceFiles: diff.sourceFiles,
      baseFiles: diff.baseFiles,
      added: diff.added.length,
      removed: diff.removed.length,
      changed: diff.changed.length,
      identical: diff.identical,
      samples: {
        added: diff.added.slice(0, 12),
        removed: diff.removed.slice(0, 12),
        changed: diff.changed.slice(0, 12),
      },
    },
    warnings,
    canApply: true,
  }
}

function createZip(archive, cwd, target, excludes = []) {
  fs.mkdirSync(path.dirname(archive), { recursive: true })
  const args = [
    '-a',
    ...excludes.map((pattern) => '--exclude=' + pattern),
    '-cf', archive,
    '-C', cwd, target,
  ]
  const result = spawnSync('tar', args, {
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 16 * 1024 * 1024,
  })
  if (result.error) throw new SourceSyncError('创建同步套件失败：' + result.error.message)
  if (result.status !== 0) {
    throw new SourceSyncError('创建同步套件失败：' + String(result.stderr || result.stdout || '').trim())
  }
}

function stagePreviews(sourcePreviewRoot, stagingPreviewRoot, protectedDirs) {
  fs.mkdirSync(stagingPreviewRoot, { recursive: true })
  const filter = (source) => {
    const relative = path.relative(sourcePreviewRoot, source)
    if (!relative) return true
    const normalized = relative.split(path.sep).join('/')
    return !previewInUser(normalized, protectedDirs)
  }
  fs.cpSync(sourcePreviewRoot, stagingPreviewRoot, { recursive: true, filter })
}

export async function applySourceSync(options = {}) {
  const plan = await planSourceSync(options)
  const stamp = timestamp()
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-source-sync-'))
  try {
    const suiteDir = path.join(tempRoot, 'suite')
    const stagingRoot = path.join(tempRoot, 'preview-stage')
    fs.mkdirSync(suiteDir, { recursive: true })
    const top = path.basename(plan.sourceRoot)
    const excludes = []
    for (const name of SOURCE_SKIP_DIRS) {
      excludes.push(top + '/' + name)
      excludes.push('*/' + name)
    }
    const libraryZip = path.join(suiteDir, 'source-library-' + stamp + '.zip')
    createZip(libraryZip, path.dirname(plan.sourceRoot), top, excludes)
    const previewsSubdir = path.join(stagingRoot, 'free', 'previews')
    const userCatalog = await catalogAt(plan.userRoot, false, '用户库')
    stagePreviews(
      path.resolve(plan.workspaceRoot, plan.previewRoot),
      previewsSubdir,
      userPreviewDirs(userCatalog),
    )
    const previewsZip = path.join(suiteDir, 'source-previews-' + stamp + '.zip')
    createZip(previewsZip, stagingRoot, 'free')
    const suiteVersion = 'source-sync-' + stamp
    fs.writeFileSync(path.join(suiteDir, 'suite.json'), JSON.stringify({
      suiteVersion,
      platform: 'Windows 10/11 + DSH Desktop + Microsoft PowerPoint',
      components: [
        {
          kind: 'library',
          name: path.basename(libraryZip),
          version: plan.sourceVersion,
          sha256: sha256File(libraryZip),
        },
        {
          kind: 'previews',
          name: path.basename(previewsZip),
          version: plan.sourceVersion,
          sha256: sha256File(previewsZip),
        },
      ],
    }, null, 2) + '\n', 'utf8')
    const result = updateLibraryFromSuite({
      baseRoot: plan.baseRoot,
      userRoot: plan.userRoot,
      effectiveRoot: plan.effectiveRoot,
      workspaceRoot: plan.workspaceRoot,
      suitePath: suiteDir,
      apply: true,
      force: options.force === true,
    })
    return {
      ...result,
      sourceSync: true,
      sourceRoot: plan.sourceRoot,
      sourceVersion: plan.sourceVersion,
      sourceGitHead: plan.sourceGitHead,
      diff: plan.diff,
      previewValidated: {
        readyEffects: plan.readyEffects,
        versionedPreviews: plan.versionedPreviews,
        previewFiles: plan.previewFiles,
      },
      sourceWarnings: plan.warnings,
    }
  } finally {
    removeTree(tempRoot)
  }
}
