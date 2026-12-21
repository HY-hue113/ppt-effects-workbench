import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { EFFECT_CATALOG_FILENAME, validateEffectCatalog } from './effect-catalog.js'

/**
 * 基础库 + 用户库 → 有效库。
 *
 * 这一层做用户层的叠加、覆盖和隐藏：
 * - 基础库只读（文件只读时用硬链接，写权限不明时复制）；用户库只读挂载到有效库；
 * - 两个库的文件路径不能碰撞，避免悄悄改掉基础库效果；
 * - effect-catalog 按 base + user 合并，用户条目带 layer: 'user'；同 ID 且 baseOverride:true 的条目覆盖基础效果；
 * - 用户目录里的 baseDeletions 只从有效目录隐藏基础条目，不删除基础库文件；
 * - 生成带用户入口说明的 SKILL.md / index.md，并能被现有 effect-catalog 契约读取。
 * - 有效库整个文件树设为只读，写入只能走后续发布服务，不在这里改源库。
 */

export class LibraryOverlayError extends Error {
  constructor(message) {
    super(message)
    this.name = 'LibraryOverlayError'
  }
}

export const EFFECTIVE_LIBRARY_MARKER = 'effective-library.json'
const SKIP_DIR_NAMES = new Set(['.git', '_backups', '__pycache__', 'node_modules', '.venv', 'venv'])
const GENERATED_ROOT_FILES = new Set([EFFECT_CATALOG_FILENAME, 'SKILL.md', 'index.md', EFFECTIVE_LIBRARY_MARKER])

export function isEffectiveLibrary(root) {
  try {
    const value = JSON.parse(fs.readFileSync(path.join(String(root || ''), EFFECTIVE_LIBRARY_MARKER), 'utf8').replace(/^\uFEFF/, ''))
    return Boolean(value && value.kind === 'ppt-effects-effective-library')
  } catch (_error) {
    return false
  }
}

function onDisk(root, relativePath) {
  return path.join(root, ...relativePath.split('/'))
}

function ensureDir(dir) {
  fs.mkdirSync(dir, { recursive: true })
}

function isInside(parent, child) {
  const relative = path.relative(parent, child)
  if (relative === '') return true
  if (path.isAbsolute(relative)) return false
  return relative.split(path.sep)[0] !== '..'
}

function assertPaths(baseRoot, userRoot, effectiveRoot) {
  if (isInside(effectiveRoot, baseRoot) || isInside(effectiveRoot, userRoot)) {
    throw new LibraryOverlayError('有效库不能包含基础库或用户库，否则会移动/删除源资产')
  }
  if (isInside(baseRoot, effectiveRoot) || isInside(userRoot, effectiveRoot)) {
    throw new LibraryOverlayError('基础库或用户库不能放在有效库里面')
  }
  if (isInside(baseRoot, userRoot) || isInside(userRoot, baseRoot)) {
    throw new LibraryOverlayError('基础库与用户库必须分开，不能互相包含')
  }
}

function listFiles(root) {
  if (!fs.existsSync(root)) return []
  if (!fs.statSync(root).isDirectory()) throw new LibraryOverlayError('不是目录：' + root)
  const files = []
  const stack = [{ abs: root, rel: '' }]
  while (stack.length) {
    const current = stack.pop()
    for (const entry of fs.readdirSync(current.abs, { withFileTypes: true })) {
      const relative = current.rel ? current.rel + '/' + entry.name : entry.name
      const absolute = path.join(current.abs, entry.name)
      if (entry.isSymbolicLink()) {
        throw new LibraryOverlayError('暂不支持符号链接：' + absolute)
      }
      if (entry.isDirectory()) {
        if (SKIP_DIR_NAMES.has(entry.name)) continue
        stack.push({ abs: absolute, rel: relative })
        continue
      }
      if (!entry.isFile()) continue
      if (!current.rel && GENERATED_ROOT_FILES.has(entry.name)) continue
      files.push(relative)
    }
  }
  return files.sort()
}

function isReadOnly(file) {
  return (fs.statSync(file).mode & 0o222) === 0
}

function makeReadOnly(file) {
  fs.chmodSync(file, 0o444)
}

function removeTree(dir) {
  if (!fs.existsSync(dir)) return
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const absolute = path.join(dir, entry.name)
    if (entry.isDirectory()) {
      removeTree(absolute)
    } else {
      try { fs.chmodSync(absolute, 0o666) } catch (_error) { /* ignore */ }
      try { fs.unlinkSync(absolute) } catch (_error) { /* ignore */ }
    }
  }
  try { fs.rmdirSync(dir) } catch (_error) { /* ignore */ }
}

