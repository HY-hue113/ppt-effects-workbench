import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { compareVersions } from './library-update.js'

export const PLUGIN_PACKAGE_NAME = 'dsh-ppt-workbench'

export class PluginUpdateError extends Error {
  constructor(message) {
    super(message)
    this.name = 'PluginUpdateError'
  }
}

function readJson(file) {
  let text
  try {
    text = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')
  } catch (error) {
    throw new PluginUpdateError('读取失败：' + file + '：' + (error && error.message ? error.message : String(error)))
  }
  try {
    return JSON.parse(text)
  } catch (_error) {
    throw new PluginUpdateError('JSON 无效：' + file)
  }
}

export function readPluginPackage(pluginRoot) {
  const root = path.resolve(String(pluginRoot || ''))
  const file = path.join(root, 'package.json')
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    throw new PluginUpdateError('找不到插件 package.json：' + file)
  }
  const pkg = readJson(file)
  if (!pkg || typeof pkg !== 'object') throw new PluginUpdateError('插件 package.json 内容无效：' + file)
  return {
    root,
    packageFile: file,
    name: String(pkg.name || ''),
    version: String(pkg.version || ''),
  }
}

/**
 * Whether this running plugin is a release-installed copy that can safely be
 * replaced from a GitHub Release plugin zip. Source checkouts and local @local
 * links are deliberately refused: replacing them would destroy development or
 * user changes and can change the package identity the DSH profile links to.
 */
export function getPluginUpdateSupport(pluginRoot) {
  if (!pluginRoot) {
    return { supported: false, reason: '缺少插件目录', pluginRoot: '', packageName: '', version: '' }
  }
  const root = path.resolve(String(pluginRoot))
  let pkg
  try {
    if (!fs.existsSync(root) || !fs.statSync(root).isDirectory()) {
      return { supported: false, reason: '找不到插件目录：' + root, pluginRoot: root, packageName: '', version: '' }
    }
    pkg = readPluginPackage(root)
  } catch (error) {
    return {
      supported: false,
      reason: error && error.message ? error.message : String(error),
      pluginRoot: root,
      packageName: '',
      version: '',
    }
  }
  if (fs.existsSync(path.join(root, '.git'))) {
    return {
      supported: false,
      reason: '当前插件目录是 Git 源码 checkout，不能自动覆盖；请使用发行安装目录',
      pluginRoot: root,
      packageName: pkg.name,
      version: pkg.version,
    }
  }
  if (pkg.name !== PLUGIN_PACKAGE_NAME) {
    return {
      supported: false,
      reason: '当前插件包名是 ' + (pkg.name || '(空)') + '，不是发行包名 ' + PLUGIN_PACKAGE_NAME
        + '（可能是 @local 源码链接），不支持自动替换',
      pluginRoot: root,
      packageName: pkg.name,
      version: pkg.version,
    }
  }
  return {
    supported: true,
    reason: '',
    pluginRoot: root,
    packageName: pkg.name,
    version: pkg.version,
  }
}

function extractArchive(archive, destination) {
  fs.mkdirSync(destination, { recursive: true })
  const command = 'Expand-Archive -LiteralPath $env:PPT_PLUGIN_UPDATE_SRC -DestinationPath $env:PPT_PLUGIN_UPDATE_DST -Force'
  const result = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
    env: {
      ...process.env,
      PPT_PLUGIN_UPDATE_SRC: archive,
      PPT_PLUGIN_UPDATE_DST: destination,
    },
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error) throw new PluginUpdateError('解压插件失败：' + result.error.message)
  if (result.status !== 0) {
    const detail = String(result.stderr || result.stdout || '').trim()
    throw new PluginUpdateError('解压插件失败：' + archive + (detail ? '：' + detail : ''))
  }
}

function findExtractedPluginRoot(extractedRoot) {
  const candidates = []
  if (fs.existsSync(path.join(extractedRoot, 'package.json'))) candidates.push(extractedRoot)
  for (const entry of fs.readdirSync(extractedRoot, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue
    const dir = path.join(extractedRoot, entry.name)
    if (fs.existsSync(path.join(dir, 'package.json'))) candidates.push(dir)
  }
  if (candidates.length !== 1) {
    throw new PluginUpdateError('插件包结构不对：解压后应有一个包含 package.json 的目录')
  }
  return candidates[0]
}

function removeTree(dir) {
  if (!dir || !fs.existsSync(dir)) return
  try {
    fs.rmSync(dir, { recursive: true, force: true })
  } catch (_error) { /* best effort for our temporary directory */ }
}

function listRelativeFiles(root, prefix = '') {
  const files = []
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const relative = prefix ? prefix + '/' + entry.name : entry.name
    if (entry.isSymbolicLink()) continue
    if (entry.isDirectory()) files.push(...listRelativeFiles(path.join(root, entry.name), relative))
    else if (entry.isFile()) files.push(relative)
  }
  return files
}

