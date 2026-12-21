// 安装器自更新测试：本地假 Release + 假套件，不访问真实网络。
// 用法：node tools/test_install_self_update.mjs
import crypto from 'node:crypto'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { spawn, spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const INSTALLER_SOURCE = path.join(ROOT, 'install.ps1')
const POWERSHELL = process.env.PPT_TEST_POWERSHELL || 'powershell.exe'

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

function sha256File(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}

function zipFolder(sourceFolder, zipFile) {
  fs.mkdirSync(path.dirname(zipFile), { recursive: true })
  fs.rmSync(zipFile, { force: true })
  const command = 'Compress-Archive -LiteralPath $env:PPT_ZIP_SOURCE -DestinationPath $env:PPT_ZIP_TARGET -Force'
  const result = spawnSync(POWERSHELL, ['-NoProfile', '-NonInteractive', '-Command', command], {
    env: { ...process.env, PPT_ZIP_SOURCE: sourceFolder, PPT_ZIP_TARGET: zipFile },
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error || result.status !== 0) {
    throw new Error('测试夹具压缩失败：' + (result.error && result.error.message ? result.error.message : String(result.stderr || result.stdout)))
  }
}

function argValue(args, name) {
  const index = args.indexOf(name)
  return index >= 0 && index + 1 < args.length ? args[index + 1] : null
}

function makeSuiteZip(tmp, version) {
  const suiteRoot = path.join(tmp, 'build', `dsh-ppt-suite-${version}`)
  writeJson(path.join(suiteRoot, 'suite.json'), {
    suiteVersion: version,
    platform: 'test',
    installer: 'install.ps1',
    components: [],
  })
  writeFile(path.join(suiteRoot, 'install.ps1'), [
    '$log = $env:PPT_TEST_CHILD_LOG',
    '$suite = Get-Content -LiteralPath (Join-Path (Get-Location) "suite.json") -Raw | ConvertFrom-Json',
    '$payload = [ordered]@{',
    '  args = @($args)',
    '  cwd = (Get-Location).Path',
    '  suiteJson = (Test-Path -LiteralPath (Join-Path (Get-Location) "suite.json"))',
    '  suiteVersion = [string]$suite.suiteVersion',
    '  noSelfUpdate = (@($args) -contains "-NoSelfUpdate")',
    '}',
    'New-Item -ItemType Directory -Force -Path (Split-Path -Parent $log) | Out-Null',
    '[IO.File]::WriteAllText($log, ($payload | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))',
    'exit ([int]$env:PPT_TEST_CHILD_EXIT)',
    '',
  ].join('\n'))
  const zipFile = path.join(tmp, 'zips', `dsh-ppt-suite-${version}.zip`)
  zipFolder(suiteRoot, zipFile)
  return zipFile
}

function makeInstallerFixture(tmp, name, options = {}) {
  const dir = path.join(tmp, 'installers', name)
  fs.mkdirSync(dir, { recursive: true })
  fs.copyFileSync(INSTALLER_SOURCE, path.join(dir, 'install.ps1'))
  if (options.suiteVersion) writeJson(path.join(dir, 'suite.json'), { suiteVersion: options.suiteVersion })
  if (options.packageVersion) writeJson(path.join(dir, 'package.json'), { name: 'test-fixture', version: options.packageVersion })
  return dir
}

function runInstaller(fixtureDir, args, env) {
  return new Promise((resolve, reject) => {
    const child = spawn(
      POWERSHELL,
      ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', path.join(fixtureDir, 'install.ps1'), ...args],
      { env: { ...process.env, ...env }, windowsHide: true },
    )
    let stdout = ''
    let stderr = ''
    child.stdout.on('data', (chunk) => { stdout += chunk })
    child.stderr.on('data', (chunk) => { stderr += chunk })
    child.on('error', reject)
    child.on('close', (status) => resolve({ status, stdout, stderr, output: stdout + stderr }))
  })
}

function childLogOf(file) {
  if (!fs.existsSync(file)) return null
  return JSON.parse(fs.readFileSync(file, 'utf8'))
}

async function unusedPort() {
  const server = http.createServer()
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const port = server.address().port
  await new Promise((resolve) => server.close(resolve))
  return port
}

const state = {
  port: 0,
  apiStatus: 200,
  downloadStatus: 200,
  release: null,
  apiRequests: 0,
  downloadRequests: [],
}

function resetServer(options = {}) {
  state.apiStatus = options.apiStatus || 200
  state.downloadStatus = options.downloadStatus || 200
  state.release = options.release || null
  state.apiRequests = 0
  state.downloadRequests = []
}

function releaseJson() {
  const release = state.release
  if (!release) return null
  const base = `http://127.0.0.1:${state.port}`
  return {
    tag_name: release.tagName,
    name: release.name || release.tagName,
    html_url: base + '/release/' + release.tagName,
    assets: (release.assets || []).map((asset) => {
      const out = {
        name: asset.name,
        browser_download_url: base + '/download/' + encodeURIComponent(asset.name),
      }
      const size = asset.size !== undefined ? asset.size : (asset.zip ? fs.statSync(asset.zip).size : undefined)
      if (size !== undefined) out.size = size
      const digest = asset.digest !== undefined
        ? asset.digest
        : (asset.zip ? 'sha256:' + sha256File(asset.zip) : undefined)
      if (digest) out.digest = digest
      return out
    }),
  }
}

const server = http.createServer((request, response) => {
  const url = request.url || ''
  if (url === '/repos/test/repo/releases/latest') {
    state.apiRequests += 1
    if (state.apiStatus !== 200) {
      response.writeHead(state.apiStatus, { 'content-type': 'application/json' })
      response.end('{}')
      return
    }
    const release = releaseJson()
    if (!release) {
      response.writeHead(404, { 'content-type': 'application/json' })
      response.end('{}')
      return
    }
    response.writeHead(200, { 'content-type': 'application/json' })
    response.end(JSON.stringify(release))
    return
  }
  if (url.startsWith('/download/')) {
    const name = decodeURIComponent(url.slice('/download/'.length))
    state.downloadRequests.push(name)
    if (state.downloadStatus !== 200) {
      response.writeHead(state.downloadStatus)
      response.end('error')
      return
    }
    const asset = state.release && state.release.assets
      ? state.release.assets.find((item) => item.name === name)
      : null
    if (!asset || !asset.zip || !fs.existsSync(asset.zip)) {
      response.writeHead(404)
      response.end('not found')
      return
    }
    response.writeHead(200, { 'content-type': 'application/zip' })
    response.end(fs.readFileSync(asset.zip))
    return
  }
  response.writeHead(404, { 'content-type': 'text/plain' })
  response.end('not found')
})

await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
state.port = server.address().port
const apiBase = `http://127.0.0.1:${state.port}`

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-installer-self-update-'))
let failedEarly = null
try {
  const suite120 = makeSuiteZip(tmp, '1.2.0')
  const suite130 = makeSuiteZip(tmp, '1.3.0')

  const run = (fixtureDir, args, logFile, extraEnv = {}) => runInstaller(
    fixtureDir,
    args,
    {
      PPT_EFFECTS_INSTALLER_API_BASE: apiBase,
      PPT_EFFECTS_UPDATE_REPO: 'test/repo',
      PPT_TEST_CHILD_LOG: logFile,
      PPT_TEST_CHILD_EXIT: '0',
      ...extraEnv,
    },
  )

  // 1. 新版套件：转发参数、-NoSelfUpdate、工作目录、退出码
  {
    const fixture = makeInstallerFixture(tmp, 'forward', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'forward', 'child.json')
    const workspace = path.join(tmp, 'forward', 'workspace')
    const dshHome = path.join(tmp, 'forward', 'dsh')
    const library = path.join(tmp, 'forward', 'library')
    const baseLibrary = path.join(tmp, 'forward', 'base')
    const userLibrary = path.join(tmp, 'forward', 'user')
    const nodeExe = path.join(tmp, 'forward', 'node.exe')
    const pluginZip = path.join(tmp, 'forward', 'plugin.zip')
    const libraryZip = path.join(tmp, 'forward', 'library.zip')
    const previewsZip = path.join(tmp, 'forward', 'previews.zip')
    const skillZip = path.join(tmp, 'forward', 'skill.zip')
    resetServer({ release: { tagName: 'v1.2.0', assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120 }] } })
    const result = await run(fixture, [
      '-SelfUpdateOnly',
      '-Workspace', workspace,
      '-DshHome', dshHome,
      '-UseLayers',
      '-SkipDeps',
      '-SkipHealth',
      '-Profile', 'custom-profile',
      '-Library', library,
      '-BaseLibrary', baseLibrary,
      '-UserLibrary', userLibrary,
      '-Python', 'python-test',
      '-NodeExe', nodeExe,
      '-PluginZip', pluginZip,
      '-LibraryZip', libraryZip,
      '-PreviewsZip', previewsZip,
      '-SkillZip', skillZip,
      '-SkipPreviews',
      '-AllowMissingSkill',
      '-UpdateSkill',
    ], logFile, { PPT_TEST_CHILD_EXIT: '7' })
    const child = childLogOf(logFile)
    const args = child ? child.args : []
    check('新版套件下载并调用子安装器', Boolean(child) && state.downloadRequests.includes('dsh-ppt-suite-1.2.0.zip'),
      result.output.trim().split(/\r?\n/).slice(-3).join(' | '))
    check('转发路径参数', argValue(args, '-Workspace') === workspace
      && argValue(args, '-DshHome') === dshHome
      && argValue(args, '-Library') === library
      && argValue(args, '-BaseLibrary') === baseLibrary
      && argValue(args, '-UserLibrary') === userLibrary
      && argValue(args, '-Python') === 'python-test'
      && argValue(args, '-NodeExe') === nodeExe
      && argValue(args, '-Profile') === 'custom-profile')
    check('转发开关参数', ['-UseLayers', '-SkipDeps', '-SkipHealth', '-SkipPreviews', '-AllowMissingSkill', '-UpdateSkill']
      .every((name) => args.includes(name)))
    check('子安装器带 -NoSelfUpdate 且不带测试开关', args.includes('-NoSelfUpdate') && !args.includes('-SelfUpdateOnly'))
    check('丢弃本地 zip 参数', ['-PluginZip', '-LibraryZip', '-PreviewsZip', '-SkillZip']
      .every((name) => !args.includes(name)))
    check('子安装器工作目录为解压后的套件目录',
      Boolean(child) && path.basename(child.cwd) === 'dsh-ppt-suite-1.2.0'
      && child.suiteJson === true && child.suiteVersion === '1.2.0')
    check('子安装器退出码传回父进程', result.status === 7, `status=${result.status}`)
    check('临时套件目录被清理', Boolean(child) && !fs.existsSync(child.cwd))
  }

  // 2. 没有更新版：不执行子安装器；suite.json 优先于 package.json
  {
    const fixture = makeInstallerFixture(tmp, 'no-newer', { suiteVersion: '1.1.2', packageVersion: '0.0.1' })
    const logFile = path.join(tmp, 'logs', 'no-newer', 'child.json')
    resetServer({
      release: {
        tagName: 'v1.1.1',
        assets: [{ name: 'dsh-ppt-suite-1.1.1.zip', size: 10, digest: 'sha256:' + 'a'.repeat(64) }],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('没有更新版时不执行子安装器', result.status === 0 && !fs.existsSync(logFile)
      && state.apiRequests === 1 && state.downloadRequests.length === 0,
      `status=${result.status} api=${state.apiRequests}`)
    check('当前版本优先取 suite.json', result.status === 0
      && result.output.includes('1.1.2') && result.output.includes('1.1.1')
      && !result.output.includes('0.0.1'),
      result.output.trim().split(/\r?\n/).slice(-1).join(''))
  }

  // 3. package.json 兜底判断当前版本
  {
    const fixture = makeInstallerFixture(tmp, 'package-version', { packageVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'package-version', 'child.json')
    resetServer({ release: { tagName: 'v1.2.0', assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120 }] } })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('没有 suite.json 时用 package.json 判断版本', result.status === 0 && Boolean(childLogOf(logFile)),
      `status=${result.status}`)
  }

  // 4. -NoSelfUpdate 完全绕过在线检查
  {
    const fixture = makeInstallerFixture(tmp, 'no-self-update', { suiteVersion: '1.0.0' })
    const logFile = path.join(tmp, 'logs', 'no-self-update', 'child.json')
    resetServer({ release: { tagName: 'v1.2.0', assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120 }] } })
    const result = await run(fixture, ['-SelfUpdateOnly', '-NoSelfUpdate'], logFile)
    check('-NoSelfUpdate 绕过在线检查', result.status === 0 && state.apiRequests === 0
      && !fs.existsSync(logFile) && result.output.includes('-NoSelfUpdate'),
      `status=${result.status} api=${state.apiRequests}`)
  }

  // 5. 摘要不匹配必须中止，不执行下载的代码
  {
    const fixture = makeInstallerFixture(tmp, 'bad-hash', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'bad-hash', 'child.json')
    resetServer({
      release: {
        tagName: 'v1.2.0',
        assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120, digest: 'sha256:' + '0'.repeat(64) }],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('sha256 不匹配时中止', result.status !== 0 && !fs.existsSync(logFile)
      && result.output.includes('sha256') && result.output.includes('dsh-ppt-suite-1.2.0.zip'),
      `status=${result.status}`)
  }

  // 6. 大小不匹配也必须中止
  {
    const fixture = makeInstallerFixture(tmp, 'bad-size', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'bad-size', 'child.json')
    const actualSize = fs.statSync(suite120).size
    resetServer({
      release: {
        tagName: 'v1.2.0',
        assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120, size: actualSize + 1 }],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('下载大小不匹配时中止', result.status !== 0 && !fs.existsSync(logFile)
      && result.output.includes(String(actualSize + 1))
      && result.output.includes('dsh-ppt-suite-1.2.0.zip'), `status=${result.status}`)
  }

  // 6b. 缺少摘要必须中止，不能因只有大小校验就执行下载脚本
  {
    const fixture = makeInstallerFixture(tmp, 'no-digest', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'no-digest', 'child.json')
    resetServer({
      release: {
        tagName: 'v1.2.0',
        assets: [{ name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120, digest: '' }],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('缺少 sha256 摘要时中止', result.status !== 0 && !fs.existsSync(logFile)
      && result.output.includes('sha256') && result.output.includes('dsh-ppt-suite-1.2.0.zip'),
      `status=${result.status}`)
  }

  // 7. 网络失败回退到本地安装器
  {
    const fixture = makeInstallerFixture(tmp, 'network', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'network', 'child.json')
    const closedPort = await unusedPort()
    const result = await runInstaller(fixture, ['-SelfUpdateOnly'], {
      PPT_EFFECTS_INSTALLER_API_BASE: `http://127.0.0.1:${closedPort}`,
      PPT_EFFECTS_UPDATE_REPO: 'test/repo',
      PPT_TEST_CHILD_LOG: logFile,
      PPT_TEST_CHILD_EXIT: '0',
    })
    check('检查失败时告警并回退本地', result.status === 0 && !fs.existsSync(logFile)
      && result.output.includes('GitHub') && result.output.includes('Release'),
      `status=${result.status}`)
  }

  // 8. 没有 suite 资产时告警并回退
  {
    const fixture = makeInstallerFixture(tmp, 'no-suite-asset', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'no-suite-asset', 'child.json')
    resetServer({
      release: {
        tagName: 'v9.9.9',
        assets: [{ name: 'ppt-effects-workbench-9.9.9.zip', size: 10, digest: 'sha256:' + 'b'.repeat(64) }],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    check('无 suite 资产时告警并回退本地', result.status === 0 && !fs.existsSync(logFile)
      && result.output.includes('dsh-ppt-suite') && state.downloadRequests.length === 0,
      `status=${result.status}`)
  }

  // 9. 优先匹配 tag 版本，而不是最高的 suite 资产
  {
    const fixture = makeInstallerFixture(tmp, 'tag-match', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'tag-match', 'child.json')
    resetServer({
      release: {
        tagName: 'v1.2.0',
        assets: [
          { name: 'dsh-ppt-suite-1.3.0.zip', zip: suite130 },
          { name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120 },
        ],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    const child = childLogOf(logFile)
    check('优先选择与 tag 匹配的 suite 资产', result.status === 0
      && state.downloadRequests.length === 1
      && state.downloadRequests[0] === 'dsh-ppt-suite-1.2.0.zip'
      && Boolean(child) && child.suiteVersion === '1.2.0',
      `downloads=${state.downloadRequests.join(',')}`)
  }

  // 10. tag 不匹配时取最高的 suite 资产
  {
    const fixture = makeInstallerFixture(tmp, 'highest-asset', { suiteVersion: '1.1.0' })
    const logFile = path.join(tmp, 'logs', 'highest-asset', 'child.json')
    resetServer({
      release: {
        tagName: 'v9.0.0',
        assets: [
          { name: 'dsh-ppt-suite-1.2.0.zip', zip: suite120 },
          { name: 'dsh-ppt-suite-1.3.0.zip', zip: suite130 },
        ],
      },
    })
    const result = await run(fixture, ['-SelfUpdateOnly'], logFile)
    const child = childLogOf(logFile)
    check('tag 不匹配时取最高套件资产', result.status === 0
      && state.downloadRequests.length === 1
      && state.downloadRequests[0] === 'dsh-ppt-suite-1.3.0.zip'
      && Boolean(child) && child.suiteVersion === '1.3.0',
      `downloads=${state.downloadRequests.join(',')}`)
  }
} catch (error) {
  failedEarly = error
} finally {
  try { removeTree(tmp) } catch (_error) { /* ignore */ }
  await new Promise((resolve) => server.close(resolve))
}

if (failedEarly) {
  console.error(failedEarly && failedEarly.stack ? failedEarly.stack : String(failedEarly))
}
const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length || failedEarly ? 1 : 0