function readCatalog(root, required) {
  const file = path.join(root, EFFECT_CATALOG_FILENAME)
  if (!fs.existsSync(file)) {
    if (required) throw new LibraryOverlayError('找不到效果目录：' + file)
    return null
  }
  let value
  try {
    value = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (error) {
    throw new LibraryOverlayError('效果目录不是合法 JSON：' + file + '：' + (error && error.message ? error.message : String(error)))
  }
  const validation = validateEffectCatalog(value)
  if (!validation.ok) {
    throw new LibraryOverlayError('效果目录校验失败（' + file + '）：' + validation.errors.join('；'))
  }
  return value
}

function normalizeBaseDeletions(user) {
  if (!user || user.baseDeletions === undefined) return []
  if (!Array.isArray(user.baseDeletions)) {
    throw new LibraryOverlayError('baseDeletions 必须是数组')
  }
  const seen = new Set()
  const ids = []
  for (const value of user.baseDeletions) {
    if (typeof value !== 'string' || !value.trim()) {
      throw new LibraryOverlayError('baseDeletions 只能包含非空效果 ID')
    }
    const id = value.trim()
    if (seen.has(id)) throw new LibraryOverlayError('baseDeletions 中的 ID 重复：' + id)
    seen.add(id)
    ids.push(id)
  }
  return ids
}

function mergeCatalog(base, user) {
  const baseEffects = base.effects
  const userEffects = user ? user.effects : []
  const baseIds = new Set()
  for (const effect of baseEffects) {
    if (baseIds.has(effect.id)) throw new LibraryOverlayError('基础库效果 ID 重复：' + effect.id)
    baseIds.add(effect.id)
  }
  const deletions = normalizeBaseDeletions(user)
  const deletionSet = new Set(deletions)
  for (const id of deletions) {
    if (!baseIds.has(id)) throw new LibraryOverlayError('baseDeletions 引用了不存在的基础效果：' + id)
  }
  const userIds = new Set()
  const overrides = new Map()
  for (const effect of userEffects) {
    if (userIds.has(effect.id)) throw new LibraryOverlayError('用户效果 ID 重复：' + effect.id)
    userIds.add(effect.id)
    if (effect.baseOverride === true) {
      if (!baseIds.has(effect.id)) {
        throw new LibraryOverlayError('基础效果覆盖引用了不存在的基础 ID：' + effect.id)
      }
      if (deletionSet.has(effect.id)) {
        throw new LibraryOverlayError('同一基础效果不能同时覆盖和隐藏：' + effect.id)
      }
      overrides.set(effect.id, effect)
      continue
    }
    if (baseIds.has(effect.id)) {
      throw new LibraryOverlayError('用户效果 ID 与基础库/另一用户效果重复：' + effect.id)
    }
    if (deletionSet.has(effect.id)) {
      throw new LibraryOverlayError('用户效果 ID 与隐藏的基础效果 ID 冲突：' + effect.id)
    }
  }
  const mergedEffects = []
  for (const effect of baseEffects) {
    if (deletionSet.has(effect.id)) continue
    const override = overrides.get(effect.id)
    if (override) {
      const mergedOverride = { ...effect, ...override, id: effect.id, layer: 'user', baseOverride: true }
      if (!Object.prototype.hasOwnProperty.call(override, 'versions')) delete mergedOverride.versions
      mergedEffects.push(mergedOverride)
    } else {
      mergedEffects.push(effect)
    }
  }
  for (const effect of userEffects) {
    if (effect.baseOverride === true) continue
    mergedEffects.push({ ...effect, layer: 'user' })
  }
  const merged = {
    ...base,
    generatedAt: new Date().toISOString(),
    effects: mergedEffects,
    ...(deletions.length ? {
      baseDeletions: deletions,
      baseDeletionDisplayIds: baseEffects
        .filter((effect) => deletionSet.has(effect.id) && effect.libraryId)
        .map((effect) => String(effect.libraryId)),
    } : {}),
  }
  const validation = validateEffectCatalog(merged)
  if (!validation.ok) {
    throw new LibraryOverlayError('合并后的效果目录校验失败：' + validation.errors.join('；'))
  }
  return merged
}

function hiddenBaseSection(baseEffects, deletions) {
  if (!deletions.length) return ''
  const names = new Map(baseEffects.map((effect) => [effect.id, effect.name]))
  const lines = [
    '',
    '---',
    '',
    '## 用户隐藏的基础效果',
    '',
    '以下基础效果已由用户层隐藏，目录中不再列出；基础库文件未删除。',
    '',
    '| 基础效果 ID | 名称 |',
    '| --- | --- |',
  ]
  for (const id of deletions) {
    lines.push('| ' + markdownCell(id) + ' | ' + markdownCell(names.get(id) || '') + ' |')
  }
  return lines.join('\n')
}

function markdownCell(value) {
  return String(value == null ? '' : value).replace(/\|/g, '\\|').replace(/\r?\n/g, ' ')
}

function userSection(effects, options = {}) {
  const list = options.skillReadyOnly
    ? effects.filter((effect) => effect.status && effect.status.skill === 'ready')
    : effects
  if (!list.length) return ''
  const lines = [
    '',
    '---',
    '',
    '## 用户叠加效果（自动生成）',
    '',
    '以下条目来自用户库，已合入当前有效库；路径相对本库根，不要直接修改本库。',
    '',
  ]
  if (options.withSkillColumns) {
    lines.push('| ID | 名称 | 说明 | 配方 | spec |')
    lines.push('| --- | --- | --- | --- | --- |')
    for (const effect of list) {
      const recipe = effect.skill && effect.skill.recipe ? '`' + markdownCell(effect.skill.recipe) + '`' : '—'
      const spec = effect.skill && effect.skill.spec ? '`' + markdownCell(effect.skill.spec) + '`' : '—'
      lines.push('| ' + markdownCell(effect.id) + ' | ' + markdownCell(effect.name) + ' | ' + markdownCell(effect.summary) + ' | ' + recipe + ' | ' + spec + ' |')
    }
  } else {
    lines.push('| ID | 名称 | 说明 |')
    lines.push('| --- | --- | --- |')
    for (const effect of list) {
      lines.push('| ' + markdownCell(effect.id) + ' | ' + markdownCell(effect.name) + ' | ' + markdownCell(effect.summary) + ' |')
    }
  }
  return lines.join('\n')
}

function appendSection(baseText, section) {
  if (!section) return baseText
  const prefix = baseText.endsWith('\n') ? baseText : baseText + '\n'
  return prefix + section + '\n'
}

function readBaseText(baseRoot, name) {
  const file = path.join(baseRoot, name)
  if (!fs.existsSync(file)) throw new LibraryOverlayError('基础库缺少 ' + name + '：' + file)
  return fs.readFileSync(file, 'utf8')
}

function backupPath(outRoot) {
  const parent = path.dirname(outRoot)
  const name = path.basename(outRoot)
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '')
  let candidate = path.join(parent, name + '.bak-' + stamp)
  let n = 1
  while (fs.existsSync(candidate)) {
    candidate = path.join(parent, name + '.bak-' + stamp + '-' + n)
    n += 1
  }
  return candidate
}