function timestamp() {
  return new Date().toISOString().replace(/[-:.TZ]/g, '') + '-' + crypto.randomBytes(3).toString('hex')
}

/**
 * Replace the installed plugin directory from a release plugin zip.
 * The old directory is preserved as a sibling backup. `cordis.patch.yml` is
 * carried over so per-machine/profile config survives the package swap.
 * The caller must tell the user to restart DSH: the running Host keeps using
 * the already-loaded modules until then.
 */
export function installPluginArchive(options = {}) {
  const pluginRoot = path.resolve(String(options.pluginRoot || ''))
  const archivePath = path.resolve(String(options.archivePath || ''))
  const support = getPluginUpdateSupport(pluginRoot)
  if (!support.supported) throw new PluginUpdateError(support.reason)
  if (!fs.existsSync(archivePath) || !fs.statSync(archivePath).isFile()) {
    throw new PluginUpdateError('找不到插件更新包：' + archivePath)
  }
  const parent = path.dirname(pluginRoot)
  const stagingRoot = fs.mkdtempSync(path.join(parent, '.ppt-plugin-update-'))
  const backupRoot = pluginRoot + '.bak-' + timestamp()
  let newInstalled = false
  let oldMovedToBackup = false
  try {
    extractArchive(archivePath, stagingRoot)
    const newRoot = findExtractedPluginRoot(stagingRoot)
    const newPkg = readPluginPackage(newRoot)
    if (newPkg.name !== support.packageName) {
      throw new PluginUpdateError('更新包插件名不一致：当前 ' + support.packageName + '，更新包 ' + newPkg.name)
    }
    if (newPkg.name !== PLUGIN_PACKAGE_NAME) {
      throw new PluginUpdateError('更新包不是发行插件包：' + newPkg.name)
    }
    if (options.expectedVersion && newPkg.version !== String(options.expectedVersion)) {
      throw new PluginUpdateError('更新包版本不一致：Release ' + options.expectedVersion + '，包内 ' + newPkg.version)
    }
    if (!newPkg.version) throw new PluginUpdateError('更新包缺少版本号')
    const cmp = compareVersions(newPkg.version, support.version)
    if (options.force !== true && (cmp === null || cmp <= 0)) {
      throw new PluginUpdateError('没有更新的插件版本：当前 ' + (support.version || '未知') + '，更新包 ' + newPkg.version)
    }
    const oldConfig = path.join(pluginRoot, 'cordis.patch.yml')
    const newConfig = path.join(newRoot, 'cordis.patch.yml')
    let preservedConfig = false
    if (fs.existsSync(oldConfig) && fs.statSync(oldConfig).isFile()) {
      fs.copyFileSync(oldConfig, newConfig)
      preservedConfig = true
    }
    const preservedUnknownFiles = []
    for (const relative of listRelativeFiles(pluginRoot)) {
      if (relative === 'cordis.patch.yml') continue
      const target = path.join(newRoot, ...relative.split('/'))
      if (fs.existsSync(target)) continue
      const source = path.join(pluginRoot, ...relative.split('/'))
      fs.mkdirSync(path.dirname(target), { recursive: true })
      fs.copyFileSync(source, target)
      preservedUnknownFiles.push(relative)
    }
    fs.renameSync(pluginRoot, backupRoot)
    oldMovedToBackup = true
    try {
      fs.renameSync(newRoot, pluginRoot)
      newInstalled = true
    } catch (error) {
      throw new PluginUpdateError('替换插件目录失败（可能被运行中的程序占用）：' + (error && error.message ? error.message : String(error)))
    }
    const installed = readPluginPackage(pluginRoot)
    if (installed.name !== support.packageName || installed.version !== String(options.expectedVersion || newPkg.version)) {
      throw new PluginUpdateError('替换后校验失败：' + installed.name + '@' + installed.version)
    }
    return {
      applied: true,
      fromVersion: support.version,
      toVersion: installed.version,
      pluginRoot,
      backupRoot,
      preservedConfig,
      preservedUnknownFiles,
      restartRequired: true,
    }
  } catch (error) {
    if (newInstalled && fs.existsSync(pluginRoot)) removeTree(pluginRoot)
    if (oldMovedToBackup && fs.existsSync(backupRoot) && !fs.existsSync(pluginRoot)) {
      try { fs.renameSync(backupRoot, pluginRoot) } catch (_error) { /* leave backup for manual recovery */ }
    }
    throw error instanceof PluginUpdateError ? error : new PluginUpdateError(error && error.message ? error.message : String(error))
  } finally {
    removeTree(stagingRoot)
  }
}
