// 插件本体自更新测试：全程伪造 GitHub API，不访问真实网络。
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import {
  applyLatestPluginUpdate,
  checkLatestReleaseUpdate,
} from '../lib/release-update.js'
import {
  getPluginUpdateSupport,
  installPluginArchive,
  readPluginPackage,
} from '../lib/plugin-update.js'

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

function writePlugin(root, version, marker) {
  fs.mkdirSync(root, { recursive: true })
  fs.writeFileSync(path.join(root, 'package.json'), JSON.stringify({
    name: 'dsh-ppt-workbench',
    version,
    private: true,
    main: 'lib/index.js',
  }, null, 2), 'utf8')
  fs.writeFileSync(path.join(root, 'client.js'), `// ${marker}\n`, 'utf8')
  fs.writeFileSync(path.join(root, 'install.ps1'), `# ${marker}\n`, 'utf8')
  fs.writeFileSync(path.join(root, 'verify.ps1'), `# ${marker}\n`, 'utf8')
  fs.writeFileSync(path.join(root, 'cordis.patch.yml'), '<?xml version="1.0"?>\n', 'utf8')
}

function zipFolder(folder, destination) {
  const command = 'Compress-Archive -LiteralPath $env:PPT_TEST_SRC -DestinationPath $env:PPT_TEST_DST -Force'
  const result = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
    env: { ...process.env, PPT_TEST_SRC: folder, PPT_TEST_DST: destination },
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error || result.status !== 0) {
    throw new Error('zip fixture failed: ' + (result.error ? result.error.message : (result.stderr || result.stdout)))
  }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-plugin-update-'))
