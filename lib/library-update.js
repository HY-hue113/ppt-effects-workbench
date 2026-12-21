import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import {
  EFFECT_CATALOG_FILENAME,
  EFFECT_CATALOG_VERSION,
  validateEffectCatalog,
} from './effect-catalog.js'
import { buildEffectiveLibrary, isEffectiveLibrary } from './library-overlay.js'

/**
 * 基础库内容更新：从本地套件包更新基础库快照与工作台预览包。
 *
 * 只更新基础内容和预览；用户库不变，有效库用新基础库 + 用户库重建。
 * 插件本体由单独的在线更新/安装器更新；本引擎只更新基础库和预览，ppt-master 技能也不在这里更新。
 * 结构不兼容（catalogVersion / previewRoot 改变）时拒绝并提示迁移。
 */

export class LibraryUpdateError extends Error {
  constructor(message) {
    super(message)
    this.name = 'LibraryUpdateError'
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
    if (required) throw new LibraryUpdateError('找不到文件：' + file)
    return null
  }
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (error) {
    throw new LibraryUpdateError('JSON 无效：' + file + '：' + (error && error.message ? error.message : String(error)))
  }
}

function readCatalog(root, required) {
  const file = path.join(root, EFFECT_CATALOG_FILENAME)
  const value = readJson(file, required)
  if (value === null) return null
  const validation = validateEffectCatalog(value)
  if (!validation.ok) {
    throw new LibraryUpdateError('效果目录校验失败（' + file + '）：' + validation.errors.join('；'))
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

function markReadOnly(root) {
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const absolute = path.join(root, entry.name)
    if (entry.isDirectory()) markReadOnly(absolute)
    else {
      try { fs.chmodSync(absolute, 0o444) } catch (_error) { /* ignore */ }
    }
  }
}

function listFiles(root) {
  const files = []
  const visit = (dir, prefix) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.name === '.git' || entry.name === '_backups') continue
      const absolute = path.join(dir, entry.name)
      const relative = prefix ? prefix + '/' + entry.name : entry.name
      if (entry.isDirectory()) visit(absolute, relative)
      else if (entry.isFile()) files.push(relative)
    }
  }
  visit(root, '')
  files.sort()
  return files
}

function sha256File(file) {
  const hash = crypto.createHash('sha256')
  const buffer = Buffer.alloc(1024 * 1024)
  const descriptor = fs.openSync(file, 'r')
  try {
    let read = 0
    while ((read = fs.readSync(descriptor, buffer, 0, buffer.length, null)) > 0) {
      hash.update(buffer.subarray(0, read))
    }
  } finally {
    fs.closeSync(descriptor)
  }
  return hash.digest('hex')
}

function timestamp() {
  return new Date().toISOString().replace(/[-:.TZ]/g, '')
}

function versionParts(value) {
  const match = String(value || '').trim().match(/^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$/)
  if (!match) return null
  return [Number(match[1]), Number(match[2]), Number(match[3])]
}

export function compareVersions(left, right) {
  const a = versionParts(left)
  const b = versionParts(right)
  if (!a || !b) return null
  for (let index = 0; index < 3; index += 1) {
    if (a[index] !== b[index]) return a[index] < b[index] ? -1 : 1
  }
  return 0
}

function extractArchive(archive, destination) {
  fs.mkdirSync(destination, { recursive: true })
  const command = 'Expand-Archive -LiteralPath $env:PPT_UPDATE_SRC -DestinationPath $env:PPT_UPDATE_DST -Force'
  const result = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
    env: {
      ...process.env,
      PPT_UPDATE_SRC: archive,
      PPT_UPDATE_DST: destination,
    },
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error) throw new LibraryUpdateError('解压失败：' + archive + '：' + result.error.message)
  if (result.status !== 0) {
    const detail = String(result.stderr || result.stdout || '').trim()
    throw new LibraryUpdateError('解压失败：' + archive + (detail ? '：' + detail : ''))
  }
}

function locateSuiteRoot(root) {
  if (fs.existsSync(path.join(root, 'suite.json'))) return root
  const entries = fs.readdirSync(root, { withFileTypes: true })
  const candidates = entries
    .filter((entry) => entry.isDirectory())
    .map((entry) => path.join(root, entry.name))
    .filter((dir) => fs.existsSync(path.join(dir, 'suite.json')))
  if (candidates.length === 1) return candidates[0]
  throw new LibraryUpdateError('找不到 suite.json：' + root)
}

function safeComponentName(component) {
  const name = String(component && component.name ? component.name : '').trim()
  if (!name || name !== path.basename(name) || name.includes('..') || /[\\/]/.test(name)) {
    throw new LibraryUpdateError('suite.json 组件名无效：' + (component && component.name ? component.name : '（空）'))
  }
  return name
}

