// GitHub Release 检查/下载测试：全程使用伪造 fetch，不访问真实网络。
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {
  applyLatestReleaseUpdate,
  checkLatestReleaseUpdate,
  downloadReleaseAsset,
} from '../lib/release-update.js'

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-release-update-'))
try {
  const baseRoot = path.join(tmp, 'base')
  fs.mkdirSync(baseRoot, { recursive: true })
  fs.writeFileSync(path.join(baseRoot, 'effect-catalog.json'), JSON.stringify({
    library: { version: '1.0.0' },
  }), 'utf8')
  const bytes = Buffer.from('fake-suite-asset-bytes')
  const digest = 'sha256:' + crypto.createHash('sha256').update(bytes).digest('hex')
  const apiReleaseUrl = 'https://api.test/repos/test/repo/releases/latest'
  const downloadUrl = 'https://downloads.test/suite.zip'
  const releasePayload = {
    tag_name: 'v1.1.0',
    name: 'v1.1.0',
    published_at: '2026-12-20T14:00:00Z',
    html_url: 'https://github.com/test/repo/releases/tag/v1.1.0',
    assets: [
      {
        name: 'dsh-ppt-suite-1.1.0.zip',
        size: bytes.length,
        digest,
        browser_download_url: downloadUrl,
      },
      {
        name: 'ppt-effects-workbench-1.1.0.zip',
        size: 1,
        browser_download_url: 'https://downloads.test/workbench.zip',
      },
    ],
  }
  const calls = []
  const fetchImpl = async (url) => {
    calls.push(String(url))
    if (String(url) === apiReleaseUrl) {
      return new Response(JSON.stringify(releasePayload), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
    }
    if (String(url) === downloadUrl) return new Response(bytes, { status: 200 })
    throw new Error('unexpected URL: ' + url)
  }
  const info = await checkLatestReleaseUpdate({
    baseRoot,
    repo: 'test/repo',
    apiBaseUrl: 'https://api.test',
    fetchImpl,
  })
  check('读取 GitHub Release 元数据', info.latestVersion === '1.1.0'
    && info.currentVersion === '1.0.0'
    && info.updateAvailable === true
    && info.suiteAsset.name === 'dsh-ppt-suite-1.1.0.zip'
    && info.workbenchVersion === '1.1.0'
    && calls.length === 1)
  check('检查阶段不下载套件', !calls.includes(downloadUrl))

  const upToDate = await checkLatestReleaseUpdate({
    baseRoot,
    currentVersion: '1.1.0',
    repo: 'test/repo',
    apiBaseUrl: 'https://api.test',
    fetchImpl,
  })
  check('同版本判定为已是最新', upToDate.updateAvailable === false)

  const destination = path.join(tmp, 'downloaded', 'suite.zip')
  const downloaded = await downloadReleaseAsset(info.suiteAsset, destination, { fetchImpl })
  check('下载释放资产并校验摘要', fs.existsSync(destination)
    && fs.readFileSync(destination).equals(bytes)
    && downloaded.sha256 === digest.replace(/^sha256:/, '')
    && calls.filter((url) => url === downloadUrl).length === 1)

  const beforeRefusal = calls.length
  let refusal = ''
  try {
    await applyLatestReleaseUpdate({
      baseRoot,
      userRoot: path.join(tmp, 'user'),
      effectiveRoot: path.join(tmp, 'effective'),
      workspaceRoot: path.join(tmp, 'workspace'),
      currentVersion: '1.1.0',
      repo: 'test/repo',
      apiBaseUrl: 'https://api.test',
      fetchImpl,
    })
  } catch (error) {
    refusal = String(error.message || error)
  }
  check('已是最新时不重复下载', refusal.includes('已是最新')
    && calls.slice(beforeRefusal).filter((url) => url === downloadUrl).length === 0)

  let digestError = ''
  const badDestination = path.join(tmp, 'bad', 'suite.zip')
  try {
    await downloadReleaseAsset({ ...info.suiteAsset, digest: 'sha256:' + '0'.repeat(64) }, badDestination, { fetchImpl })
  } catch (error) {
    digestError = String(error.message || error)
  }
  check('下载摘要不匹配时拒绝并清理', digestError.includes('sha256')
    && !fs.existsSync(badDestination))

  let missingError = ''
  try {
    await checkLatestReleaseUpdate({
      baseRoot,
      repo: 'test/repo',
      apiBaseUrl: 'https://api.test',
      fetchImpl: async () => new Response(JSON.stringify({
        tag_name: 'v1.2.0',
        assets: [{ name: 'other.zip' }],
      }), { status: 200 }),
    })
  } catch (error) {
    missingError = String(error.message || error)
  }
  check('Release 缺少套件资产时拒绝', missingError.includes('suite'))
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