try {
  // Current release-installed plugin directory.
  const pluginParent = path.join(tmp, 'plugins')
  const currentRoot = path.join(pluginParent, 'ppt-effects-workbench')
  writePlugin(currentRoot, '1.1.1', 'OLD')
  fs.writeFileSync(path.join(currentRoot, 'cordis.patch.yml'), 'SENTINEL-USER-CONFIG\n', 'utf8')
  fs.writeFileSync(path.join(currentRoot, 'extra-user-file.txt'), 'keep me\n', 'utf8')
  const baseRoot = path.join(tmp, 'base')
  fs.mkdirSync(baseRoot, { recursive: true })
  fs.writeFileSync(path.join(baseRoot, 'effect-catalog.json'), JSON.stringify({
    library: { version: '1.1.1' },
  }), 'utf8')

  // New plugin release fixture (top-level folder like the real release zip).
  const newSourceParent = path.join(tmp, 'new-source')
  const newSourceRoot = path.join(newSourceParent, 'ppt-effects-workbench')
  writePlugin(newSourceRoot, '1.1.2', 'NEW')
  const zipPath = path.join(tmp, 'ppt-effects-workbench-1.1.2.zip')
  zipFolder(newSourceRoot, zipPath)
  const zipBytes = fs.readFileSync(zipPath)
  const pluginDigest = 'sha256:' + crypto.createHash('sha256').update(zipBytes).digest('hex')
  const suiteBytes = Buffer.from('fake-suite')
  const suiteDigest = 'sha256:' + crypto.createHash('sha256').update(suiteBytes).digest('hex')
  const apiUrl = 'https://api.test/repos/test/repo/releases/latest'
  const pluginUrl = 'https://downloads.test/ppt-effects-workbench-1.1.2.zip'
  const suiteUrl = 'https://downloads.test/dsh-ppt-suite-1.1.2.zip'
  const releasePayload = {
    tag_name: 'v1.1.2',
    name: 'v1.1.2',
    published_at: '2026-12-21T12:00:00Z',
    html_url: 'https://github.com/test/repo/releases/tag/v1.1.2',
    assets: [
      {
        name: 'dsh-ppt-suite-1.1.2.zip',
        size: suiteBytes.length,
        digest: suiteDigest,
        browser_download_url: suiteUrl,
        url: 'https://api.test/assets/suite',
      },
      {
        name: 'ppt-effects-workbench-1.1.2.zip',
        size: zipBytes.length,
        digest: pluginDigest,
        browser_download_url: pluginUrl,
        url: 'https://api.test/assets/plugin',
      },
    ],
  }
  const calls = []
  const fetchImpl = async (url) => {
    calls.push(String(url))
    if (String(url) === apiUrl) {
      return new Response(JSON.stringify(releasePayload), { status: 200, headers: { 'content-type': 'application/json' } })
    }
    if (String(url) === pluginUrl) return new Response(zipBytes, { status: 200 })
    if (String(url) === suiteUrl) return new Response(suiteBytes, { status: 200 })
    throw new Error('unexpected URL: ' + url)
  }
  const options = {
    baseRoot,
    pluginRoot: currentRoot,
    repo: 'test/repo',
    apiBaseUrl: 'https://api.test',
    fetchImpl,
  }

  const support = getPluginUpdateSupport(currentRoot)
  check('发行包当前插件可自更新', support.supported === true && support.version === '1.1.1')
  const info = await checkLatestReleaseUpdate(options)
  check('在线检查返回插件版本与可更新状态',
    info.pluginUpdateSupported === true
      && info.currentPluginVersion === '1.1.1'
      && info.latestPluginVersion === '1.1.2'
      && info.pluginUpdateAvailable === true
      && info.pluginAsset && info.pluginAsset.name === 'ppt-effects-workbench-1.1.2.zip')
  check('检查插件阶段不下载插件包', !calls.includes(pluginUrl))

  const applied = await applyLatestPluginUpdate(options)
  const installed = readPluginPackage(currentRoot)
  const backupDirs = fs.readdirSync(pluginParent).filter((name) => name.startsWith('ppt-effects-workbench.bak-'))
  check('插件包替换成功并保留备份',
    applied.applied === true
      && applied.fromVersion === '1.1.1'
      && applied.toVersion === '1.1.2'
      && applied.restartRequired === true
      && installed.version === '1.1.2'
      && backupDirs.length === 1
      && readPluginPackage(path.join(pluginParent, backupDirs[0])).version === '1.1.1')
  check('替换后新代码与安装/验证脚本生效',
    fs.readFileSync(path.join(currentRoot, 'client.js'), 'utf8').includes('NEW')
      && fs.readFileSync(path.join(currentRoot, 'install.ps1'), 'utf8').includes('NEW')
      && fs.readFileSync(path.join(currentRoot, 'verify.ps1'), 'utf8').includes('NEW'))
  check('保留用户 cordis.patch.yml 配置',
    fs.readFileSync(path.join(currentRoot, 'cordis.patch.yml'), 'utf8').includes('SENTINEL-USER-CONFIG'))
  check('保留插件目录内未知的旧文件', fs.existsSync(path.join(currentRoot, 'extra-user-file.txt')))

  let latestError = ''
  try {
    await applyLatestPluginUpdate(options)
  } catch (error) {
    latestError = String(error.message || error)
  }
  check('插件已是最新时拒绝重复更新', latestError.includes('插件已是最新'))

  // Refuse source checkouts and @local development package links.
  const gitRoot = path.join(tmp, 'git-plugin', 'ppt-effects-workbench')
  writePlugin(gitRoot, '1.1.1', 'GIT')
  fs.mkdirSync(path.join(gitRoot, '.git'))
  check('Git 源码目录拒绝自更新', getPluginUpdateSupport(gitRoot).supported === false)
  const localRoot = path.join(tmp, 'local-plugin', 'ppt-effects-workbench')
  writePlugin(localRoot, '1.1.1', 'LOCAL')
  const localPkgFile = path.join(localRoot, 'package.json')
  const localPkg = JSON.parse(fs.readFileSync(localPkgFile, 'utf8'))
  localPkg.name = '@local/ppt-effects-workbench'
  fs.writeFileSync(localPkgFile, JSON.stringify(localPkg), 'utf8')
  check('@local 开发链接拒绝自更新', getPluginUpdateSupport(localRoot).supported === false)

  // Digest mismatch must not replace the installed plugin.
  const badRoot = path.join(tmp, 'bad-plugin', 'ppt-effects-workbench')
  writePlugin(badRoot, '1.1.1', 'BAD')
  const badPayload = {
    ...releasePayload,
    assets: releasePayload.assets.map((asset) => asset.name.startsWith('ppt-effects-workbench-')
      ? { ...asset, digest: 'sha256:' + '0'.repeat(64) }
      : asset),
  }
  let badError = ''
  try {
    await applyLatestPluginUpdate({
      ...options,
      pluginRoot: badRoot,
      fetchImpl: async (url) => {
        if (String(url) === apiUrl) {
          return new Response(JSON.stringify(badPayload), { status: 200, headers: { 'content-type': 'application/json' } })
        }
        if (String(url) === pluginUrl) return new Response(zipBytes, { status: 200 })
        throw new Error('unexpected URL: ' + url)
      },
    })
  } catch (error) {
    badError = String(error.message || error)
  }
  check('插件包摘要不匹配时拒绝且不覆盖',
    badError.includes('sha256') && readPluginPackage(badRoot).version === '1.1.1'
      && fs.readdirSync(path.dirname(badRoot)).filter((name) => name.includes('.bak-')).length === 0)

  let badArchiveError = ''
  try {
    installPluginArchive({ archivePath: zipPath, pluginRoot: badRoot, expectedVersion: '9.9.9' })
  } catch (error) {
    badArchiveError = String(error.message || error)
  }
  check('压缩包版本与 Release 不一致时拒绝', badArchiveError.includes('版本不一致')
    && readPluginPackage(badRoot).version === '1.1.1')
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