function findComponent(manifest, kind) {
  const list = Array.isArray(manifest && manifest.components) ? manifest.components : []
  const component = list.find((entry) => entry && entry.kind === kind)
  if (!component) throw new LibraryUpdateError('suite.json 缺少 ' + kind + ' 组件')
  return component
}

function verifyComponent(root, component) {
  const file = path.join(root, safeComponentName(component))
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    throw new LibraryUpdateError('suite 缺少组件文件：' + file)
  }
  if (component.sha256) {
    const actual = sha256File(file)
    if (actual.toLowerCase() !== String(component.sha256).toLowerCase()) {
      throw new LibraryUpdateError('组件校验失败（sha256 不匹配）：' + component.name)
    }
  }
  return file
}

function locateLibraryRoot(extractedRoot) {
  const candidates = []
  const visit = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue
      const absolute = path.join(dir, entry.name)
      if (fs.existsSync(path.join(absolute, EFFECT_CATALOG_FILENAME))) candidates.push(absolute)
      visit(absolute)
    }
  }
  visit(extractedRoot)
  if (candidates.length === 1) return candidates[0]
  const conventional = path.join(extractedRoot, 'ppt-effects')
  if (fs.existsSync(path.join(conventional, EFFECT_CATALOG_FILENAME))) return conventional
  throw new LibraryUpdateError('基础库组件中找不到唯一的效果目录')
}

function locatePreviewRoot(extractedRoot) {
  const conventional = path.join(extractedRoot, 'free', 'previews')
  if (fs.existsSync(conventional) && fs.statSync(conventional).isDirectory()) return conventional
  throw new LibraryUpdateError('预览包缺少 free/previews 目录')
}

