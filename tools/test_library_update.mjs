// 基础库更新测试：套件包 → 替换基础库 + 覆盖基础预览，用户层和用户预览保留；失败会滚回。
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { updateLibraryFromSuite } from '../lib/library-update.js'
import { buildEffectiveLibrary, isEffectiveLibrary } from '../lib/library-overlay.js'
import { applyLatestReleaseUpdate } from '../lib/release-update.js'

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

function writeFile(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text, 'utf8')
}

function writeJson(file, value) {
  writeFile(file, JSON.stringify(value, null, 2) + '\n')
}

function removeTree(root) {
  if (!fs.existsSync(root)) return
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const absolute = path.join(root, entry.name)
    if (entry.isDirectory()) removeTree(absolute)
    else {
      try { fs.chmodSync(absolute, 0o666) } catch (_error) { /* ignore */ }
    }
  }
  fs.rmSync(root, { recursive: true, force: true })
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

function zipFolder(sourceFolder, zipFile) {
  fs.mkdirSync(path.dirname(zipFile), { recursive: true })
  const command = 'Compress-Archive -LiteralPath $env:PPT_UPDATE_ZIP_SOURCE -DestinationPath $env:PPT_UPDATE_ZIP_TARGET -Force'
  const result = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
    env: {
      ...process.env,
      PPT_UPDATE_ZIP_SOURCE: sourceFolder,
      PPT_UPDATE_ZIP_TARGET: zipFile,
    },
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error || result.status !== 0) {
    throw new Error('测试夹具压缩失败：' + (result.error && result.error.message ? result.error.message : String(result.stderr || result.stdout)))
  }
}

function sha256File(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}

function baseCatalog(version, effects = null) {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    previewRoot: 'free/previews',
    library: { version, gitHead: 'update-test-' + version },
    effects: effects || [{
      id: '效果1',
      name: version === '1.1.0' ? '基础效果 v1.1' : '基础效果',
      group: 'motion',
      kind: 'page',
      summary: '基础说明',
      frames: 2,
      shotDir: 'effects/001_base',
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      skill: { spec: 'effects/001_base/spec.json', recipe: 'effects/001_base/recipe.md' },
    }],
  }
}

function writeBase(root, options) {
  writeJson(path.join(root, 'effect-catalog.json'), options.catalog)
  writeFile(path.join(root, 'SKILL.md'), '# 基础技能 ' + options.version + '\n')
  writeFile(path.join(root, 'index.md'), '# 基础目录 ' + options.version + '\n')
  writeFile(path.join(root, 'tools', 'check.py'), 'BASE_TOOL = ' + options.version + '\n')
  writeFile(path.join(root, 'effects', '001_base', 'spec.json'), JSON.stringify({ version: options.version }) + '\n')
  writeFile(path.join(root, 'effects', '001_base', 'recipe.md'), '# base ' + options.version + '\n')
  for (const extra of options.extraEffects || []) {
    writeFile(path.join(root, 'effects', extra.folder, 'spec.json'), JSON.stringify({ name: extra.id }) + '\n')
    writeFile(path.join(root, 'effects', extra.folder, 'recipe.md'), '# ' + extra.id + '\n')
  }
  if (options.migrateCatalogVersion) {
    const catalogFile = path.join(root, 'effect-catalog.json')
    const raw = JSON.parse(fs.readFileSync(catalogFile, 'utf8'))
    raw.catalogVersion = options.migrateCatalogVersion
    writeJson(catalogFile, raw)
  }
  if (options.readOnly !== false) markReadOnly(root)
}

function makeSuite(tmp, name, options) {
  const suiteDir = path.join(tmp, 'suites', name, 'dsh-ppt-suite-' + options.version)
  fs.mkdirSync(suiteDir, { recursive: true })
  const libraryParent = path.join(tmp, 'build', name, 'library')
  const libraryRoot = path.join(libraryParent, 'ppt-effects')
  writeBase(libraryRoot, options)
  const libraryZip = path.join(suiteDir, 'ppt-effects-library-full-' + options.version + '.zip')
  zipFolder(libraryRoot, libraryZip)

  const previewsParent = path.join(tmp, 'build', name, 'previews')
  const previewsRoot = path.join(previewsParent, 'free', 'previews')
  for (const file of options.previews || []) {
    writeFile(path.join(previewsRoot, ...file.path.split('/')), file.text)
  }
  const previewsZip = path.join(suiteDir, 'ppt-effects-previews-' + options.version + '.zip')
  zipFolder(path.join(previewsParent, 'free'), previewsZip)

  const components = [
    { kind: 'library', name: path.basename(libraryZip), version: options.version, sha256: sha256File(libraryZip) },
    { kind: 'previews', name: path.basename(previewsZip), version: options.version, sha256: sha256File(previewsZip) },
  ]
  if (options.workbenchVersion) {
    const workbenchZip = path.join(suiteDir, 'ppt-effects-workbench-' + options.workbenchVersion + '.zip')
    writeFile(path.join(tmp, 'build', name, 'plugin', 'dummy.txt'), 'plugin\n')
    zipFolder(path.join(tmp, 'build', name, 'plugin'), workbenchZip)
    components.push({
      kind: 'workbench',
      name: path.basename(workbenchZip),
      version: options.workbenchVersion,
      sha256: sha256File(workbenchZip),
    })
  }
  writeJson(path.join(suiteDir, 'suite.json'), {
    suiteVersion: options.version,
    platform: 'Windows 10/11 + DSH Desktop + Microsoft PowerPoint',
    components,
  })
  let suiteZip = ''
  if (options.zipSuite) {
    suiteZip = path.join(tmp, 'suites', name, 'suite-' + options.version + '.zip')
    zipFolder(suiteDir, suiteZip)
  }
  return { suiteDir, suiteZip }
}