export function buildEffectiveLibrary(options) {
  const baseRoot = path.resolve(String(options.baseRoot || ''))
  const userRoot = path.resolve(String(options.userRoot || ''))
  const effectiveRoot = path.resolve(String(options.effectiveRoot || ''))
  const replace = Boolean(options.replace)
  if (!options.baseRoot) throw new LibraryOverlayError('缺少 baseRoot')
  if (!options.userRoot) throw new LibraryOverlayError('缺少 userRoot')
  if (!options.effectiveRoot) throw new LibraryOverlayError('缺少 effectiveRoot')
  if (!fs.existsSync(baseRoot) || !fs.statSync(baseRoot).isDirectory()) {
    throw new LibraryOverlayError('基础库不存在或不是目录：' + baseRoot)
  }
  if (fs.existsSync(userRoot) && !fs.statSync(userRoot).isDirectory()) {
    throw new LibraryOverlayError('用户库不是目录：' + userRoot)
  }
  if (fs.existsSync(effectiveRoot)) {
    if (!fs.statSync(effectiveRoot).isDirectory()) {
      throw new LibraryOverlayError('有效库路径已存在但不是目录：' + effectiveRoot)
    }
    if (!replace) throw new LibraryOverlayError('有效库已存在；需要替换请显式传 replace: true：' + effectiveRoot)
    if (!isEffectiveLibrary(effectiveRoot)) {
      throw new LibraryOverlayError('有效库路径已存在但不是本构建器生成的叠加库，拒绝覆盖：' + effectiveRoot)
    }
  }
  assertPaths(baseRoot, userRoot, effectiveRoot)

  const base = readCatalog(baseRoot, true)
  const user = readCatalog(userRoot, false)
  const userEffects = user ? user.effects : []
  const mergedCatalog = mergeCatalog(base, user)
  const baseDeletions = normalizeBaseDeletions(user)
  const baseSkill = readBaseText(baseRoot, 'SKILL.md')
  const baseIndex = readBaseText(baseRoot, 'index.md')
  const baseFiles = listFiles(baseRoot)
  const userFiles = listFiles(userRoot)
  const baseSet = new Set(baseFiles)
  for (const relative of userFiles) {
    if (baseSet.has(relative)) {
      throw new LibraryOverlayError('用户库文件与基础库同名；覆盖基础效果也必须使用独立文件目录：' + relative)
    }
  }
  const warnings = []
  for (const name of ['SKILL.md', 'index.md']) {
    if (fs.existsSync(path.join(userRoot, name))) warnings.push('用户库的 ' + name + ' 未采用；用户效果说明由有效库自动生成')
  }

  const parent = path.dirname(effectiveRoot)
  ensureDir(parent)
  const stagingRoot = fs.mkdtempSync(path.join(parent, path.basename(effectiveRoot) + '.staging-'))
  let backup = null
  let linkedFromBase = 0
  let copiedFromBase = 0
  let copiedFromUser = 0
  try {
    for (const relative of baseFiles) {
      const source = onDisk(baseRoot, relative)
      const target = onDisk(stagingRoot, relative)
      ensureDir(path.dirname(target))
      if (isReadOnly(source)) {
        try {
          fs.linkSync(source, target)
          linkedFromBase += 1
          continue
        } catch (error) {
          if (!['EXDEV', 'EPERM', 'EACCES', 'ENOTSUP', 'EINVAL'].includes(error && error.code)) throw error
        }
      }
      fs.copyFileSync(source, target)
      makeReadOnly(target)
      copiedFromBase += 1
    }
    for (const relative of userFiles) {
      const source = onDisk(userRoot, relative)
      const target = onDisk(stagingRoot, relative)
      ensureDir(path.dirname(target))
      fs.copyFileSync(source, target)
      makeReadOnly(target)
      copiedFromUser += 1
    }

    writeReadOnly(path.join(stagingRoot, 'SKILL.md'), appendSection(
      appendSection(baseSkill, userSection(userEffects, { skillReadyOnly: true, withSkillColumns: true })),
      hiddenBaseSection(base.effects, baseDeletions),
    ))
    writeReadOnly(path.join(stagingRoot, 'index.md'), appendSection(
      appendSection(baseIndex, userSection(userEffects)),
      hiddenBaseSection(base.effects, baseDeletions),
    ))
    writeReadOnly(path.join(stagingRoot, EFFECT_CATALOG_FILENAME), JSON.stringify(mergedCatalog, null, 2) + '\n')
    writeReadOnly(path.join(stagingRoot, EFFECTIVE_LIBRARY_MARKER), JSON.stringify({
      kind: 'ppt-effects-effective-library',
      schemaVersion: 1,
      generatedAt: new Date().toISOString(),
      baseVersion: base.library && base.library.version ? base.library.version : '',
      baseGitHead: base.library && base.library.gitHead ? base.library.gitHead : '',
      baseEffects: base.effects.length,
      userEffects: userEffects.length,
      baseDeletions: baseDeletions.length,
      baseOverrides: userEffects.filter((effect) => effect && effect.baseOverride === true).length,
      effectiveEffects: mergedCatalog.effects.length,
    }, null, 2) + '\n')

    if (fs.existsSync(effectiveRoot)) {
      backup = backupPath(effectiveRoot)
      fs.renameSync(effectiveRoot, backup)
    }
    try {
      fs.renameSync(stagingRoot, effectiveRoot)
    } catch (error) {
      if (backup) fs.renameSync(backup, effectiveRoot)
      throw error
    }
  } catch (error) {
    removeTree(stagingRoot)
    throw error
  }

  return {
    ok: true,
    baseRoot,
    userRoot,
    effectiveRoot,
    baseEffects: base.effects.length,
    userEffects: userEffects.length,
    totalEffects: mergedCatalog.effects.length,
    baseDeletions: baseDeletions.length,
    baseOverrides: userEffects.filter((effect) => effect && effect.baseOverride === true).length,
    baseFiles: baseFiles.length,
    userFiles: userFiles.length,
    linkedFromBase,
    copiedFromBase,
    copiedFromUser,
    backup,
    warnings,
  }
}

function writeReadOnly(file, text) {
  ensureDir(path.dirname(file))
  fs.writeFileSync(file, text, 'utf8')
  makeReadOnly(file)
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2)
  let baseRoot = ''
  let userRoot = ''
  let effectiveRoot = ''
  let replace = false
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] === '--base') baseRoot = args[++i] || ''
    else if (args[i] === '--user') userRoot = args[++i] || ''
    else if (args[i] === '--out') effectiveRoot = args[++i] || ''
    else if (args[i] === '--replace') replace = true
  }
  try {
    const result = buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot, replace })
    console.log(JSON.stringify(result, null, 2))
  } catch (error) {
    console.error(String(error && error.message ? error.message : error))
    process.exitCode = 1
  }
}
