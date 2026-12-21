import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { Readable, Transform } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { EFFECT_CATALOG_FILENAME } from './effect-catalog.js'
import { compareVersions, updateLibraryFromSuite } from './library-update.js'
import { getPluginUpdateSupport, installPluginArchive, PluginUpdateError } from './plugin-update.js'

export const DEFAULT_UPDATE_REPO = process.env.PPT_EFFECTS_UPDATE_REPO || 'HY-hue113/ppt-effects-workbench'

export class ReleaseUpdateError extends Error {
  constructor(message) {
    super(message)
    this.name = 'ReleaseUpdateError'
  }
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

function readCurrentBaseVersion(baseRoot) {
  const file = path.join(String(baseRoot || ''), EFFECT_CATALOG_FILENAME)
  if (!fs.existsSync(file)) throw new ReleaseUpdateError('找不到基础库目录（effect-catalog.json）：' + file)
  let value
  try {
    value = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (error) {
    throw new ReleaseUpdateError('基础库目录无效：' + file)
  }
  return String(value && value.library && value.library.version ? value.library.version : '')
}

function normalizeGithubToken(value) {
  const token = String(value || '').trim()
  if (!token) return ''
  if (/[\r\n]/.test(token) || /\s/.test(token)) {
    throw new ReleaseUpdateError('GitHub token 格式无效：不能包含空白或换行')
  }
  return token
}

function requestHeaders(accept, token) {
  const headers = {
    'user-agent': 'ppt-effects-workbench-updater',
    accept,
  }
  if (token) headers.authorization = 'Bearer ' + token
  return headers
}

function timeoutSignal(ms) {
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function') {
    return AbortSignal.timeout(ms)
  }
  return undefined
}

function resolveFetch(options) {
  const fetchImpl = options && options.fetchImpl ? options.fetchImpl : globalThis.fetch
  if (typeof fetchImpl !== 'function') throw new ReleaseUpdateError('当前运行时没有 fetch，无法检查远程更新')
  return fetchImpl
}

function suiteAssetOf(release) {
  const assets = Array.isArray(release && release.assets) ? release.assets : []
  const tagVersion = String(release && release.tag_name ? release.tag_name : '').replace(/^v/i, '')
  const candidates = assets
    .map((asset) => {
      const name = String(asset && asset.name ? asset.name : '')
      const match = name.match(/^dsh-ppt-suite-(\d+\.\d+\.\d+)\.zip$/i)
      return match ? { asset, version: match[1], name } : null
    })
    .filter(Boolean)
    .sort((left, right) => (compareVersions(right.version, left.version) ?? 0))
  if (!candidates.length) throw new ReleaseUpdateError('最新 Release 没有 dsh-ppt-suite-<版本>.zip 资产')
  const selected = candidates.find((item) => item.version === tagVersion) || candidates[0]
  const downloadUrl = String(selected.asset.browser_download_url || selected.asset.url || '')
  if (!downloadUrl) throw new ReleaseUpdateError('套件资产缺少下载地址：' + selected.name)
  return {
    name: selected.name,
    version: selected.version,
    size: Number(selected.asset.size || 0),
    digest: String(selected.asset.digest || ''),
    downloadUrl,
    apiUrl: String(selected.asset.url || ''),
  }
}

function pluginAssetOf(release) {
  const assets = Array.isArray(release && release.assets) ? release.assets : []
  for (const asset of assets) {
    const name = String(asset && asset.name ? asset.name : '')
    const match = name.match(/^ppt-effects-workbench-(\d+\.\d+\.\d+)\.zip$/i)
    if (match) {
      return {
        name,
        version: match[1],
        size: Number(asset.size || 0),
        digest: String(asset.digest || ''),
        downloadUrl: String(asset.browser_download_url || asset.url || ''),
        apiUrl: String(asset.url || ''),
      }
    }
  }
  return null
}

export async function checkLatestReleaseUpdate(options = {}) {
  const repo = String(options.repo || DEFAULT_UPDATE_REPO).trim()
  const fetchImpl = resolveFetch(options)
  const apiBase = String(options.apiBaseUrl || 'https://api.github.com').replace(/\/+$/, '')
  const githubToken = normalizeGithubToken(options.githubToken)
  const currentVersion = options.currentVersion !== undefined
    ? String(options.currentVersion || '')
    : readCurrentBaseVersion(options.baseRoot)
  const releaseUrl = apiBase + '/repos/' + repo + '/releases/latest'
  let response
  try {
    response = await fetchImpl(releaseUrl, {
      headers: requestHeaders('application/vnd.github+json', githubToken),
      signal: timeoutSignal(options.metadataTimeoutMs || 20000),
    })
  } catch (error) {
    throw new ReleaseUpdateError('检查 GitHub 最新 Release 失败：' + (error && error.message ? error.message : String(error)))
  }
  if (!response.ok) {
    const detail = String(await response.text().catch(() => '')).trim()
    if (response.status === 404) {
      throw new ReleaseUpdateError((githubToken
        ? '仓库或 Release 不可访问（请检查 GitHub token 权限，或 Release 尚未发布）：'
        : '仓库或 Release 不可访问（private 仓库或尚未发布公开 Release）：') + repo)
    }
    if (githubToken && (response.status === 401 || response.status === 403)) {
      throw new ReleaseUpdateError('GitHub token 无权限或已失效（HTTP ' + response.status + '）；未写入任何内容')
    }
    throw new ReleaseUpdateError('检查 GitHub 最新 Release 失败（HTTP ' + response.status + '）'
      + (detail ? '：' + detail.slice(0, 300) : ''))
  }
  let release
  try {
    release = await response.json()
  } catch (_error) {
    throw new ReleaseUpdateError('GitHub Release 响应不是有效 JSON')
  }
  const suiteAsset = suiteAssetOf(release)
  const workbenchAsset = pluginAssetOf(release)
  const compare = compareVersions(suiteAsset.version, currentVersion)
  const pluginSupport = options.pluginRoot
    ? getPluginUpdateSupport(options.pluginRoot)
    : {
        supported: false,
        reason: '未提供当前插件目录，无法检查插件更新',
        pluginRoot: '',
        packageName: '',
        version: '',
      }
  const currentPluginVersion = pluginSupport.version || ''
  const latestPluginVersion = workbenchAsset ? workbenchAsset.version : ''
  const pluginUpdateAvailable = Boolean(
    pluginSupport.supported
      && workbenchAsset
      && currentPluginVersion
      && compareVersions(latestPluginVersion, currentPluginVersion) > 0
  )
  return {
    repo,
    tagName: String(release.tag_name || ''),
    releaseName: String(release.name || ''),
    releaseUrl: String(release.html_url || ''),
    publishedAt: String(release.published_at || ''),
    currentVersion,
    latestVersion: suiteAsset.version,
    updateAvailable: compare === null ? true : compare > 0,
    suiteAsset,
    workbenchVersion: workbenchAsset ? workbenchAsset.version : '',
    pluginAsset: workbenchAsset,
    currentPluginVersion,
    latestPluginVersion,
    pluginUpdateAvailable,
    pluginUpdateSupported: pluginSupport.supported,
    pluginUpdateUnsupportedReason: pluginSupport.supported ? '' : pluginSupport.reason,
  }
}

export async function downloadReleaseAsset(suiteAsset, destination, options = {}) {
  if (!suiteAsset || !suiteAsset.downloadUrl) throw new ReleaseUpdateError('缺少套件下载地址')
  const fetchImpl = resolveFetch(options)
  const githubToken = normalizeGithubToken(options.githubToken)
  const fetchUrl = githubToken && suiteAsset.apiUrl ? suiteAsset.apiUrl : suiteAsset.downloadUrl
  let response
  try {
    response = await fetchImpl(fetchUrl, {
      headers: requestHeaders('application/octet-stream', githubToken),
      signal: timeoutSignal(options.downloadTimeoutMs || 900000),
    })
  } catch (error) {
    throw new ReleaseUpdateError('下载套件失败：' + (error && error.message ? error.message : String(error)))
  }
  if (!response.ok) {
    const hint = githubToken && (response.status === 401 || response.status === 403 || response.status === 404)
      ? '；请检查 GitHub token 权限'
      : ''
    throw new ReleaseUpdateError('下载套件失败（HTTP ' + response.status + hint + '）：' + suiteAsset.name)
  }
  fs.mkdirSync(path.dirname(destination), { recursive: true })
  const hash = crypto.createHash('sha256')
  try {
    if (response.body) {
      const hasher = new Transform({
        transform(chunk, _encoding, callback) {
          hash.update(chunk)
          callback(null, chunk)
        },
      })
      await pipeline(Readable.fromWeb(response.body), hasher, fs.createWriteStream(destination))
    } else {
      const buffer = Buffer.from(await response.arrayBuffer())
      hash.update(buffer)
      fs.writeFileSync(destination, buffer)
    }
  } catch (error) {
    try { fs.rmSync(destination, { force: true }) } catch (_ignore) { /* ignore */ }
    throw new ReleaseUpdateError('写入套件失败：' + (error && error.message ? error.message : String(error)))
  }
  const sha256 = hash.digest('hex')
  if (suiteAsset.digest) {
    const expected = String(suiteAsset.digest).replace(/^sha256:/i, '').toLowerCase()
    if (expected && expected !== sha256) {
      try { fs.rmSync(destination, { force: true }) } catch (_ignore) { /* ignore */ }
      throw new ReleaseUpdateError('套件资产校验失败（sha256 不匹配）：' + suiteAsset.name)
    }
  }
  if (suiteAsset.size && fs.statSync(destination).size !== suiteAsset.size) {
    try { fs.rmSync(destination, { force: true }) } catch (_ignore) { /* ignore */ }
    throw new ReleaseUpdateError('套件下载大小不匹配：' + suiteAsset.name)
  }
  return { path: destination, sha256, bytes: fs.statSync(destination).size }
}

export async function applyLatestReleaseUpdate(options = {}) {
  const release = await checkLatestReleaseUpdate(options)
  if (!release.updateAvailable && options.force !== true) {
    throw new ReleaseUpdateError('基础库已是最新：' + (release.currentVersion || '未知')
      + '（Release ' + release.latestVersion + '）')
  }
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-release-update-'))
  const suitePath = path.join(tempDir, 'suite.zip')
  try {
    await downloadReleaseAsset(release.suiteAsset, suitePath, options)
    const result = updateLibraryFromSuite({
      baseRoot: options.baseRoot,
      userRoot: options.userRoot,
      effectiveRoot: options.effectiveRoot,
      workspaceRoot: options.workspaceRoot,
      suitePath,
      apply: true,
      force: options.force === true,
    })
    return { ...result, release }
  } finally {
    removeTree(tempDir)
  }
}

export async function applyLatestPluginUpdate(options = {}) {
  const release = await checkLatestReleaseUpdate(options)
  if (!release.pluginUpdateSupported) {
    throw new ReleaseUpdateError(release.pluginUpdateUnsupportedReason || '当前插件不支持自动更新')
  }
  if (!release.pluginUpdateAvailable && options.force !== true) {
    throw new ReleaseUpdateError('插件已是最新：' + (release.currentPluginVersion || '未知')
      + '（Release ' + (release.latestPluginVersion || '未知') + '）')
  }
  const pluginAsset = release.pluginAsset
  if (!pluginAsset || !pluginAsset.downloadUrl) {
    throw new ReleaseUpdateError('最新 Release 缺少插件包资产或下载地址')
  }
  if (!pluginAsset.digest) {
    throw new ReleaseUpdateError('最新 Release 的插件资产缺少 sha256 摘要，拒绝更新')
  }
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-plugin-release-'))
  const zipPath = path.join(tempDir, 'plugin.zip')
  try {
    await downloadReleaseAsset(pluginAsset, zipPath, options)
    const result = installPluginArchive({
      archivePath: zipPath,
      pluginRoot: options.pluginRoot,
      expectedVersion: pluginAsset.version,
      force: options.force === true,
    })
    return {
      ...result,
      release,
    }
  } catch (error) {
    if (error instanceof PluginUpdateError) throw new ReleaseUpdateError(error.message)
    throw error
  } finally {
    removeTree(tempDir)
  }
}