function userBaseFixture(tmp) {
  const baseRoot = path.join(tmp, 'base')
  const userRoot = path.join(tmp, 'user')
  const effectiveRoot = path.join(tmp, 'effective')
  const workspaceRoot = path.join(tmp, 'workspace')
  writeBase(baseRoot, { version: '1.0.0', catalog: baseCatalog('1.0.0') })
  writeJson(path.join(userRoot, 'effect-catalog.json'), {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: [{
      id: '效果U-TEST',
      name: '用户测试效果',
      group: 'motion',
      kind: 'page',
      summary: '用户效果',
      frames: 1,
      shotDir: 'effects/U_test',
      effectDir: 'effects/U_test',
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      skill: { spec: 'effects/U_test/spec.json', recipe: 'effects/U_test/recipe.md' },
    }],
  })
  writeFile(path.join(userRoot, 'effects', 'U_test', 'spec.json'), '{"name":"user"}\n')
  writeFile(path.join(userRoot, 'effects', 'U_test', 'recipe.md'), '# user recipe\n')
  writeFile(path.join(userRoot, 'effects', 'U_test', 'preview', 'p01.jpg'), 'USER-PREVIEW\n')
  writeFile(path.join(userRoot, '_backups', 'old.txt'), 'backup\n')
  writeFile(path.join(workspaceRoot, 'free', 'previews', 'effects', 'U_test', 'p01.jpg'), 'USER-PREVIEW\n')
  writeFile(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p01.jpg'), 'BASE-PREVIEW-OLD-1\n')
  writeFile(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p02.jpg'), 'BASE-PREVIEW-OLD-2\n')
  buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot })
  return { baseRoot, userRoot, effectiveRoot, workspaceRoot }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-library-update-'))
try {
  const fixture = userBaseFixture(tmp)
  const { baseRoot, userRoot, effectiveRoot, workspaceRoot } = fixture
  const suite = makeSuite(tmp, 'valid', {
    version: '1.1.0',
    catalog: baseCatalog('1.1.0'),
    previews: [
      { path: 'effects/001_base/p01.jpg', text: 'BASE-PREVIEW-NEW-1\n' },
      { path: 'effects/001_base/p02.jpg', text: 'BASE-PREVIEW-NEW-2\n' },
    ],
    workbenchVersion: '9.9.9',
    zipSuite: true,
  })
  const beforeUserCatalog = fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8')
  const beforeUserSpec = fs.readFileSync(path.join(userRoot, 'effects', 'U_test', 'spec.json'), 'utf8')
  const plan = updateLibraryFromSuite({
    baseRoot, userRoot, effectiveRoot, workspaceRoot, suitePath: suite.suiteDir, apply: false,
  })
  check('更新计划不写盘', plan.applied === false
    && plan.fromVersion === '1.0.0' && plan.toVersion === '1.1.0'
    && fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8').includes('"1.0.0"'))

  const applied = updateLibraryFromSuite({
    baseRoot, userRoot, effectiveRoot, workspaceRoot, suitePath: suite.suiteZip, apply: true,
  })
  check('更新基础库版本', applied.applied === true
    && JSON.parse(fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.1.0'
    && fs.readFileSync(path.join(baseRoot, 'tools', 'check.py'), 'utf8').trim() === 'BASE_TOOL = 1.1.0')
  check('更新备份旧基础库', Boolean(applied.backupBase)
    && fs.existsSync(path.join(applied.backupBase, 'effect-catalog.json'))
    && fs.readFileSync(path.join(applied.backupBase, 'tools', 'check.py'), 'utf8').trim() === 'BASE_TOOL = 1.0.0')
  check('新基础库文件只读',
    (fs.statSync(path.join(baseRoot, 'tools', 'check.py')).mode & 0o222) === 0)
  check('用户层未被修改', fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8') === beforeUserCatalog
    && fs.readFileSync(path.join(userRoot, 'effects', 'U_test', 'spec.json'), 'utf8') === beforeUserSpec)
  check('有效库用新基础库重建并保留用户效果', isEffectiveLibrary(effectiveRoot)
    && JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.1.0'
    && fs.existsSync(path.join(effectiveRoot, 'effects', 'U_test', 'recipe.md')))
  check('基础预览被替换并备份旧文件',
    fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p01.jpg'), 'utf8') === 'BASE-PREVIEW-NEW-1\n'
    && fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p02.jpg'), 'utf8') === 'BASE-PREVIEW-NEW-2\n'
    && fs.existsSync(path.join(applied.previewBackupRoot, 'effects', '001_base', 'p01.jpg'))
    && fs.readFileSync(path.join(applied.previewBackupRoot, 'effects', '001_base', 'p01.jpg'), 'utf8') === 'BASE-PREVIEW-OLD-1\n')
  check('用户预览不被覆盖',
    fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', 'U_test', 'p01.jpg'), 'utf8') === 'USER-PREVIEW\n')
  check('更新结果提示插件不在这里更新', applied.warnings.some((warning) => warning.includes('插件')))

  const schemaSuite = makeSuite(tmp, 'schema-mismatch', {
    version: '2.0.0',
    catalog: baseCatalog('2.0.0'),
    migrateCatalogVersion: 2,
    previews: [{ path: 'effects/001_base/p01.jpg', text: 'SCHEMA\n' }],
  })
  let schemaError = ''
  try {
    updateLibraryFromSuite({
      baseRoot, userRoot, effectiveRoot, workspaceRoot, suitePath: schemaSuite.suiteDir, apply: true,
    })
  } catch (error) {
    schemaError = String(error.message || error)
  }
  check('catalogVersion 变化要求迁移并拒绝写入', schemaError.includes('迁移')
    && JSON.parse(fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.1.0'
    && fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p01.jpg'), 'utf8') === 'BASE-PREVIEW-NEW-1\n', schemaError)

  const rollbackSuite = makeSuite(tmp, 'rollback', {
    version: '1.2.0',
    catalog: baseCatalog('1.2.0', [
      ...baseCatalog('1.2.0').effects,
      {
        id: '效果U-TEST',
        name: '冲突用户效果',
        group: 'motion',
        kind: 'page',
        summary: '与用户效果 ID 冲突',
        frames: 1,
        shotDir: 'effects/U_test_conflict',
        status: { library: 'ready', skill: 'ready', workbench: 'pending' },
        skill: { spec: 'effects/U_test_conflict/spec.json', recipe: 'effects/U_test_conflict/recipe.md' },
      },
    ]),
    extraEffects: [{ id: '效果U-TEST', folder: 'U_test_conflict' }],
    previews: [{ path: 'effects/001_base/p01.jpg', text: 'ROLLBACK-PREVIEW\n' }],
  })
  let rollbackError = ''
  try {
    updateLibraryFromSuite({
      baseRoot, userRoot, effectiveRoot, workspaceRoot, suitePath: rollbackSuite.suiteDir, apply: true,
    })
  } catch (error) {
    rollbackError = String(error.message || error)
  }
  check('更新失败时恢复旧基础库', rollbackError.includes('重复') || rollbackError.includes('冲突')
    ? JSON.parse(fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.1.0'
    : false, rollbackError)
  check('更新失败时恢复旧基础预览', rollbackError !== ''
    && fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p01.jpg'), 'utf8') === 'BASE-PREVIEW-NEW-1\n'
    && fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', 'U_test', 'p01.jpg'), 'utf8') === 'USER-PREVIEW\n')
  check('更新失败后有效库仍是旧基础版本', isEffectiveLibrary(effectiveRoot)
    && JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.1.0')

  const remoteSuite = makeSuite(tmp, 'remote', {
    version: '1.3.0',
    catalog: baseCatalog('1.3.0'),
    previews: [{ path: 'effects/001_base/p01.jpg', text: 'REMOTE-PREVIEW\n' }],
    zipSuite: true,
  })
  const remoteBytes = fs.readFileSync(remoteSuite.suiteZip)
  const remoteDigest = 'sha256:' + sha256File(remoteSuite.suiteZip)
  const remoteFetch = async (url) => {
    const target = String(url)
    if (target === 'https://api.test/repos/test/repo/releases/latest') {
      return new Response(JSON.stringify({
        tag_name: 'v1.3.0',
        assets: [{
          name: 'dsh-ppt-suite-1.3.0.zip',
          size: remoteBytes.length,
          digest: remoteDigest,
          browser_download_url: 'https://downloads.test/suite-1.3.0.zip',
        }],
      }), { status: 200, headers: { 'content-type': 'application/json' } })
    }
    if (target === 'https://downloads.test/suite-1.3.0.zip') return new Response(remoteBytes, { status: 200 })
    throw new Error('unexpected remote URL: ' + target)
  }
  const remotelyApplied = await applyLatestReleaseUpdate({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    repo: 'test/repo',
    apiBaseUrl: 'https://api.test',
    fetchImpl: remoteFetch,
  })
  check('远程 Release 下载后应用更新',
    remotelyApplied.applied === true
    && remotelyApplied.release.latestVersion === '1.3.0'
    && JSON.parse(fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.3.0'
    && fs.readFileSync(path.join(workspaceRoot, 'free', 'previews', 'effects', '001_base', 'p01.jpg'), 'utf8') === 'REMOTE-PREVIEW\n'
    && JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8')).library.version === '1.3.0'
    && fs.existsSync(path.join(userRoot, 'effects', 'U_test', 'recipe.md')))
} finally {
  removeTree(tmp)
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