function userPreviewDirs(userCatalog) {
  const dirs = new Set()
  if (!userCatalog) return dirs
  for (const effect of userCatalog.effects) {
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

function previewTouchesUser(relative, protectedDirs) {
  for (const dir of protectedDirs) {
    if (relative === dir || relative.startsWith(dir + '/')) return dir
  }
  return ''
}

function pluginVersion() {
  try {
    const file = new URL('../package.json', import.meta.url)
    return JSON.parse(fs.readFileSync(file, 'utf8')).version || ''
  } catch (_error) {
    return ''
  }
}

export function updateLibraryFromSuite(options = {}) {
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const workspaceRoot = path.resolve(String(options.workspaceRoot || ''))
  const suitePath = path.resolve(String(options.suitePath || ''))
  const apply = options.apply === true
  if (!options.baseRoot || !options.userRoot || !options.effectiveRoot || !options.workspaceRoot || !options.suitePath) {
    throw new LibraryUpdateError('更新需要 baseRoot / userRoot / effectiveRoot / workspaceRoot / suitePath')
  }
  if (!fs.existsSync(baseRoot) || !fs.statSync(baseRoot).isDirectory()) {
    throw new LibraryUpdateError('基础库不存在或不是目录：' + baseRoot)
  }
  if (!fs.existsSync(userRoot) || !fs.statSync(userRoot).isDirectory()) {
    throw new LibraryUpdateError('用户库不存在或不是目录：' + userRoot)
  }
  if (!fs.existsSync(workspaceRoot) || !fs.statSync(workspaceRoot).isDirectory()) {
    throw new LibraryUpdateError('工作区不存在或不是目录：' + workspaceRoot)
  }
  if (!fs.existsSync(suitePath)) throw new LibraryUpdateError('更新包不存在：' + suitePath)
  const roots = [baseRoot, userRoot, effectiveRoot]
  for (let left = 0; left < roots.length; left += 1) {
    for (let right = left + 1; right < roots.length; right += 1) {
      if (sameOrInside(roots[left], roots[right]) || sameOrInside(roots[right], roots[left])) {
        throw new LibraryUpdateError('基础库、用户库、有效库不能相同或互相包含')
      }
    }
  }
  if (fs.existsSync(effectiveRoot)
    && (!fs.statSync(effectiveRoot).isDirectory() || !isEffectiveLibrary(effectiveRoot))) {
    throw new LibraryUpdateError('有效库路径已存在但不是叠加库（缺 effective-library.json），拒绝更新：' + effectiveRoot)
  }
  const currentCatalogFile = path.join(baseRoot, EFFECT_CATALOG_FILENAME)
  const rawCurrentCatalog = readJson(currentCatalogFile, true)
  if (String(rawCurrentCatalog.catalogVersion) !== String(EFFECT_CATALOG_VERSION)) {
    throw new LibraryUpdateError('当前基础库 catalogVersion=' + rawCurrentCatalog.catalogVersion
      + '，本更新器只支持 ' + EFFECT_CATALOG_VERSION + '；需要迁移')
  }
  const currentValidation = validateEffectCatalog(rawCurrentCatalog)
  if (!currentValidation.ok) {
    throw new LibraryUpdateError('当前基础库目录校验失败（' + currentCatalogFile + '）：' + currentValidation.errors.join('；'))
  }
  const currentBaseCatalog = rawCurrentCatalog
  const userCatalog = readCatalog(userRoot, false)
  const stamp = timestamp() + '-' + crypto.randomBytes(3).toString('hex')
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-suite-update-'))
  try {
    let suiteDir = suitePath
    if (fs.statSync(suitePath).isFile()) {
      const extracted = path.join(tempRoot, 'suite')
      extractArchive(suitePath, extracted)
      suiteDir = locateSuiteRoot(extracted)
    } else {
      suiteDir = locateSuiteRoot(suitePath)
    }
    const manifestFile = path.join(suiteDir, 'suite.json')
    const manifest = readJson(manifestFile, true)
    if (!manifest || typeof manifest !== 'object' || Array.isArray(manifest)) {
      throw new LibraryUpdateError('suite.json 必须是对象：' + manifestFile)
    }
    const libraryComponent = findComponent(manifest, 'library')
    const previewsComponent = findComponent(manifest, 'previews')
    const workbenchComponent = Array.isArray(manifest.components)
      ? manifest.components.find((entry) => entry && entry.kind === 'workbench')
      : null
    const libraryZip = verifyComponent(suiteDir, libraryComponent)
    const previewsZip = verifyComponent(suiteDir, previewsComponent)
    let skillVersion = ''
    const skillComponent = Array.isArray(manifest.components)
      ? manifest.components.find((entry) => entry && entry.kind === 'ppt-master-skill')
      : null
    if (skillComponent) {
      verifyComponent(suiteDir, skillComponent)
      skillVersion = String(skillComponent.version || '')
    }

    const libraryStage = path.join(tempRoot, 'library')
    const previewsStage = path.join(tempRoot, 'previews')
    extractArchive(libraryZip, libraryStage)
    extractArchive(previewsZip, previewsStage)
    const newBaseRoot = locateLibraryRoot(libraryStage)
    const newPreviewsRoot = locatePreviewRoot(previewsStage)
    const newCatalogFile = path.join(newBaseRoot, EFFECT_CATALOG_FILENAME)
    const rawNewCatalog = readJson(newCatalogFile, true)
    if (String(rawNewCatalog.catalogVersion) !== String(EFFECT_CATALOG_VERSION)) {
      throw new LibraryUpdateError('新基础库 catalogVersion=' + rawNewCatalog.catalogVersion
        + '，需要迁移；当前更新器只支持 ' + EFFECT_CATALOG_VERSION)
    }
    const newValidation = validateEffectCatalog(rawNewCatalog)
    if (!newValidation.ok) {
      throw new LibraryUpdateError('新基础库目录校验失败（' + newCatalogFile + '）：' + newValidation.errors.join('；'))
    }
    const newBaseCatalog = rawNewCatalog
    if (String(newBaseCatalog.previewRoot || '') !== String(currentBaseCatalog.previewRoot || '')) {
      throw new LibraryUpdateError('预览根目录不兼容，需要迁移：'
        + currentBaseCatalog.previewRoot + ' → ' + newBaseCatalog.previewRoot)
    }
    if (!fs.existsSync(path.join(newBaseRoot, 'SKILL.md')) || !fs.existsSync(path.join(newBaseRoot, 'index.md'))) {
      throw new LibraryUpdateError('新基础库缺少 SKILL.md 或 index.md')
    }
    const fromVersion = String(currentBaseCatalog.library && currentBaseCatalog.library.version || '')
    const toVersion = String(newBaseCatalog.library && newBaseCatalog.library.version || '')
    const versionCompare = compareVersions(toVersion, fromVersion)
    if (versionCompare !== null && versionCompare < 0 && options.force !== true) {
      throw new LibraryUpdateError('拒绝降级基础库：' + fromVersion + ' → ' + toVersion + '（需要强制更新才可继续）')
    }
    const previewFiles = listFiles(newPreviewsRoot)
    if (!previewFiles.length) throw new LibraryUpdateError('预览包为空：' + newPreviewsRoot)
    const protectedDirs = userPreviewDirs(userCatalog)
    for (const relative of previewFiles) {
      const collided = previewTouchesUser(relative, protectedDirs)
      if (collided) {
        throw new LibraryUpdateError('新预览包与用户效果预览路径冲突：' + relative
          + '（用户效果目录：' + collided + '）')
      }
    }
    const currentWorkbenchVersion = pluginVersion()
    const availableWorkbenchVersion = String(workbenchComponent && workbenchComponent.version || '')
    const warnings = []
    if (versionCompare === 0) warnings.push('基础库版本未变化：' + fromVersion)
    if (availableWorkbenchVersion && currentWorkbenchVersion
      && availableWorkbenchVersion !== currentWorkbenchVersion) {
      warnings.push('套件的插件版本是 ' + availableWorkbenchVersion + '，当前插件是 '
        + currentWorkbenchVersion + '；插件本体需通过更新弹窗的「下载并更新插件」或安装器更新')
    }
    warnings.push('预览包按覆盖更新，不删除旧基础预览文件；用户效果预览会被保留')
    const plan = {
      applied: false,
      suiteVersion: String(manifest.suiteVersion || ''),
      fromVersion,
      toVersion,
      fromCatalogVersion: currentBaseCatalog.catalogVersion,
      toCatalogVersion: newBaseCatalog.catalogVersion,
      libraryComponentVersion: String(libraryComponent.version || ''),
      previewsComponentVersion: String(previewsComponent.version || ''),
      workbenchVersion: availableWorkbenchVersion,
      currentWorkbenchVersion,
      skillVersion,
      previewRoot: String(newBaseCatalog.previewRoot || ''),
      previewFiles: previewFiles.length,
      baseRoot,
      backupBase: baseRoot + '.bak-' + stamp,
      workspaceRoot,
      warnings,
    }
    if (!apply) return plan

    const backupBase = baseRoot + '.bak-' + stamp
    const previewBackup = path.join(workspaceRoot, '.backups', 'previews-' + stamp)
    const previewTargetRoot = path.join(workspaceRoot, 'free', 'previews')
    let baseMoved = false
    const previewOps = []
    try {
      fs.renameSync(baseRoot, backupBase)
      baseMoved = true
      fs.cpSync(newBaseRoot, baseRoot, { recursive: true })
      markReadOnly(baseRoot)
      for (const relative of previewFiles) {
        const source = path.join(newPreviewsRoot, ...relative.split('/'))
        const target = path.join(previewTargetRoot, ...relative.split('/'))
        if (!sameOrInside(previewTargetRoot, target)) {
          throw new LibraryUpdateError('预览目标越出工作区：' + target)
        }
        const existed = fs.existsSync(target)
        if (existed && !fs.statSync(target).isFile()) {
          throw new LibraryUpdateError('预览目标不是文件：' + target)
        }
        const operation = { relative, target, existed, backup: '' }
        if (existed) {
          operation.backup = path.join(previewBackup, ...relative.split('/'))
          fs.mkdirSync(path.dirname(operation.backup), { recursive: true })
          fs.copyFileSync(target, operation.backup)
        }
        previewOps.push(operation)
        fs.mkdirSync(path.dirname(target), { recursive: true })
        if (existed) {
          try { fs.chmodSync(target, 0o666) } catch (_error) { /* ignore */ }
        }
        fs.copyFileSync(source, target)
      }
      const effective = buildEffectiveLibrary({
        baseRoot,
        userRoot,
        effectiveRoot,
        replace: isEffectiveLibrary(effectiveRoot),
      })
      return {
        ...plan,
        applied: true,
        backupBase,
        previewBackupRoot: fs.existsSync(previewBackup) ? previewBackup : '',
        previewFilesApplied: previewFiles.length,
        effective,
      }
    } catch (error) {
      const restoreErrors = []
      for (const operation of previewOps.slice().reverse()) {
        try {
          if (operation.existed) {
            if (fs.existsSync(operation.target)) {
              try { fs.chmodSync(operation.target, 0o666) } catch (_ignore) { /* ignore */ }
            }
            fs.mkdirSync(path.dirname(operation.target), { recursive: true })
            fs.copyFileSync(operation.backup, operation.target)
          } else if (fs.existsSync(operation.target)) {
            fs.rmSync(operation.target, { force: true })
          }
        } catch (restoreError) {
          restoreErrors.push('预览 ' + operation.relative + '：' + (restoreError && restoreError.message ? restoreError.message : String(restoreError)))
        }
      }
      if (baseMoved) {
        if (fs.existsSync(baseRoot)) removeTree(baseRoot)
        try { fs.renameSync(backupBase, baseRoot) } catch (restoreError) {
          restoreErrors.push('基础库：' + (restoreError && restoreError.message ? restoreError.message : String(restoreError)))
        }
      }
      if (restoreErrors.length && error instanceof Error) {
        error.message += '；回滚异常：' + restoreErrors.join('；')
      }
      throw error
    }
  } finally {
    removeTree(tempRoot)
  }
}
