/**
 * ppt-effects 工作台 · P1（修订版 v2）
 *
 * 修复三处问题：
 * 1) 输出不再进上下文：完整日志写文件，只回传「退出码 + 摘要 + 日志路径」
 * 2) 不在技能目录里跑：每次调用用独立临时工作目录，脚本只接收绝对路径
 * 3) 防重复与误触发：生成类工具需 confirm:true；30 秒内相同参数直接拒绝
 */
import { spawn } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { readEffectCatalog } from './effect-catalog.js'
import { registerEffectsSkillProvider } from './effects-skill.js'
import { registerAuthoringSkillProvider } from './authoring-skill.js'
import { buildEffectiveLibrary, isEffectiveLibrary } from './library-overlay.js'
import {
  deleteUserEffect,
  hideBaseEffect,
  publishUserEffect,
  restoreBaseEffect,
  updateUserEffect,
} from './user-publish.js'
import { updateLibraryFromSuite } from './library-update.js'
import { readLibraryStatus } from './library-status.js'
import { applyLatestPluginUpdate, applyLatestReleaseUpdate, checkLatestReleaseUpdate } from './release-update.js'
import { listAuthoringDrafts, trashAuthoringDraft } from './authoring-drafts.js'
import { applySourceSync, planSourceSync } from './source-sync.js'

export const name = 'ppt-effects-workbench'

export const inject = ['tools', 'webServer', 'agents', 'commands', 'skills']

const HOME = os.homedir()
const PLUGIN_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const UPDATE_API_BASE = process.env.PPT_EFFECTS_UPDATE_API_BASE || ''

function currentPluginVersion() {
  try {
    return JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'package.json'), 'utf8')).version || ''
  } catch (_error) {
    return ''
  }
}

function findMascotImage() {
  const candidates = []
  const custom = String(process.env.PPT_EFFECTS_MASCOT_IMAGE || '').trim()
  if (custom) candidates.push(custom)
  const profilesRoot = path.join(HOME, '.dsh', 'profiles')
  try {
    for (const profile of fs.readdirSync(profilesRoot)) {
      const assets = path.join(profilesRoot, profile, 'node_modules', 'dsh-whale-widget', 'assets')
      candidates.push(path.join(assets, 'DSniang1.png'))
      candidates.push(path.join(assets, 'DSniang02.png'))
    }
  } catch (_error) { /* optional widget */ }
  return candidates.find((file) => {
    if (!/\.(?:png|jpe?g|webp|svg)$/i.test(file)) return false
    try {
      return fs.existsSync(file) && fs.statSync(file).isFile()
    } catch (_error) {
      return false
    }
  }) || ''
}

const pageEditorServers = new Map()
const composeServers = new Map()

function sha256File(file) {
  return 'sha256:' + crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}

function writeSaveReceipt(target, destination, action) {
  try {
    const receipt = {
      version: 1,
      tool: 'workbench-save',
      savedAt: new Date().toISOString(),
      action,
      source: target,
      sourceHash: sha256File(target),
      output: destination,
      outputHash: sha256File(destination),
    }
    const receiptPath = destination + '.receipt.json'
    fs.writeFileSync(receiptPath, JSON.stringify(receipt, null, 2), 'utf8')
    return receiptPath
  } catch {
    return ''
  }
}
const DEFAULTS = {
  skillDir: path.join(HOME, '.dsh', 'skills', 'ppt-master'),
  libraryRoot: process.env.PPT_EFFECTS_LIB || path.join(HOME, 'DSH效果库', 'ppt-effects'),
  baseLibraryRoot: process.env.PPT_EFFECTS_BASE_LIB || '',
  userLibraryRoot: process.env.PPT_EFFECTS_USER_LIB || '',
  sourceLibraryRoot: process.env.PPT_EFFECTS_SOURCE_LIB || '',
  workspaceRoot: process.env.DSH_WORKSPACE || path.join(HOME, 'Documents', 'deepseek-harness', 'default-workspace'),
  desktopDir: process.env.DSH_DESKTOP || path.join(HOME, 'Desktop', 'Deepseek的ppt'),
  pythonPath: process.env.DSH_PYTHON || 'python',
  powerPointExe: process.env.POWERPNT_EXE || '',
  timeoutMs: 600000,
  logDir: '',
  outputTailLines: 12,
  updateRepo: process.env.PPT_EFFECTS_UPDATE_REPO || 'HY-hue113/ppt-effects-workbench',
}

const recent = new Map() // argv 指纹 → 时间戳，防重复调用

const GITHUB_TOKEN_REFS = ['PPT_EFFECTS_GITHUB_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN']

function githubTokenFromEnv() {
  for (const key of GITHUB_TOKEN_REFS) {
    const value = process.env[key]
    if (value && String(value).trim()) return String(value).trim()
  }
  return ''
}

/**
 * 把 DSH 参数 DSL（{ name: { type, required?, description, items? } }）转成
 * 模型 API 需要的原始 JSON Schema（{ type:'object', properties, required? }）。
 * DeepSeek 的 Messages 接口会严格校验 input_schema：缺 type:'object' 时，
 * 属性名（例如 format）会被当成根级关键字，接口回 400 Invalid schema。
 */
function toJsonSchemaNode(spec) {
  if (Array.isArray(spec)) return spec.map(toJsonSchemaNode)
  if (spec === null || typeof spec !== 'object') return spec
  const out = {}
  for (const [key, value] of Object.entries(spec)) {
    if (key === 'required') continue
    out[key] = key === 'items' || key === 'properties' ? toJsonSchemaNode(value) : value
  }
  return out
}

function toParameters(parameterMap) {
  const properties = {}
  const required = []
  for (const [name, spec] of Object.entries(parameterMap || {})) {
    if (spec && typeof spec === 'object' && spec.required === true) required.push(name)
    properties[name] = toJsonSchemaNode(spec)
  }
  return {
    type: 'object',
    properties,
    ...(required.length > 0 ? { required } : {}),
  }
}

function stamp() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
}

/** 跑脚本：日志落文件，返回 { ok, code, summary, logPath } */
function normalizePptxMedia(cfg, pptxPath) {
  const local = path.join(import.meta.dirname, '..', 'tools', 'normalize_pptx_images.py')
  const target = fs.existsSync(local) ? local : path.join(cfg.skillDir, 'tools', 'normalize_pptx_images.py')
  if (!fs.existsSync(target) || !fs.existsSync(pptxPath)) return Promise.resolve()
  return new Promise((resolve) => {
    const child = spawn(cfg.pythonPath, [target, pptxPath], {
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      windowsHide: true,
    })
    child.on('error', () => resolve())
    child.on('exit', () => resolve())
  })
}

function newestPptx(directory) {
  try {
    let best = null
    for (const name of fs.readdirSync(directory)) {
      if (!name.toLowerCase().endsWith('.pptx')) continue
      const full = path.join(directory, name)
      const stat = fs.statSync(full)
      if (!stat.isFile()) continue
      if (!best || stat.mtimeMs > best.mtimeMs) best = { full, mtimeMs: stat.mtimeMs }
    }
    return best && best.full
  } catch (_error) {
    return null
  }
}

function runScript(cfg, file, argv) {
  const key = file + '|' + argv.join(' ')
  const now = Date.now()
  const last = recent.get(key)
  if (last && now - last < 30000) {
    return { ok: false, code: -3, summary: '相同参数在 30 秒内重复调用，已拒绝（防重复保护）', logPath: '' }
  }
  recent.set(key, now)

  const scriptsDir = path.join(cfg.skillDir, 'scripts')
  const script = path.join(scriptsDir, file)
  if (!fs.existsSync(script)) {
    return { ok: false, code: -2, summary: `脚本不存在：${script}`, logPath: '' }
  }
  const base = cfg.logDir || path.join(os.tmpdir(), 'pm-workbench')
  fs.mkdirSync(base, { recursive: true })
  const runDir = fs.mkdtempSync(path.join(base, 'run-'))
  const logPath = path.join(base, `log-${path.basename(file, '.py')}-${stamp()}.log`)

  return new Promise((resolve) => {
    const child = spawn(cfg.pythonPath, [script, ...argv], {
      cwd: runDir,
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      windowsHide: true,
    })
    let out = ''
    let err = ''
    const timer = setTimeout(() => child.kill(), cfg.timeoutMs)
    child.stdout.on('data', (b) => { out += b.toString('utf8') })
    child.stderr.on('data', (b) => { err += b.toString('utf8') })
    child.on('error', (e) => {
      clearTimeout(timer)
      fs.writeFileSync(logPath, `spawn error: ${e}\n`, 'utf8')
      resolve({ ok: false, code: -1, summary: `进程启动失败：${e.message}`, logPath })
    })
    child.on('close', (code) => {
      clearTimeout(timer)
      const lines = (out + '\n' + err).split(/\r?\n/).filter((l) => l.trim())
      fs.writeFileSync(logPath, out + (err ? '\n--- stderr ---\n' + err : ''), 'utf8')
      const tail = lines.slice(-cfg.outputTailLines).join('\n')
      resolve({
        ok: code === 0,
        code: code ?? -1,
        summary: tail || '(无输出)',
        logPath,
      })
    })
  })
}

/** 跑脚本并把 stdout 存成片段文件：摘要回前 6 行 + 片段路径（用于布尔运算这类“输出即产物”的工具） */
function runCapture(cfg, file, argv, outFile) {
  const script = path.join(cfg.skillDir, 'scripts', file)
  if (!fs.existsSync(script)) {
    return { ok: false, code: -2, summary: `脚本不存在：${script}`, logPath: '' }
  }
  const base = cfg.logDir || path.join(os.tmpdir(), 'pm-workbench')
  fs.mkdirSync(base, { recursive: true })
  const runDir = fs.mkdtempSync(path.join(base, 'run-'))
  const logPath = path.join(base, `log-${path.basename(file, '.py')}-${stamp()}.log`)

  return new Promise((resolve) => {
    const child = spawn(cfg.pythonPath, [script, ...argv], {
      cwd: runDir,
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      windowsHide: true,
    })
    let out = ''
    let err = ''
    const timer = setTimeout(() => child.kill(), cfg.timeoutMs)
    child.stdout.on('data', (b) => { out += b.toString('utf8') })
    child.stderr.on('data', (b) => { err += b.toString('utf8') })
    child.on('error', (e) => {
      clearTimeout(timer)
      fs.writeFileSync(logPath, `spawn error: ${e}\n`, 'utf8')
      resolve({ ok: false, code: -1, summary: `进程启动失败：${e.message}`, logPath })
    })
    child.on('close', (code) => {
      clearTimeout(timer)
      fs.writeFileSync(logPath, out + (err ? '\n--- stderr ---\n' + err : ''), 'utf8')
      if (code !== 0 || out.trim().length === 0) {
        const detail = (err || out).split(/\r?\n/).filter((l) => l.trim()).slice(-6).join('\n')
        resolve({ ok: false, code: code ?? -1, summary: detail || '(无输出)', logPath })
        return
      }
      fs.mkdirSync(path.dirname(outFile), { recursive: true })
      fs.writeFileSync(outFile, out, 'utf8')
      const lines = out.split(/\r?\n/).filter((l) => l.trim())
      const head = lines.slice(0, 6).join('\n')
      const more = lines.length > 6 ? `\n… 共 ${lines.length} 行` : ''
      resolve({ ok: true, code: 0, summary: `${head}${more}\n完整片段：${outFile}`, logPath })
    })
  })
}

export function apply(ctx, config0) {
  const cfg = { ...DEFAULTS, ...(config0 || {}) }
  const userConfigPath = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench.json')
  try {
    const saved = JSON.parse(fs.readFileSync(userConfigPath, 'utf8').replace(/^\uFEFF/, ''))
    for (const key of ['workspaceRoot', 'desktopDir', 'libraryRoot', 'baseLibraryRoot', 'userLibraryRoot', 'sourceLibraryRoot', 'pythonPath', 'powerPointExe', 'skillDir', 'updateRepo']) {
      if (saved && typeof saved[key] === 'string' && saved[key].trim()) cfg[key] = saved[key]
    }
  } catch (_error) { /* first run */ }
  const register = (definition) => ctx.tools.register({ ...definition, parameters: toParameters(definition.parameters) })
  let invalidateEffectsSkill = () => {}

  const workbenchSessions = new Set()
  const hostQuestions = new Map()
  const hostApprovals = new Map()
  const attachedAgents = new Set()
  const attachAgent = (agent) => {
    const sessionId = agent && agent.session && agent.session.id
    if (!sessionId || attachedAgents.has(sessionId) || !agent.ctx) return
    attachedAgents.add(sessionId)
    agent.ctx.effect(() => agent.ctx.on('user-questions/request', function (request, next) {
      if (!workbenchSessions.has(sessionId)) return next()
      const callId = request && request.wait && request.wait.callId
      const key = sessionId + '\u0000' + (callId || 'live')
      return new Promise((resolve, reject) => {
        hostQuestions.set(key, {
          sessionId,
          callId: callId || 'live',
          questions: request.questions || [],
          resolve,
          reject,
        })
        const signal = request.signal
        if (signal && typeof signal.addEventListener === 'function') {
          signal.addEventListener('abort', () => {
            const entry = hostQuestions.get(key)
            if (entry && entry.reject === reject) hostQuestions.delete(key)
            reject(new Error('问题等待已结束'))
          }, { once: true })
        }
      })
    }, { prepend: true }))
    agent.ctx.effect(() => agent.ctx.on('approval/request', function (request, next) {
      if (!workbenchSessions.has(sessionId)) return next()
      return new Promise((resolve) => {
        hostApprovals.set(sessionId, {
          sessionId,
          request,
          resolve,
        })
        const signal = request && request.signal
        if (signal && typeof signal.addEventListener === 'function') {
          signal.addEventListener('abort', () => {
            const entry = hostApprovals.get(sessionId)
            if (entry && entry.resolve === resolve) hostApprovals.delete(sessionId)
            resolve('cancelled')
          }, { once: true })
        }
      })
    }, { prepend: true }))
  }
  if (ctx.agents && typeof ctx.agents.list === 'function') {
    const timer = setInterval(() => {
      for (const agent of ctx.agents.list()) attachAgent(agent)
    }, 1000)
    ctx.effect(() => () => clearInterval(timer))
  }

  if (ctx.webServer && typeof ctx.webServer.register === 'function') {
    let workspace = path.resolve(cfg.workspaceRoot || DEFAULTS.workspaceRoot)
    let desktop = path.resolve(cfg.desktopDir || DEFAULTS.desktopDir)
    let library = path.resolve(cfg.libraryRoot || DEFAULTS.libraryRoot)
    const overlayBaseRoot = String(cfg.baseLibraryRoot || '').trim()
    const overlayUserRoot = String(cfg.userLibraryRoot || '').trim()
    if (overlayBaseRoot && overlayUserRoot) {
      if (!isEffectiveLibrary(library)) {
        if (!fs.existsSync(library)) {
          try {
            buildEffectiveLibrary({
              baseRoot: path.resolve(overlayBaseRoot),
              userRoot: path.resolve(overlayUserRoot),
              effectiveRoot: library,
            })
            console.log('[ppt-effects-workbench] 已由基础库 + 用户库构建有效库：' + library)
          } catch (error) {
            console.error('[ppt-effects-workbench] 有效库构建失败：' + (error && error.message ? error.message : String(error)))
          }
        } else {
          console.warn('[ppt-effects-workbench] 有效库路径已有内容但不是叠加库，跳过自动构建：' + library)
        }
      }
    } else if (overlayBaseRoot || overlayUserRoot) {
      console.warn('[ppt-effects-workbench] 基础库/用户库只配置了一个，叠加模式未启用')
    }
    process.env.PPT_EFFECTS_LIB = library
    process.env.PPT_EFFECTS_WORKSPACE = workspace
    let draftsDir = path.join(workspace, 'drafts')
    let roots = [workspace, desktop, library]
    const effectsSkill = registerEffectsSkillProvider(ctx, () => library)
    invalidateEffectsSkill = () => effectsSkill.invalidate()
    const authoringSkill = registerAuthoringSkillProvider(ctx, {
      getWorkspaceRoot: () => workspace,
      getBaseRoot: () => cfg.baseLibraryRoot || library,
    })
    const json = (status, value) => new Response(JSON.stringify(value), {
      status,
      headers: { 'content-type': 'application/json' },
    })
    const credentialStore = () => (
      typeof ctx.get === 'function' ? ctx.get('credentials') : undefined
    )
    const githubTokenStatus = async () => {
      const credentials = credentialStore()
      if (credentials && typeof credentials.describe === 'function') {
        const envSources = new Set(['env', 'project-env', 'user-env'])
        for (const ref of GITHUB_TOKEN_REFS) {
          try {
            const info = await credentials.describe(ref)
            if (info && info.configured) {
              const source = String(info.source || '')
              const fromEnv = envSources.has(source)
              return {
                configured: true,
                source: fromEnv ? 'env' : 'store',
                sourceDetail: source,
                stored: !fromEnv,
                storeAvailable: true,
                writable: info.writable === true,
                ref,
              }
            }
          } catch (_error) { /* try next reference */ }
        }
        return {
          configured: false, source: '', sourceDetail: '', stored: false,
          storeAvailable: true, writable: false, ref: GITHUB_TOKEN_REFS[0],
        }
      }
      const value = githubTokenFromEnv()
      return {
        configured: Boolean(value), source: value ? 'env' : '', sourceDetail: value ? 'env' : '',
        stored: false, storeAvailable: false, writable: false, ref: GITHUB_TOKEN_REFS[0],
      }
    }
    const resolveGithubToken = async () => {
      const credentials = credentialStore()
      if (credentials && typeof credentials.resolve === 'function') {
        for (const ref of GITHUB_TOKEN_REFS) {
          try {
            const hit = await credentials.resolve(ref)
            if (hit && hit.value && String(hit.value).trim()) return String(hit.value).trim()
          } catch (_error) { /* try next reference */ }
        }
        return ''
      }
      return githubTokenFromEnv()
    }
    const sourceLibraryRootForSync = () => {
      const configured = String(cfg.sourceLibraryRoot || '').trim()
      if (configured) return path.resolve(configured)
      const base = String(cfg.baseLibraryRoot || '').trim()
      if (!base) return ''
      const resolved = path.resolve(base)
      if (!/-base$/i.test(resolved)) return ''
      const candidate = resolved.replace(/-base$/i, '')
      return fs.existsSync(candidate) && fs.statSync(candidate).isDirectory() ? candidate : ''
    }
    const inside = (target, root) => target.toLowerCase().startsWith(root.toLowerCase() + path.sep)
    const allowedFile = (target) => roots.some((root) => inside(target, root)) || inside(target, draftsDir)
    // 路径乱码兜底：按 runId（rYYYYMMDDhhmmss-xxxx）在 free/ 与 drafts/ 里找真实文件
    const findPptxByRunId = (target) => {
      const match = String(target || '').match(/r\d{14}-[0-9a-fA-F]{4}/)
      if (!match) return null
      const runId = match[0].toLowerCase()
      const stack = [path.join(workspace, 'free'), draftsDir]
      const found = []
      while (stack.length) {
        const dir = stack.pop()
        let entries = []
        try { entries = fs.readdirSync(dir, { withFileTypes: true }) } catch (_error) { continue }
        for (const entry of entries) {
          const full = path.join(dir, entry.name)
          if (entry.isDirectory()) { stack.push(full); continue }
          if (!/\.pptx$/i.test(entry.name) || entry.name.startsWith('~$')) continue
          if (entry.name.toLowerCase().startsWith(runId)) found.push(full)
        }
      }
      if (!found.length) return null
      found.sort((a, b) => {
        try { return fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs } catch (_error) { return 0 }
      })
      return found[0]
    }

    const recoverProjectPptx = (target) => {
      if (fs.existsSync(target)) return target
      if (!inside(target, workspace) && !inside(target, draftsDir)) return null
      const directory = path.dirname(target)
      let names = []
      try {
        names = fs.readdirSync(directory).filter((name) => name.toLowerCase().endsWith('.pptx') && !name.startsWith('~$'))
      } catch (_error) {
        return null
      }
      if (names.length !== 1) return null
      const recovered = path.join(directory, names[0])
      return fs.existsSync(recovered) ? recovered : null
    }
    const disposers = []
    const route = (definition) => {
      const dispose = ctx.webServer.register(definition)
      if (typeof dispose === 'function') disposers.push(dispose)
    }

    route({
      path: '/ppt-workbench/resolve',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const encoded = String(url.searchParams.get('paths') || '')
          const decoded = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const candidates = Array.isArray(decoded) ? decoded.slice(0, 20) : []
          const items = []
          for (const candidate of candidates) {
            const requested = path.resolve(String(candidate || ''))
            if (!allowedFile(requested) || !/\.pptx$/i.test(requested)) continue
            const target = recoverProjectPptx(requested) || findPptxByRunId(requested) || requested
            let stat = null
            try { stat = fs.statSync(target) } catch (_error) { stat = null }
            items.push({
              path: target,
              requestedPath: requested,
              recovered: target !== requested,
              exists: Boolean(stat && stat.isFile()),
              mtimeMs: stat && stat.isFile() ? stat.mtimeMs : 0,
              size: stat && stat.isFile() ? stat.size : 0,
            })
          }
          return json(200, { ok: true, items })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/text-diff',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source) || !fs.existsSync(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          const encoded = String(url.searchParams.get('pairs') || '')
          const pairs = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          if (!Array.isArray(pairs) || pairs.length === 0 || pairs.length > 40) {
            return json(400, { ok: false, error: 'pairs required' })
          }
          const script = path.join(import.meta.dirname, '..', 'tools', 'text_diff.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'text_diff.py missing' })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [script, source, ...pairs.map((pair) => String(pair))], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 120000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          const payload = JSON.parse(result.out.slice(result.out.indexOf('{')))
          return json(200, payload)
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/template-shapes',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source) || !fs.existsSync(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          const mode = String(url.searchParams.get('mode') || 'inspect')
          const script = path.join(import.meta.dirname, '..', 'tools', 'template_editor.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'template_editor.py missing' })
          let args = []
          if (mode === 'inspect') {
            args = [script, 'inspect', source]
          } else if (mode === 'apply') {
            const encoded = String(url.searchParams.get('edits') || '')
            const edits = Buffer.from(encoded, 'base64url').toString('utf8')
            if (!edits) return json(400, { ok: false, error: 'edits required' })
            const parsed = JSON.parse(edits)
            if (!Array.isArray(parsed) || parsed.length > 200) return json(400, { ok: false, error: 'edits too large' })
            const outdir = url.searchParams.get('outdir')
              ? path.resolve(String(url.searchParams.get('outdir')))
              : path.join(workspace, 'tmp', 'template-editor')
            if (!inside(outdir, workspace)) return json(400, { ok: false, error: 'outdir not allowed' })
            fs.mkdirSync(outdir, { recursive: true })
            const output = path.join(outdir, path.basename(source, path.extname(source)) + '-named.pptx')
            const editsFile = path.join(outdir, 'edits-' + Date.now() + '.json')
            fs.writeFileSync(editsFile, JSON.stringify(parsed), 'utf8')
            args = [script, 'apply', source, output, editsFile]
          } else {
            return json(400, { ok: false, error: 'invalid mode' })
          }
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, args, {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 120000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          return json(200, JSON.parse(result.out.slice(result.out.indexOf('{'))))
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/library-log',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const count = Math.max(1, Math.min(30, Number(url.searchParams.get('n')) || 10))
          const result = await new Promise((resolve) => {
            const child = spawn('git', ['-C', library, 'log', '-n', String(count), '--oneline', '--decorate'], {
              env: process.env, windowsHide: true,
            })
            let out = ''
            let err = ''
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => resolve({ code: -1, out, err: error.message }))
            child.on('close', (code) => resolve({ code: code ?? -1, out, err }))
          })
          if (result.code !== 0) return json(500, { ok: false, error: result.err || result.out })
          return json(200, { ok: true, library, log: result.out.trim() })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/config',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const encoded = String(url.searchParams.get('payload') || '')
          if (!encoded) {
            return json(200, {
              ok: true,
              config: {
                workspaceRoot: workspace, desktopDir: desktop, libraryRoot: library,
                baseLibraryRoot: cfg.baseLibraryRoot || '', userLibraryRoot: cfg.userLibraryRoot || '',
                sourceLibraryRoot: cfg.sourceLibraryRoot || '',
                pythonPath: cfg.pythonPath, powerPointExe: cfg.powerPointExe || '', skillDir: cfg.skillDir,
                updateRepo: cfg.updateRepo || DEFAULTS.updateRepo,
              },
            })
          }
          const payload = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const nextWorkspace = path.resolve(String(payload.workspaceRoot || workspace))
          const nextDesktop = path.resolve(String(payload.desktopDir || desktop))
          const nextLibrary = path.resolve(String(payload.libraryRoot || library))
          const nextBaseRoot = String(payload.baseLibraryRoot !== undefined ? payload.baseLibraryRoot : (cfg.baseLibraryRoot || '')).trim()
          const nextUserRoot = String(payload.userLibraryRoot !== undefined ? payload.userLibraryRoot : (cfg.userLibraryRoot || '')).trim()
          const nextSourceRoot = String(payload.sourceLibraryRoot !== undefined ? payload.sourceLibraryRoot : (cfg.sourceLibraryRoot || '')).trim()
          const nextUpdateRepo = String(payload.updateRepo !== undefined ? payload.updateRepo : (cfg.updateRepo || DEFAULTS.updateRepo)).trim()
          if (nextUpdateRepo && !/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(nextUpdateRepo)) {
            return json(400, { ok: false, error: '更新仓库应写成 owner/repo' })
          }
          if (Boolean(nextBaseRoot) !== Boolean(nextUserRoot)) {
            return json(400, { ok: false, error: '基础库与用户库必须同时配置，或同时留空' })
          }
          if (nextSourceRoot && (!fs.existsSync(path.resolve(nextSourceRoot)) || !fs.statSync(path.resolve(nextSourceRoot)).isDirectory())) {
            return json(400, { ok: false, error: '原效果库目录不存在：' + path.resolve(nextSourceRoot) })
          }
          const resolvedBase = nextBaseRoot ? path.resolve(nextBaseRoot) : ''
          const resolvedUser = nextUserRoot ? path.resolve(nextUserRoot) : ''
          if (!fs.existsSync(nextWorkspace)) return json(400, { ok: false, error: '工作区不存在：' + nextWorkspace })
          const nextPython = String(payload.pythonPath || cfg.pythonPath || 'python')
          if (path.isAbsolute(nextPython) && !fs.existsSync(nextPython)) {
            return json(400, { ok: false, error: 'Python 不存在：' + nextPython })
          }
          const nextPowerPoint = String(payload.powerPointExe || cfg.powerPointExe || '')
          if (nextPowerPoint && path.isAbsolute(nextPowerPoint) && !fs.existsSync(nextPowerPoint)) {
            return json(400, { ok: false, error: 'PowerPoint 不存在：' + nextPowerPoint })
          }
          if (resolvedBase && resolvedUser) {
            if (!fs.existsSync(resolvedBase) || !fs.statSync(resolvedBase).isDirectory()) {
              return json(400, { ok: false, error: '基础库不存在或不是目录：' + resolvedBase })
            }
            if (!fs.existsSync(path.join(resolvedBase, 'template-tools', 'tools', 'fill_template.py'))) {
              return json(400, { ok: false, error: '基础库无效：需要 template-tools/tools/fill_template.py' })
            }
            const currentBase = String(cfg.baseLibraryRoot || '').trim() ? path.resolve(cfg.baseLibraryRoot) : ''
            const currentUser = String(cfg.userLibraryRoot || '').trim() ? path.resolve(cfg.userLibraryRoot) : ''
            const sameOverlay = currentBase === resolvedBase && currentUser === resolvedUser
              && library === nextLibrary && isEffectiveLibrary(nextLibrary)
            if (!sameOverlay) {
              try {
                buildEffectiveLibrary({
                  baseRoot: resolvedBase,
                  userRoot: resolvedUser,
                  effectiveRoot: nextLibrary,
                  replace: true,
                })
              } catch (error) {
                return json(400, { ok: false, error: '有效库构建失败：' + (error && error.message ? error.message : String(error)) })
              }
            }
            if (!fs.existsSync(path.join(nextLibrary, 'template-tools', 'tools', 'fill_template.py'))) {
              return json(400, { ok: false, error: '有效库无效：需要 template-tools/tools/fill_template.py' })
            }
          } else {
            // 版式库自 2026-11-25 起是空库（slots-22.json 已归档），不再作为切换效果库的硬条件
            if (!fs.existsSync(path.join(nextLibrary, 'template-tools', 'tools', 'fill_template.py'))) {
              return json(400, { ok: false, error: '效果库无效：需要 template-tools/tools/fill_template.py' })
            }
          }
          fs.mkdirSync(nextDesktop, { recursive: true })
          workspace = nextWorkspace
          desktop = nextDesktop
          library = nextLibrary
          roots = [workspace, desktop, library]
          draftsDir = path.join(workspace, 'drafts')
          roots = [workspace, desktop]
          cfg.workspaceRoot = workspace
          cfg.desktopDir = desktop
          cfg.libraryRoot = library
          cfg.baseLibraryRoot = resolvedBase
          cfg.userLibraryRoot = resolvedUser
          cfg.sourceLibraryRoot = nextSourceRoot ? path.resolve(nextSourceRoot) : ''
          cfg.pythonPath = nextPython
          cfg.powerPointExe = nextPowerPoint
          cfg.updateRepo = nextUpdateRepo || DEFAULTS.updateRepo
          if (payload.skillDir) cfg.skillDir = path.resolve(String(payload.skillDir))
          process.env.PPT_EFFECTS_LIB = library
          process.env.PPT_EFFECTS_WORKSPACE = workspace
          effectsSkill.invalidate()
          if (authoringSkill && typeof authoringSkill.invalidate === 'function') authoringSkill.invalidate()
          fs.mkdirSync(path.dirname(userConfigPath), { recursive: true })
          fs.writeFileSync(userConfigPath, JSON.stringify({
            workspaceRoot: workspace, desktopDir: desktop, libraryRoot: library,
            baseLibraryRoot: cfg.baseLibraryRoot, userLibraryRoot: cfg.userLibraryRoot,
            sourceLibraryRoot: cfg.sourceLibraryRoot,
            pythonPath: cfg.pythonPath, powerPointExe: cfg.powerPointExe || '', skillDir: cfg.skillDir,
            updateRepo: cfg.updateRepo,
          }, null, 2), 'utf8')
          return json(200, {
            ok: true,
            config: {
              workspaceRoot: workspace, desktopDir: desktop, libraryRoot: library,
              baseLibraryRoot: cfg.baseLibraryRoot, userLibraryRoot: cfg.userLibraryRoot,
              sourceLibraryRoot: cfg.sourceLibraryRoot,
              pythonPath: cfg.pythonPath, powerPointExe: cfg.powerPointExe || '', skillDir: cfg.skillDir,
              updateRepo: cfg.updateRepo,
            },
          })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 用户效果发布：只写独立用户库，再重建有效库；基础库不动
    route({
      path: '/ppt-workbench/user-effect/publish',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const sourceInput = String(body.sourceDir || '').trim()
          if (!sourceInput) return reply(400, { ok: false, error: '缺少 sourceDir' })
          const sourceDir = path.isAbsolute(sourceInput)
            ? path.resolve(sourceInput)
            : path.resolve(workspace, sourceInput)
          if (!(inside(sourceDir, workspace) || inside(sourceDir, draftsDir))) {
            return reply(400, { ok: false, error: 'sourceDir 必须在工作区或 drafts 目录内：' + sourceDir })
          }
          const common = {
            baseRoot: cfg.baseLibraryRoot,
            userRoot: cfg.userLibraryRoot,
            effectiveRoot: library,
            workspaceRoot: workspace,
            sourceDir,
            name: body.name,
            summary: body.summary,
            group: body.group,
            kind: body.kind,
            previewDir: body.previewDir,
            baseEffectId: body.baseEffectId,
          }
          const effectId = String(body.effectId || '').trim()
          if (effectId && String(body.baseEffectId || '').trim()) {
            return reply(400, { ok: false, error: '不能同时提供 effectId 和 baseEffectId' })
          }
          const result = effectId
            ? updateUserEffect({ ...common, effectId })
            : publishUserEffect(common)
          effectsSkill.invalidate()
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/user-effect/delete',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const effectId = String(body.effectId || '').trim()
          if (!effectId) return reply(400, { ok: false, error: '缺少 effectId' })
          const result = deleteUserEffect({
            baseRoot: cfg.baseLibraryRoot,
            userRoot: cfg.userLibraryRoot,
            effectiveRoot: library,
            workspaceRoot: workspace,
            effectId,
          })
          effectsSkill.invalidate()
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/base-effect/visibility',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const effectId = String(body.effectId || '').trim()
          if (!effectId) return reply(400, { ok: false, error: '缺少 effectId' })
          if (typeof body.hidden !== 'boolean') return reply(400, { ok: false, error: 'hidden 必须是 true / false' })
          const result = body.hidden === true
            ? hideBaseEffect({
              baseRoot: cfg.baseLibraryRoot,
              userRoot: cfg.userLibraryRoot,
              effectiveRoot: library,
              workspaceRoot: workspace,
              effectId,
            })
            : restoreBaseEffect({
              baseRoot: cfg.baseLibraryRoot,
              userRoot: cfg.userLibraryRoot,
              effectiveRoot: library,
              workspaceRoot: workspace,
              effectId,
            })
          effectsSkill.invalidate()
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/library/status',
      resource: async (request) => {
        try {
          if (request.method && request.method !== 'GET') {
            return json(405, { ok: false, error: 'method not allowed' })
          }
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return json(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          const token = await githubTokenStatus()
          return json(200, {
            ok: true,
            status: {
              ...readLibraryStatus({
                baseRoot: cfg.baseLibraryRoot,
                userRoot: cfg.userLibraryRoot,
                effectiveRoot: library,
              }),
              githubTokenConfigured: token.configured,
              githubTokenSource: token.source,
              githubTokenStored: token.stored,
              githubTokenStoreAvailable: token.storeAvailable,
              githubTokenWritable: token.writable,
              sourceLibraryRoot: sourceLibraryRootForSync(),
              pluginVersion: currentPluginVersion(),
            },
          })
        } catch (error) {
          return json(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/library/source-sync',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const sourceInput = String(body.sourceRoot || '').trim() || sourceLibraryRootForSync()
          if (!sourceInput) {
            return reply(400, { ok: false, error: '未配置原效果库路径；请设置 sourceLibraryRoot 或在请求中提供 sourceRoot' })
          }
          const sourceRoot = path.isAbsolute(sourceInput)
            ? path.resolve(sourceInput)
            : path.resolve(workspace, sourceInput)
          const options = {
            sourceRoot,
            baseRoot: cfg.baseLibraryRoot,
            userRoot: cfg.userLibraryRoot,
            effectiveRoot: library,
            workspaceRoot: workspace,
            force: body.force === true,
          }
          const result = body.confirm === true
            ? await applySourceSync(options)
            : await planSourceSync(options)
          if (result.applied) effectsSkill.invalidate()
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/github-token',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'GET' && request.method !== 'POST') {
            return reply(405, { ok: false, error: 'method not allowed' })
          }
          if (request.method === 'GET') {
            const token = await githubTokenStatus()
            return reply(200, { ok: true, token })
          }
          const credentials = credentialStore()
          if (!credentials || typeof credentials.set !== 'function') {
            return reply(400, { ok: false, error: '当前 DSH 未提供凭据存储，无法在界面保存 token；请使用环境变量。' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 8192) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          if (body.clear === true) {
            if (typeof credentials.unset !== 'function') {
              return reply(400, { ok: false, error: '当前凭据存储不支持清除 token。' })
            }
            try {
              await credentials.unset(GITHUB_TOKEN_REFS[0])
            } catch (_error) {
              return reply(400, { ok: false, error: '清除 token 失败：DSH 凭据存储拒绝操作' })
            }
            return reply(200, { ok: true, token: await githubTokenStatus() })
          }
          const token = String(body.token || '').trim()
          if (!token) return reply(400, { ok: false, error: 'token 不能为空' })
          if (/\s/.test(token) || /[^\x21-\x7E]/.test(token)) {
            return reply(400, { ok: false, error: 'token 格式无效：不能包含空白或非 ASCII 字符' })
          }
          try {
            await credentials.set(GITHUB_TOKEN_REFS[0], token)
          } catch (_error) {
            return reply(400, { ok: false, error: '保存 token 失败：DSH 凭据存储拒绝写入' })
          }
          return reply(200, { ok: true, token: await githubTokenStatus() })
        } catch (error) {
          if (error instanceof SyntaxError) return reply(400, { ok: false, error: '请求内容不是有效 JSON' })
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/library/update',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          if (body.remote === true) {
            if (body.confirm !== true) {
              return reply(400, { ok: false, error: '远程下载并更新需要 confirm=true' })
            }
            const result = await applyLatestReleaseUpdate({
              baseRoot: cfg.baseLibraryRoot,
              userRoot: cfg.userLibraryRoot,
              effectiveRoot: library,
              workspaceRoot: workspace,
              repo: cfg.updateRepo || DEFAULTS.updateRepo,
              apiBaseUrl: UPDATE_API_BASE,
              force: body.force === true,
              githubToken: await resolveGithubToken(),
            })
            if (result.applied) effectsSkill.invalidate()
            return reply(200, { ok: true, result })
          }
          const suiteInput = String(body.suitePath || '').trim()
          if (!suiteInput) return reply(400, { ok: false, error: '缺少 suitePath' })
          const suitePath = path.isAbsolute(suiteInput)
            ? path.resolve(suiteInput)
            : path.resolve(workspace, suiteInput)
          const result = updateLibraryFromSuite({
            baseRoot: cfg.baseLibraryRoot,
            userRoot: cfg.userLibraryRoot,
            effectiveRoot: library,
            workspaceRoot: workspace,
            suitePath,
            apply: body.confirm === true,
            force: body.force === true,
          })
          if (result.applied) effectsSkill.invalidate()
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/library/latest',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'GET') return reply(405, { ok: false, error: 'method not allowed' })
          if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
            return reply(400, { ok: false, error: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot' })
          }
          const result = await checkLatestReleaseUpdate({
            baseRoot: cfg.baseLibraryRoot,
            pluginRoot: PLUGIN_ROOT,
            repo: cfg.updateRepo || DEFAULTS.updateRepo,
            apiBaseUrl: UPDATE_API_BASE,
            githubToken: await resolveGithubToken(),
          })
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(502, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/plugin/update',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          if (body.confirm !== true) return reply(400, { ok: false, error: '更新插件需要 confirm=true' })
          const result = await applyLatestPluginUpdate({
            baseRoot: cfg.baseLibraryRoot,
            pluginRoot: PLUGIN_ROOT,
            repo: cfg.updateRepo || DEFAULTS.updateRepo,
            apiBaseUrl: UPDATE_API_BASE,
            githubToken: await resolveGithubToken(),
            force: body.force === true,
          })
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/authoring/drafts',
      resource: async (request) => {
        try {
          const drafts = listAuthoringDrafts({
            workspaceRoot: workspace,
            userRoot: cfg.userLibraryRoot || '',
          })
          return json(200, { ok: true, drafts })
        } catch (error) {
          return json(500, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/authoring/delete',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const sourceDir = String(body.sourceDir || '').trim()
          if (!sourceDir) return reply(400, { ok: false, error: '缺少 sourceDir' })
          const result = trashAuthoringDraft({ workspaceRoot: workspace, sourceDir })
          return reply(200, { ok: true, result })
        } catch (error) {
          return reply(400, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/portability',
      resource: async () => {
        try {
          const items = []
          const add = (name, ok, detail, optional = false) => items.push({ name, ok: Boolean(ok), detail, optional })
          add('Windows', process.platform === 'win32', process.platform)
          add('工作区', fs.existsSync(workspace), workspace)
          add('桌面成品目录', fs.existsSync(desktop), desktop)
          add('效果库', fs.existsSync(library), library)
          add('fill_template.py', fs.existsSync(path.join(library, 'template-tools', 'tools', 'fill_template.py')), '')
          add('free_kit.py', fs.existsSync(path.join(import.meta.dirname, '..', 'tools', 'free_kit.py')), '')
          // 2026-11-25 起版式库是「空库」：slots-22.json 与旧参考件已归档，缺它不影响素材页流程
          add('slots-22.json', fs.existsSync(path.join(library, 'layout-tools', 'slots-22.json')),
            '版式库已归档为空库（docs/RESET-2026-11-25.md）；逐页搭建的槽位面板因此不可用', true)
          add('Python', fs.existsSync(cfg.pythonPath) || !path.isAbsolute(cfg.pythonPath), cfg.pythonPath)
          const powerpoints = [
            process.env.POWERPNT_EXE,
            'C:\\Program Files\\Microsoft Office\\root\\Office16\\POWERPNT.EXE',
            'C:\\Program Files (x86)\\Microsoft Office\\root\\Office16\\POWERPNT.EXE',
            'C:\\Program Files\\Microsoft Office\\Office16\\POWERPNT.EXE',
          ].filter(Boolean)
          add('PowerPoint', powerpoints.some((item) => fs.existsSync(item)), powerpoints.find((item) => fs.existsSync(item)) || '未找到 POWERPNT.EXE')
          add('微软雅黑', fs.existsSync('C:\\Windows\\Fonts\\msyh.ttc'), 'C:\\Windows\\Fonts\\msyh.ttc')
          add('插件文件', fs.existsSync(path.join(import.meta.dirname, '..', 'client.js')), '')
          return json(200, { ok: items.every((item) => item.ok || item.optional), items })
        } catch (error) {
          return json(500, { ok: false, error: error.message, items: [] })
        }
      },
    })

    route({
      path: '/ppt-workbench/report',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const encoded = String(url.searchParams.get('payload') || '')
          const payload = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const text = String(payload.text || '').trim()
          if (!text) return json(400, { ok: false, error: 'empty report' })
          const dir = path.join(workspace, 'reports')
          fs.mkdirSync(dir, { recursive: true })
          const stamp = new Date().toISOString().replace(/[:.]/g, '-')
          const md = path.join(dir, 'queue-' + stamp + '.md')
          const jsonPath = path.join(dir, 'queue-' + stamp + '.json')
          fs.writeFileSync(md, text + '\n', 'utf8')
          fs.writeFileSync(jsonPath, JSON.stringify(payload.data || {}, null, 2), 'utf8')
          return json(200, { ok: true, md, json: jsonPath })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/preflight',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const encoded = String(url.searchParams.get('payload') || '')
          const payload = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const jobs = Array.isArray(payload.jobs) ? payload.jobs : []
          const issues = []
          const checkPptx = (raw, label, index) => {
            if (!raw) { issues.push({ index, label, message: '文件为空' }); return }
            const target = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
            if (!allowedFile(target)) { issues.push({ index, label, message: '路径不在允许目录' }); return }
            if (!/\.pptx$/i.test(target)) { issues.push({ index, label, message: '不是 pptx' }); return }
            if (!fs.existsSync(target)) { issues.push({ index, label, message: '文件不存在' }) }
          }
          jobs.forEach((job, index) => {
            const label = (job && job.label) || ('任务 ' + (index + 1))
            if (!job || typeof job !== 'object') { issues.push({ index, label, message: '任务为空' }); return }
            if (job.kind === 'typeset') {
              checkPptx(job.file, label, index)
              if (job.outdir && !inside(path.resolve(job.outdir), workspace)) {
                issues.push({ index, label, message: '输出目录不在工作区' })
              }
            } else if (job.kind === 'seams') {
              checkPptx(job.file, label, index)
              if (!/^\d+(,\d+)*$/.test(String(job.pages || '').replace(/\s/g, ''))) {
                issues.push({ index, label, message: '接缝页格式应为 4,9,14' })
              }
            } else if (job.kind === 'freekit') {
              const op = job.payload && job.payload.op
              const fields = (job.payload && job.payload.fields) || {}
              if (op === 'text' || op === 'render') {
                if (!fields.file) issues.push({ index, label, message: '缺少文件' })
                else if (path.isAbsolute(fields.file)) checkPptx(fields.file, label, index)
              } else if (op === 'place') {
                if (!fields.workspace || !fields.file || !fields.image) issues.push({ index, label, message: '缺少工作区/文件/图片' })
              } else if (op === 'merge') {
                if (!fields.workspace || !fields.target || !fields.sources) issues.push({ index, label, message: '缺少工作区/目标/来源' })
              } else if (op === 'fill') {
                if (!fields.workspace || !fields.file) issues.push({ index, label, message: '缺少工作区/模板' })
              } else if (op === 'recolor') {
                if (!fields.workspace || !fields.file) issues.push({ index, label, message: '缺少工作区/文件' })
              }
            } else {
              issues.push({ index, label, message: '未知任务类型' })
            }
          })
          return json(200, { ok: issues.length === 0, issues })
        } catch (error) {
          return json(500, { ok: false, error: error.message, issues: [] })
        }
      },
    })

    route({
      path: '/ppt-workbench/typeset-scan',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source) || !fs.existsSync(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          const script = path.join(import.meta.dirname, '..', 'tools', 'typeset_scan.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'typeset_scan.py missing' })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [script, source], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 120000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          return json(200, JSON.parse(result.out.slice(result.out.indexOf('{'))))
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/seam-scan',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source) || !fs.existsSync(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          const script = path.join(import.meta.dirname, '..', 'tools', 'seam_scan.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'seam_scan.py missing' })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [script, source], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 120000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          return json(200, JSON.parse(result.out.slice(result.out.indexOf('{'))))
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/seams',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source) || !fs.existsSync(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          const pages = String(url.searchParams.get('pages') || '').replace(/[^0-9,]/g, '')
          if (!pages) return json(400, { ok: false, error: 'pages required' })
          const fix = String(url.searchParams.get('fix') || '') === '1'
          const script = path.join(import.meta.dirname, '..', 'tools', 'seam_check.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'seam_check.py missing' })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [script, source, pages].concat(fix ? ['--fix'] : []), {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 120000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          let payload = null
          try { payload = JSON.parse(result.out.slice(result.out.indexOf('{'))) } catch (_error) { payload = null }
          if (!payload || payload.ok !== true) return json(500, { ok: false, error: (result.out || result.err).slice(-1000) })
          return json(200, payload)
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/typeset',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('file') || '').trim()
          if (!raw) return json(400, { ok: false, error: 'missing file' })
          const source = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
          if (!allowedFile(source) || !/\.pptx$/i.test(source)) {
            return json(400, { ok: false, error: 'file not allowed' })
          }
          if (!fs.existsSync(source)) return json(404, { ok: false, error: 'file missing' })
          const outdir = url.searchParams.get('outdir')
            ? path.resolve(String(url.searchParams.get('outdir')))
            : path.join(workspace, 'tmp', 'typeset')
          if (!inside(outdir, workspace)) return json(400, { ok: false, error: 'outdir not allowed' })
          fs.mkdirSync(outdir, { recursive: true })
          const output = path.join(outdir, path.basename(source, path.extname(source)) + '-typeset.pptx')
          const script = path.join(import.meta.dirname, '..', 'tools', 'typeset_pptx.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'typeset_pptx.py missing' })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [script, source, output], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let out = ''
            let err = ''
            const timer = setTimeout(() => child.kill(), 300000)
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
            child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
            child.on('close', (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }) })
          })
          if (result.code !== 0) return json(500, { ok: false, error: (result.err || result.out).slice(-1500) })
          const payload = JSON.parse(result.out.slice(result.out.indexOf('{')))
          return json(200, { ...payload, output })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/slot-image',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const page = String(url.searchParams.get('page') || '')
          if (!/^p\d{1,3}$/i.test(page)) return json(400, { ok: false, error: 'invalid page' })
          const image = path.join(library, 'layout-tools', 'preview', 'slots', page + '.png')
          if (!fs.existsSync(image)) return json(404, { ok: false, error: 'missing overlay' })
          return new Response(fs.readFileSync(image), { headers: { 'content-type': 'image/png' } })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 动效模式：按效果编号查「这个效果需要几张图」（读效果库 spec.json 的 materials）
    route({
      path: '/ppt-workbench/effect-images',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const raw = String(url.searchParams.get('n') || '').trim()
          const num = Number(String(raw).replace(/[^0-9]/g, ''))
          if (!num) return { ok: false, error: '给个效果编号，例如 11' }
          const effectsRoot = path.join(path.resolve(cfg.libraryRoot), 'effects')
          const dirs = fs.existsSync(effectsRoot)
            ? fs.readdirSync(effectsRoot, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name)
            : []
          const pick = dirs.find((name) => {
            const m = name.match(/^(\d+)/)
            return m && Number(m[1]) === num
          })
          if (!pick) return { ok: false, error: '效果库里没有编号 ' + num + ' 的效果' }
          let spec = {}
          const specPath = path.join(effectsRoot, pick, 'spec.json')
          try {
            if (fs.existsSync(specPath)) spec = JSON.parse(fs.readFileSync(specPath, 'utf8')) || {}
          } catch { spec = {} }
          const materials = spec.materials && typeof spec.materials === 'object' ? spec.materials : {}
          let min = Number(materials.min || 0)
          let max = Number(materials.max || 0)
          let note = String(materials.requirement || materials.recommended_note || '').replace(/\s+/g, ' ').slice(0, 140)
          let declared = true
          // 002 这种「短版/长版」用 variants 写（顶层没有 min/max）——取各版本并集，别误判成「不强制给图」
          const variants = materials.variants && typeof materials.variants === 'object' ? materials.variants : null
          if ((!min && !max) && variants) {
            const rows = Object.entries(variants).filter(([, v]) => v && typeof v === 'object')
            const mins = rows.map(([, v]) => Number(v.min || 0))
            const maxs = rows.map(([, v]) => Number(v.max || 0))
            if (rows.length) {
              min = Math.min(...mins)
              max = Math.max(...maxs)
              note = rows.map(([key, v]) => key + '版 ' + Number(v.min || 0)
                + (Number(v.max || 0) !== Number(v.min || 0) ? '–' + Number(v.max || 0) : '') + ' 张').join(' / ')
              if (materials.note) note += '；' + String(materials.note).replace(/\s+/g, ' ').slice(0, 100)
              note = note.slice(0, 180)
            }
          } else if ((!min && !max) && Array.isArray(spec.photoFamilies) && spec.photoFamilies.length) {
            // 023 这种没写 materials、只有 photoFamilies（湖/门/盘山/草原/开学/逆流河 → 6 张照片，每张两份）
            min = spec.photoFamilies.length
            max = spec.photoFamilies.length
            note = '照片族：' + spec.photoFamilies.map((f) => String((f && (f.name || f.id)) || '')).filter(Boolean).join(' / ')
              + '（每张会备清晰 + 模糊两份）'
            declared = true
          } else if (!min && !max) {
            declared = !!String(note || '').trim()
            if (!declared) note = 'spec 没写图片张数，按效果说明问你'
          }
          return { ok: true, effect: pick, min, max, note, declared, needsFill: max > 0 }
        } catch (error) {
          return { ok: false, error: String((error && error.message) || error) }
        }
      },
    })

    // 动效模式：把用户选的图存进工作区（free/inbox/<时间>/），把路径交给会话
    route({
      path: '/ppt-workbench/inbox',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 60000000) throw new Error('图片太大（body 超过 60MB）')
          }
          const body = JSON.parse(raw || '{}')
          const files = Array.isArray(body.files) ? body.files : []
          if (!files.length) return reply(400, { ok: false, error: '没有图片' })
          const stamp = new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)
          const dir = path.join(path.resolve(cfg.workspaceRoot), 'free', 'inbox', stamp)
          fs.mkdirSync(dir, { recursive: true })
          const paths = []
          files.forEach((item, index) => {
            const safe = String((item && item.name) || 'img' + (index + 1) + '.png').replace(/[\\/:*?"<>|]/g, '_')
            const data = String((item && item.data) || '')
            const b64 = data.includes(',') ? data.split(',').slice(1).join(',') : data
            const target = path.join(dir, safe)
            fs.writeFileSync(target, Buffer.from(b64, 'base64'))
            paths.push(target)
          })
          return reply(200, { ok: true, dir, paths, count: paths.length })
        } catch (error) {
          return reply(500, { ok: false, error: String((error && error.message) || error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/open-file',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) { raw += chunk.toString('utf8') }
          const body = JSON.parse(raw || '{}')
          const target = path.resolve(String(body.path || ''))
          if (!fs.existsSync(target)) return reply(400, { ok: false, error: '文件不存在：' + target })
          spawn('cmd', ['/c', 'start', '', target], { detached: true, stdio: 'ignore', windowsHide: true }).unref()
          return reply(200, { ok: true, path: target })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/import-deck',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) { raw += chunk.toString('utf8') }
          const body = JSON.parse(raw || '{}')
          const file = path.resolve(String(body.pptx || ''))
          if (!fs.existsSync(file)) return reply(400, { ok: false, error: '文件不存在：' + file })
          const script = path.join(import.meta.dirname, '..', 'tools', 'read_deck_pages.py')
          const child = spawn(cfg.pythonPath, [script, file], {
            env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
            windowsHide: true,
          })
          let out = ''
          let err = ''
          child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
          child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
          child.on('error', (error) => reply(500, { ok: false, error: error.message }))
          child.on('exit', (code) => {
            if (code !== 0) return reply(500, { ok: false, error: (err || 'read failed').slice(-400) })
            try {
              return reply(200, { ok: true, deck: JSON.parse(out) })
            } catch (error) {
              return reply(500, { ok: false, error: '解析失败：' + out.slice(-200) })
            }
          })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    // 原稿页预览：把 pptx 逐页渲成 PNG 缓存到工作区，供页序卡片显示
    route({
      path: '/ppt-workbench/orig-preview',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error("body too large")
          }
          const body = JSON.parse(raw || "{}")
          const file = path.resolve(String(body.pptx || ""))
          if (!/\.pptx$/i.test(file)) return reply(400, { ok: false, error: '只支持 .pptx：' + file })
          if (!fs.existsSync(file)) return reply(400, { ok: false, error: '文件不存在：' + file })
          const pages = Math.max(1, Math.min(200, Number(body.pages) || 1))
          const stat = fs.statSync(file)
          const stamp = Buffer.from(file + '|' + stat.mtimeMs + '|' + stat.size).toString('hex').slice(0, 16)
          const stem = path.basename(file, path.extname(file)).replace(/[\\/:*?"<>|]/g, '_').slice(0, 40)
          const outdir = path.join(workspace, 'free', 'orig-previews', stem + '-' + stamp)
          const existing = fs.existsSync(outdir)
            ? fs.readdirSync(outdir).filter((name) => /^p\d+\.png$/i.test(name))
            : []
          if (existing.length >= pages) {
            return reply(200, { ok: true, dir: outdir, files: existing.sort() })
          }
          fs.mkdirSync(outdir, { recursive: true })
          const script = path.join(import.meta.dirname, '..', 'tools', 'render_preview.py')
          const child = spawn(cfg.pythonPath, [script, file, outdir, "1-" + pages,
            '--no-compare', '--w', '960', '--h', '540'], {
            env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
            windowsHide: true,
          })
          const timer = setTimeout(() => { try { child.kill() } catch (_error) {} }, 240000)
          let err = ''
          child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
          child.on("error", (error) => {
            clearTimeout(timer)
            reply(500, { ok: false, error: error.message })
          })
          child.on("exit", (code) => {
            clearTimeout(timer)
            const files = fs.existsSync(outdir)
              ? fs.readdirSync(outdir).filter((name) => /^p\d+\.png$/i.test(name)).sort()
              : []
            if (!files.length) {
              return reply(500, { ok: false, error: (err || 'render failed').slice(-300) })
            }
            return reply(200, { ok: true, dir: outdir, files })
          })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    // 整册换图：调用效果库 tools/refill_images.py（背景图 / p:pic / 图片填充形状，页数几何动画不动）
    route({
      path: '/ppt-workbench/refill-images',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error("body too large")
          }
          const body = JSON.parse(raw || '{}')
          const deck = path.resolve(String(body.pptx || ""))
          if (!/\.pptx$/i.test(deck)) return reply(400, { ok: false, error: '只支持 .pptx：' + deck })
          if (!fs.existsSync(deck)) return reply(400, { ok: false, error: '文件不存在：' + deck })
          const images = (Array.isArray(body.images) ? body.images : [])
            .map((item) => path.resolve(String(item || "")))
            .filter(Boolean)
          if (!images.length) return reply(400, { ok: false, error: "至少给一张图" })
          const missing = images.filter((item) => !fs.existsSync(item))
          if (missing.length) return reply(400, { ok: false, error: "图片不存在：" + missing.join("、") })
          const libraryRoot = cfg.libraryRoot || DEFAULTS.libraryRoot
          const script = path.join(libraryRoot, 'tools', 'refill_images.py')
          if (!fs.existsSync(script)) return reply(500, { ok: false, error: 'refill_images.py 缺失：' + script })
          const stem = path.basename(deck, path.extname(deck)).replace(/[\\/:*?"<>|]/g, '_').slice(0, 40)
          const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14)
          const out = path.join(workspace, 'free', 'refill', stem + '-换图-' + stamp + '.pptx')
          fs.mkdirSync(path.dirname(out), { recursive: true })
          const args = [script, "--pptx", deck, "--images", images.join(","), "--out", out]
          const page = String(body.page || '').trim()
          if (page) args.push("--page", page)
          const child = spawn(cfg.pythonPath, args, {
            env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
            windowsHide: true,
          })
          const timer = setTimeout(() => { try { child.kill() } catch (_error) {} }, 180000)
          let outText = ''
          let errText = ''
          child.stdout.on('data', (chunk) => { outText += chunk.toString('utf8') })
          child.stderr.on('data', (chunk) => { errText += chunk.toString('utf8') })
          child.on("error", (error) => {
            clearTimeout(timer)
            reply(500, { ok: false, error: error.message })
          })
          child.on("exit", (code) => {
            clearTimeout(timer)
            if (code !== 0 || !fs.existsSync(out)) {
              return reply(500, { ok: false, error: (errText || outText || 'refill failed').slice(-300) })
            }
            return reply(200, { ok: true, out, detail: (outText || "").trim().slice(-200) })
          })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    // 成品后处理：补平滑（morph）+ 生成缺陷自检；保存 / 存草稿前由页面自动调用
    route({
      path: '/ppt-workbench/postfix',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error("body too large")
          }
          const body = JSON.parse(raw || '{}')
          const deck = path.resolve(String(body.pptx || ""))
          if (!/\.pptx$/i.test(deck)) return reply(400, { ok: false, error: '只支持 .pptx' })
          if (!fs.existsSync(deck)) return reply(404, { ok: false, error: 'missing' })
          const script = path.join(cfg.libraryRoot || DEFAULTS.libraryRoot, 'tools', 'postfix_deck.py')
          if (!fs.existsSync(script)) return reply(500, { ok: false, error: 'postfix_deck.py 缺失：' + script })
          const args = [script, "--pptx", deck]
          const expect = body.expect || {}
          if (Number(expect.pages) > 0) args.push('--expect-pages', String(Math.round(Number(expect.pages))))
          if (Number(expect.letters) > 0) args.push('--expect-letters', String(Math.round(Number(expect.letters))))
          const child = spawn(cfg.pythonPath, args, {
            env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
            windowsHide: true,
          })
          const timer = setTimeout(() => { try { child.kill() } catch (_error) {} }, 180000)
          let out = ''
          let err = ''
          child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
          child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
          child.on("error", (error) => {
            clearTimeout(timer)
            reply(500, { ok: false, error: error.message })
          })
          child.on("exit", (code) => {
            clearTimeout(timer)
            const lastLine = out.trim().split(/\r?\n/).pop() || ""
            let parsed = null
            try { parsed = JSON.parse(lastLine) } catch (_error) { parsed = null }
            if (code !== 0 || !parsed) {
              return reply(500, { ok: false, error: (err || out || 'postfix failed').slice(-300) })
            }
            return reply(200, parsed)
          })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      kind: 'exact',
      path: '/ppt-workbench/material-manifest',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') {
            reply(405, { ok: false, error: 'method not allowed' })
            return
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 2_000_000) throw new Error('request body too large')
          }
          const body = JSON.parse(raw || '{}')
          const manifest = body && body.manifest
          if (!manifest || typeof manifest !== 'object') {
            reply(400, { ok: false, error: 'invalid manifest' })
            return
          }
          const library = path.resolve(cfg.libraryRoot)
          const effectsRoot = path.join(library, 'effects')
          const effectDirs = fs.existsSync(effectsRoot)
            ? fs.readdirSync(effectsRoot, { withFileTypes: true }).filter((entry) => entry.isDirectory()).map((entry) => entry.name)
            : []
          const listFiles = (dir) => {
            try {
              return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
                const full = path.join(dir, entry.name)
                return entry.isDirectory() ? listFiles(full) : [full]
              }).slice(0, 80)
            } catch (_error) {
              return []
            }
          }
          const dirOfImage = (image) => {
            if (!image || typeof image !== 'string') return ''
            return path.dirname(path.dirname(image))
          }
          const effectBundle = (entry) => {
            const id = String(entry && entry.id || '').replace(/^效果/, '')
            const name = String(entry && entry.name || '')
            const dirName = effectDirs.find((dirName) => (
              (id && dirName.startsWith(id + '_')) || (name && dirName.includes(name))
            ))
            if (!dirName) return { ...entry, missing: '未找到效果目录' }
            const dir = path.join(effectsRoot, dirName)
            return {
              ...entry,
              dir,
              recipe: path.join(dir, 'recipe.md'),
              spec: path.join(dir, 'spec.json'),
              animations: path.join(dir, 'animations.json'),
              files: listFiles(dir),
            }
          }
          if (manifest.effect && typeof manifest.effect === 'object') manifest.effect = effectBundle(manifest.effect)
          if (manifest.free && manifest.free.effect) manifest.free.effect = effectBundle({ id: manifest.free.effect, name: manifest.free.effect })
          if (manifest.academic && manifest.academic.layout) {
            const dir = path.join(effectsRoot, 'academic', manifest.academic.layout)
            manifest.academic.dir = dir
            manifest.academic.spec = path.join(dir, 'spec.json')
            manifest.academic.files = listFiles(dir)
          }
          if (Array.isArray(manifest.splice)) {
            manifest.splice = manifest.splice.map((entry) => {
              if (entry && entry.type === 'motion') return effectBundle(entry)
              if (entry && entry.layout) {
                const dir = path.join(effectsRoot, 'academic', entry.layout)
                return { ...entry, dir, spec: path.join(dir, 'spec.json'), files: listFiles(dir) }
              }
              return entry
            })
          }
          if (Array.isArray(manifest.buildPages)) {
            const textDefaults = {}
            const textStyles = {}
            // styles.json 里 title/nav 的 preview 是历史绝对路径（指向旧工作区），textbox 是相对路径；
            // path.join(library, '…', 'C:\\…') 会拼成垃圾路径，所以绝对路径原样用，并补 preview-split/<id>.jpg 兜底。
            const resolveStylePreview = (kind, item) => {
              const raw = String(item.preview || '')
              if (!raw) return ''
              const direct = path.isAbsolute(raw) ? raw : path.join(library, 'text-tools', kind, raw)
              if (fs.existsSync(direct)) return direct
              for (const folder of ['preview-split', 'preview']) {
                for (const ext of ['.jpg', '.png']) {
                  const fallback = path.join(library, 'text-tools', kind, folder, String(item.id || '') + ext)
                  if (fs.existsSync(fallback)) return fallback
                }
              }
              return direct
            }
            for (const kind of ['textbox', 'title', 'nav']) {
              const file = path.join(library, 'text-tools', kind, 'styles.json')
              const reference = path.join(library, 'text-tools', kind, 'reference')
              try {
                const list = JSON.parse(fs.readFileSync(file, 'utf8'))
                for (const item of list) {
                  if (!item || !item.id) continue
                  const preview = resolveStylePreview(kind, item)
                  textDefaults[kind + '|' + item.id] = {
                    font: item.font || '',
                    sizePt: item.sizePt || null,
                    lineSpacing: item.lineSpacing || null,
                    preview,
                    source: item.defaultSource || file,
                  }
                  // 样式几何：让助手能直接复制原生形状，而不是拿 JPG 自己近似重画
                  const sourcePptx = (() => {
                    const raw = String(item.defaultSource || '')
                    const name = raw.indexOf('reference:') === 0 ? raw.slice('reference:'.length) : ''
                    if (!name) return ''
                    const candidate = path.join(reference, name)
                    return fs.existsSync(candidate) ? candidate : ''
                  })()
                  textStyles[kind + '|' + item.id] = {
                    preview,
                    sourcePptx,
                    // 分页样式集是一页一个样式，页号 = 编号里的数字（文框013 → 第 13 页）
                    page: Number((String(item.id).match(/(\d+)\s*$/) || [])[1]) || Number(item.page) || null,
                    shapeName: item.name || '',
                    // 导航的 bbox 在 styles.json 里是统一画布（1280×144），不是每个样式的实际厚度，
                    // 拿它做等比缩放会把导航压扁，所以导航只下发画布尺寸、不下发 bbox。
                    bbox: kind === 'nav'
                      ? null
                      : {
                        left: Number(item.left) || 0,
                        top: Number(item.top) || 0,
                        width: Number(item.width) || 0,
                        height: Number(item.height) || 0,
                      },
                    ...(kind === 'nav' ? { canvas: { width: 1280, height: 144 }, bboxNote: '水平导航：宽 1280、上端贴 y=0、厚度≥72；竖向导航：高 720、贴 x=0、厚度≥72；槽位只定厚度' } : {}),
                    textSample: item.textSample || '',
                  }
                }
              } catch (_error) { /* optional */ }
            }
            manifest.buildPages = manifest.buildPages.map((page) => ({
              ...page,
              navDefaults: page.nav ? textDefaults['nav|' + page.nav.id] || null : null,
              navStyle: page.nav ? textStyles['nav|' + page.nav.id] || null : null,
              parts: (page.parts || []).map((part) => {
                const defaults = textDefaults[part.kind + '|' + part.id] || null
                const style = textStyles[part.kind + '|' + part.id] || null
                const dir = dirOfImage(part.image || (style && style.preview) || '')
                return {
                  ...part,
                  // image 字段别再留空：优先样式预览图，其次部件自带图
                  image: part.image || (style && style.preview) || '',
                  defaults,
                  style,
                  ...(dir ? { dir, files: listFiles(dir) } : {}),
                }
              }),
            }))
          }
          const missing = []
          const collectMissing = (value, trail) => {
            if (Array.isArray(value)) return value.forEach((item, index) => collectMissing(item, trail + '[' + index + ']'))
            if (!value || typeof value !== 'object') return
            for (const [key, item] of Object.entries(value)) {
              if (['recipe', 'spec', 'animations', 'dir'].includes(key) && typeof item === 'string' && item && !fs.existsSync(item)) {
                missing.push({ path: item, trail: trail + '.' + key })
              }
              if (item && typeof item === 'object') collectMissing(item, trail + '.' + key)
            }
          }
          collectMissing(manifest, 'manifest')
          manifest.missing = missing

          // ---- 素材预检：文件存在性 + 图片尺寸 vs 图形框宽高比 ----
          // 目的：把“图进 4:1 框会被裁掉 60%”这类问题在发起时就报出来，而不是生成完才发现。
          const imageHeaderSize = (file) => {
            let fd
            try {
              fd = fs.openSync(file, 'r')
              const buf = Buffer.alloc(64 * 1024)
              const read = fs.readSync(fd, buf, 0, buf.length, 0)
              const b = buf.subarray(0, read)
              if (b.length > 24 && b.readUInt32BE(0) === 0x89504e47) {
                return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) }
              }
              if (b.length > 4 && b[0] === 0xff && b[1] === 0xd8) {
                let i = 2
                while (i + 9 < b.length) {
                  if (b[i] !== 0xff) { i += 1; continue }
                  const marker = b[i + 1]
                  if (marker === 0xd8 || marker === 0xd9 || (marker >= 0xd0 && marker <= 0xd7)) { i += 2; continue }
                  const len = b.readUInt16BE(i + 2)
                  if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
                    return { height: b.readUInt16BE(i + 5), width: b.readUInt16BE(i + 7) }
                  }
                  i += 2 + len
                }
              }
            } catch (_error) {
              return null
            } finally {
              if (fd !== undefined) {
                try { fs.closeSync(fd) } catch (_error) { /* ignore */ }
              }
            }
            return null
          }
          const splitPaths = (text) => String(text || '')
            .split(/[\r\n;,]+/)
            .map((item) => item.trim())
            .filter(Boolean)
          const round2 = (value) => Math.round(value * 100) / 100
          const preflight = { ok: true, materials: [], frames: [], warnings: [] }
          const pages = Array.isArray(manifest.buildPages) ? manifest.buildPages : []
          for (const page of pages) {
            const pageIndex = page.index || 0
            const frames = (Array.isArray(page.slotPlan) ? page.slotPlan : [])
              .filter((slot) => slot && slot.role === '图形框' && slot.w > 0 && slot.h > 0)
            frames.forEach((slot, index) => {
              preflight.frames.push({
                page: pageIndex,
                index: index + 1,
                x: slot.x, y: slot.y, w: slot.w, h: slot.h,
                aspect: round2(slot.w / slot.h),
              })
            })
            const paths = [...splitPaths(page.materials), ...splitPaths(manifest.materials)]
            for (const item of paths) {
              const abs = path.resolve(item)
              if (!fs.existsSync(abs)) {
                preflight.ok = false
                preflight.materials.push({ page: pageIndex, path: abs, exists: false })
                preflight.warnings.push({
                  code: 'missing_material',
                  page: pageIndex,
                  message: '素材不存在：' + abs,
                })
                continue
              }
              const entry = { page: pageIndex, path: abs, exists: true, kind: 'file' }
              const size = /\.(png|jpe?g|webp|bmp)$/i.test(abs) ? imageHeaderSize(abs) : null
              if (size && size.width > 0 && size.height > 0) {
                entry.kind = 'image'
                entry.width = size.width
                entry.height = size.height
                entry.aspect = round2(size.width / size.height)
              }
              preflight.materials.push(entry)
            }
            const imageAspects = preflight.materials
              .filter((item) => item.page === pageIndex && item.kind === 'image')
              .map((item) => item.aspect)
            if (frames.length > 0 && imageAspects.length === 0) {
              preflight.warnings.push({
                code: 'no_image',
                page: pageIndex,
                message: '第 ' + pageIndex + ' 页有 ' + frames.length + ' 个图形框，但没有可用图片',
              })
            }
            for (const frame of preflight.frames.filter((row) => row.page === pageIndex)) {
              if (imageAspects.length === 0) continue
              // 取最接近这张框比例的图，算 cover 裁切后的保留比例
              let bestKeep = 0
              for (const aspect of imageAspects) {
                const keep = aspect > frame.aspect ? frame.aspect / aspect : aspect / frame.aspect
                if (keep > bestKeep) bestKeep = keep
              }
              if (bestKeep < 0.55) {
                preflight.ok = false
                preflight.warnings.push({
                  code: 'aspect_crop',
                  page: pageIndex,
                  frame: frame.index,
                  keep: round2(bestKeep),
                  message: '第 ' + pageIndex + ' 页图形框 #' + frame.index + '（' + frame.w + '×' + frame.h
                    + '，比例 ' + frame.aspect + ':1）即使选最合适的图，cover 裁切后只剩约 '
                    + Math.round(bestKeep * 100) + '% 画面',
                })
              }
            }
          }
          manifest.preflight = preflight

          const root = path.join(cfg.workspaceRoot, 'free', 'manifests')
          fs.mkdirSync(root, { recursive: true })
          const stamp = new Date().toISOString().replace(/[:.]/g, '-')
          const target = path.join(root, 'material-manifest-' + stamp + '.json')
          fs.writeFileSync(target, JSON.stringify(manifest, null, 2), 'utf8')
          reply(200, { ok: true, path: target })
        } catch (error) {
          reply(500, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    // 运行沉淀：每轮结束写一行，面板读最近 N 次，用来发现“变慢了 / 某个工具总失败”
    route({
      kind: 'exact',
      path: '/ppt-workbench/run-stats',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        const file = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench', 'runs.jsonl')
        const readLines = () => {
          try {
            return fs.readFileSync(file, 'utf8').split(/\r?\n/).filter(Boolean)
          } catch (_error) {
            return []
          }
        }
        try {
          if (request.method === 'GET' || request.method === 'HEAD') {
            const url = new URL(request.url, 'http://127.0.0.1')
            const limit = Math.max(1, Math.min(50, Number(url.searchParams.get('limit')) || 10))
            const items = readLines().slice(-limit).reverse()
              .map((line) => {
                try { return JSON.parse(line) } catch (_error) { return null }
              })
              .filter(Boolean)
            reply(200, { ok: true, items })
            return
          }
          if (request.method !== 'POST') {
            reply(405, { ok: false, error: 'method not allowed' })
            return
          }
          let raw = ''
          for await (const chunk of request) {
            raw += chunk
            if (raw.length > 200000) {
              reply(413, { ok: false, error: 'body too large' })
              return
            }
          }
          const input = JSON.parse(raw || '{}')
          const record = {
            at: new Date().toISOString(),
            sessionId: String(input.sessionId || ''),
            mode: String(input.mode || ''),
            freePath: String(input.freePath || ''),
            elapsedMs: Number(input.elapsedMs) || 0,
            toolCalls: Number(input.toolCalls) || 0,
            toolTotalMs: Number(input.toolTotalMs) || 0,
            waitMs: Number(input.waitMs) || 0,
            failures: Number(input.failures) || 0,
            renders: Number(input.renders) || 0,
            stages: Array.isArray(input.stages) ? input.stages.slice(0, 8) : [],
            product: String(input.product || ''),
          }
          const lines = readLines()
          lines.push(JSON.stringify(record))
          fs.mkdirSync(path.dirname(file), { recursive: true })
          fs.writeFileSync(file, lines.slice(-500).join('\n') + '\n', 'utf8')
          reply(200, { ok: true })
        } catch (error) {
          reply(500, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    route({
      path: '/ppt-workbench/freekit',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const encoded = String(url.searchParams.get('payload') || '')
          const payload = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const op = String(payload.op || '')
          const script = path.join(import.meta.dirname, '..', 'tools', 'free_kit.py')
          if (!fs.existsSync(script)) return json(500, { ok: false, error: 'free_kit.py 缺失（插件 tools/ 下应有该文件）' })
          const allowedOps = ['list', 'shape', 'render', 'recolor', 'text', 'place', 'merge', 'fill', 'new', 'add']
          if (!allowedOps.includes(op)) return json(400, { ok: false, error: 'operation not allowed' })
          const mustInside = (value, label) => {
            const target = path.resolve(String(value || ''))
            if (!inside(target, workspace)) throw new Error(label + ' 必须在工作区内')
            return target
          }
          const fileInside = (value, label) => {
            const raw = String(value || '').trim()
            const target = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(workspace, raw)
            if (!allowedFile(target)) throw new Error(label + ' 不在允许目录')
            return target
          }
          const args = [script, op]
          let cwd = path.join(workspace, 'tmp', 'freekit')
          if (op === 'list') {
            // read-only catalog
          } else if (op === 'new') {
            const theme = String(payload.theme || '').trim()
            if (!theme || /[\\/:*?"<>|]/.test(theme) || theme.includes('..')) throw new Error('主题名不合法')
            args.push(theme)
          } else if (op === 'add') {
            const ws = path.resolve(String(payload.workspace || ''))
            if (!inside(ws, path.join(workspace, 'free'))) throw new Error('工作区必须在 default-workspace/free 下')
            const effect = String(payload.effect || '').trim()
            if (!/^[0-9A-Za-z_-]+$/.test(effect)) throw new Error('效果编号不合法')
            args.push(ws, effect)
          } else if (op === 'shape') {
            const image = fileInside(payload.image, '图片')
            const kind = String(payload.kind || 'cut')
            const width = Math.max(32, Math.min(4000, Number(payload.width) || 900))
            const height = Math.max(32, Math.min(4000, Number(payload.height) || 600))
            cwd = path.join(workspace, 'tmp', 'freekit', 'shape')
            args.push(image, kind, String(width), String(height))
          } else if (op === 'render') {
            const file = fileInside(payload.file, '文件')
            const pages = String(payload.pages || '').replace(/[^0-9,]/g, '')
            const outdir = payload.outdir ? mustInside(payload.outdir, '输出目录') : path.join(workspace, 'tmp', 'freekit', 'render')
            args.push(file)
            if (pages) args.push(pages)
            args.push('--out', outdir)
          } else if (op === 'recolor') {
            const ws = mustInside(payload.workspace, '工作区')
            const name = String(payload.file || '')
            if (!/\.pptx$/i.test(name)) throw new Error('文件必须是 pptx')
            const palette = String(payload.palette || '学术蓝')
            args.push(ws, name, palette)
          } else if (op === 'text') {
            const file = fileInside(payload.file, '文件')
            const pairs = Array.isArray(payload.pairs) ? payload.pairs : []
            if (pairs.length === 0) throw new Error('至少一组 old=new')
            args.push(file, ...pairs.map((pair) => String(pair)))
          } else if (op === 'place') {
            const ws = mustInside(payload.workspace, '工作区')
            const file = String(payload.file || '')
            const page = Math.max(1, Number(payload.page) || 1)
            const image = fileInside(payload.image, '图片')
            const x = Number(payload.x) || 2
            const y = Number(payload.y) || 2
            const w = Math.max(0.5, Number(payload.width) || 10)
            const h = payload.height ? Math.max(0.5, Number(payload.height)) : ''
            args.push(ws, file, String(page), image, String(x), String(y), String(w))
            if (h) args.push(String(h))
          } else if (op === 'merge') {
            const ws = mustInside(payload.workspace, '工作区')
            const target = String(payload.target || '')
            const sources = Array.isArray(payload.sources) ? payload.sources.map((item) => String(item).trim()).filter(Boolean) : []
            if (!target || sources.length === 0) throw new Error('目标与来源不能为空')
            args.push(ws, target, ...sources)
            if (payload.fixSeams === true) args.push('--fix-seams')
          } else if (op === 'fill') {
            const ws = mustInside(payload.workspace, '工作区')
            const template = String(payload.file || '').trim()
            let content = String(payload.content || '').trim()
            if (!template) throw new Error('模板不能为空')
            if (!content && payload.contentJson && typeof payload.contentJson === 'object') {
              const tmp = path.join(workspace, 'tmp', 'freekit', 'fill-' + Date.now() + '.json')
              fs.mkdirSync(path.dirname(tmp), { recursive: true })
              fs.writeFileSync(tmp, JSON.stringify(payload.contentJson), 'utf8')
              content = tmp
            }
            if (!content) throw new Error('内容 JSON 不能为空')
            if (!/\.pptx$/i.test(template)) throw new Error('模板必须是 pptx')
            if (!/\.json$/i.test(content)) throw new Error('内容必须是 json')
            args.push(ws, template, content)
          }
          fs.mkdirSync(cwd, { recursive: true })
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, args, {
              cwd,
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8', FREE_WS: path.join(workspace, 'free') },
              windowsHide: true,
            })
            let stdout = ''
            let stderr = ''
            const timer = setTimeout(() => child.kill(), 300000)
            child.stdout.on('data', (chunk) => { stdout += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { stderr += chunk.toString('utf8') })
            child.on('error', (error) => {
              clearTimeout(timer)
              resolve({ code: -1, stdout, stderr: error.message })
            })
            child.on('close', (code) => {
              clearTimeout(timer)
              resolve({ code: code ?? -1, stdout, stderr })
            })
          })
          return json(200, {
            ok: result.code === 0,
            code: result.code,
            stdout: result.stdout.slice(-12000),
            stderr: result.stderr.slice(-4000),
            cwd,
          })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/open',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const requested = path.resolve(String(url.searchParams.get('path') || ''))
          if (!allowedFile(requested) || !/\.pptx$/i.test(requested)) {
            return json(400, { ok: false, error: 'path not allowed' })
          }
          const target = recoverProjectPptx(requested) || requested
          if (!fs.existsSync(target)) {
            return json(404, { ok: false, error: 'file missing: ' + target })
          }
          const powerpoints = [
            cfg.powerPointExe,
            process.env.POWERPNT_EXE,
            'C:\\Program Files\\Microsoft Office\\Root\\Office16\\POWERPNT.EXE',
            'C:\\Program Files\\Microsoft Office\\root\\Office16\\POWERPNT.EXE',
            'C:\\Program Files (x86)\\Microsoft Office\\root\\Office16\\POWERPNT.EXE',
          ].filter(Boolean)
          const exe = powerpoints.find((item) => fs.existsSync(item)) || 'powerpnt.exe'
          const child = spawn(fs.existsSync(exe) ? exe : 'powerpnt.exe', [target], {
            detached: true,
            stdio: 'ignore',
            windowsHide: false,
          })
          child.unref()
          return json(200, { ok: true })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/preview',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const target = path.resolve(String(url.searchParams.get('path') || ''))
          if (!allowedFile(target) || !/\.(?:png|jpe?g)$/i.test(target) || !fs.existsSync(target)) {
            try {
              const logDir = path.join(HOME, '.dsh', 'ppt-effects-workbench')
              fs.mkdirSync(logDir, { recursive: true })
              fs.appendFileSync(path.join(logDir, 'preview-errors.log'),
                new Date().toISOString() + ' 400 ' + target
                + ' allowed=' + allowedFile(target)
                + ' exists=' + fs.existsSync(target) + '\n', 'utf8')
            } catch (_ignored) { /* ignore */ }
            return json(400, { ok: false, error: 'path not allowed' })
          }
          const type = /\.png$/i.test(target) ? 'image/png' : 'image/jpeg'
          return new Response(fs.readFileSync(target), { headers: { 'content-type': type } })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // DSH 小鲸娘：从已安装的 dsh-whale-widget 读取；不把未授权美术素材复制进插件仓库。
    route({
      path: '/ppt-workbench/mascot/dsh',
      resource: async () => {
        try {
          const file = findMascotImage()
          if (!file) return json(404, { ok: false, error: 'mascot image not found' })
          const ext = path.extname(file).toLowerCase()
          const type = ext === '.png' ? 'image/png'
            : (ext === '.jpg' || ext === '.jpeg') ? 'image/jpeg'
              : ext === '.webp' ? 'image/webp' : 'image/svg+xml'
          return new Response(fs.readFileSync(file), {
            headers: { 'content-type': type, 'cache-control': 'no-store' },
          })
        } catch (error) {
          return json(500, { ok: false, error: error && error.message ? error.message : String(error) })
        }
      },
    })

    // 相对预览图：workspace/free/<rel>，客户端不再写死绝对路径（换机器可移植）
    route({
      path: '/ppt-workbench/free-shot',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const rel = String(url.searchParams.get('rel') || '').replace(/\\/g, '/')
          const root = path.join(workspace, 'free')
          const target = path.resolve(root, rel)
          if (!inside(target, root) || !/\.(?:png|jpe?g)$/i.test(target) || !fs.existsSync(target)) {
            return json(404, { ok: false, error: 'shot not found' })
          }
          const type = /\.png$/i.test(target) ? 'image/png' : 'image/jpeg'
          return new Response(fs.readFileSync(target), { headers: { 'content-type': type } })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 动效视频（人工用 PowerPoint 导出）：workspace/free 下的 mp4/webm
    route({
      path: '/ppt-workbench/free-media',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const rel = String(url.searchParams.get('rel') || '').replace(/\\/g, '/')
          const root = path.join(workspace, 'free')
          const target = path.resolve(root, rel)
          if (!inside(target, root) || !/\.(?:mp4|webm)$/i.test(target) || !fs.existsSync(target)) {
            return json(404, { ok: false, error: 'media not found' })
          }
          const type = /\.webm$/i.test(target) ? 'video/webm' : 'video/mp4'
          return new Response(fs.readFileSync(target), {
            headers: { 'content-type': type, 'accept-ranges': 'bytes', 'cache-control': 'no-cache' },
          })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 页级编辑台：按需启动本机服务（127.0.0.1 随机端口），同一文件复用实例
    route({
      path: '/ppt-workbench/page-editor-open',
      handler: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const file = path.resolve(String(url.searchParams.get('path') || ''))
          if (!file || path.extname(file).toLowerCase() !== '.pptx' || !fs.existsSync(file)) {
            return json(400, { ok: false, error: '文件不存在或不是 .pptx：' + file })
          }
          const roots = [workspace, cfg.desktopDir].filter(Boolean).map((item) => path.resolve(item))
          if (!roots.some((root) => inside(file, root))) {
            return json(403, { ok: false, error: '只允许编辑工作区或桌面成品目录里的文件；效果库参考件只读，不在这里编辑' })
          }
          const existing = pageEditorServers.get(file)
          if (existing && existing.child.exitCode === null) {
            return json(200, { ok: true, url: existing.url, reused: true })
          }
          const script = path.join(import.meta.dirname, '..', 'tools', 'page_editor_server.py')
          const child = spawn(cfg.pythonPath, ['-u', script, '--pptx', file, '--port', '0', '--no-open'], {
            env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
            windowsHide: true,
            stdio: ['ignore', 'pipe', 'pipe'],
          })
          const address = await new Promise((resolve, reject) => {
            let output = ''
            let settled = false
            const timer = setTimeout(() => {
              if (settled) return
              settled = true
              try { child.kill() } catch { /* ignore */ }
              reject(new Error('编辑器启动超时（20s）'))
            }, 20000)
            const finish = (value, error) => {
              if (settled) return
              settled = true
              clearTimeout(timer)
              if (error) reject(error)
              else resolve(value)
            }
            child.stdout.on('data', (chunk) => {
              output += chunk.toString('utf8')
              const matched = output.match(/http:\/\/127\.0\.0\.1:\d+\//)
              if (matched) finish(matched[0])
            })
            child.stderr.on('data', (chunk) => { output += chunk.toString('utf8') })
            child.on('error', (error) => finish('', error))
            child.on('exit', (code) => finish('', new Error('编辑器进程退出（' + code + '）：' + output.slice(-300))))
          })
          pageEditorServers.set(file, { child, url: address })
          child.on('exit', () => {
            const current = pageEditorServers.get(file)
            if (current && current.child === child) pageEditorServers.delete(file)
          })
          child.unref()
          return json(200, { ok: true, url: address })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 自由创作组合稿：起页级编辑器（组合模式），同 run 复用实例
    route({
      path: '/ppt-workbench/compose-open',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const run = String(url.searchParams.get('run') || '').trim()
          if (!/^[A-Za-z0-9_-]{1,64}$/.test(run)) {
            return json(400, { ok: false, error: 'run 只允许字母、数字、下划线、短横线' })
          }
          const modeName = String(url.searchParams.get('mode') || '创制') === '修改' ? '修改' : '创制'
          const source = String(url.searchParams.get('source') || '').trim()
          const effect = String(url.searchParams.get('effect') || '').trim().slice(0, 40)
          if (source) {
            const resolved = path.resolve(source)
            if (!/\.pptx$/i.test(resolved) || !fs.existsSync(resolved)) {
              return json(400, { ok: false, error: '原稿不存在或不是 pptx：' + resolved })
            }
            if (![workspace, desktop].some((root) => inside(resolved, root))) {
              return json(403, { ok: false, error: '原稿必须在工作区或桌面成品目录里' })
            }
          }
          const existing = composeServers.get(run)
          if (existing && existing.child.exitCode === null) {
            return json(200, { ok: true, url: existing.url, reused: true })
          }
          const script = path.join(import.meta.dirname, '..', 'tools', 'page_editor_server.py')
          const base = ['-u', script, '--compose', '--run', run, '--mode', modeName,
            '--workspace', workspace, '--no-open']
          if (source) base.push('--source', path.resolve(source))
          if (effect) base.push('--effect', effect)
          // 固定端口 + 立刻返回 URL：不解析 stdout，避免宿主等待管道导致前端一直转圈
          let seed = 0
          for (const ch of run) seed = (seed * 31 + ch.charCodeAt(0)) % 1000
          let started = null
          for (let attempt = 0; attempt < 6 && !started; attempt += 1) {
            const port = 38700 + ((seed + attempt * 37) % 200)
            const child = spawn(cfg.pythonPath, [...base, '--port', String(port)], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
              stdio: ['ignore', 'pipe', 'pipe'],
            })
            const ok = await new Promise((resolve) => {
              let settled = false
              const timer = setTimeout(() => {
                if (settled) return
                settled = true
                resolve(true)
              }, 1400)
              child.on('exit', (code) => {
                if (settled) return
                settled = true
                clearTimeout(timer)
                resolve(false)
              })
              child.on('error', () => {
                if (settled) return
                settled = true
                clearTimeout(timer)
                resolve(false)
              })
            })
            if (ok) {
              started = { child, url: 'http://127.0.0.1:' + port + '/' }
            } else {
              try { child.kill() } catch { /* ignore */ }
            }
          }
          if (!started) return json(500, { ok: false, error: '编辑器端口都被占用，换个组合稿编号再试' })
          composeServers.set(run, { child: started.child, url: started.url })
          started.child.on('exit', () => {
            const current = composeServers.get(run)
            if (current && current.child === started.child) composeServers.delete(run)
          })
          started.child.unref()
          return json(200, { ok: true, url: started.url })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 组合稿状态（读 compose.json，只读）
    route({
      path: '/ppt-workbench/compose',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const run = String(url.searchParams.get('run') || '')
          if (!/^[A-Za-z0-9_-]{1,64}$/.test(run)) return json(400, { ok: false, error: 'bad run' })
          const file = path.join(workspace, 'free', 'compose', run, 'compose.json')
          if (!fs.existsSync(file)) return json(200, { ok: true, compose: null })
          return json(200, { ok: true, compose: JSON.parse(fs.readFileSync(file, 'utf8')) })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 版面体检：跑学术版面 + 结构检查，返回汇总（只读）
    route({
      path: '/ppt-workbench/layout-check',
      handler: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const file = path.resolve(String(url.searchParams.get('path') || ''))
          if (!file || path.extname(file).toLowerCase() !== '.pptx' || !fs.existsSync(file)) {
            return json(400, { ok: false, error: '文件不存在或不是 .pptx' })
          }
          const roots = [workspace, cfg.desktopDir].filter(Boolean).map((item) => path.resolve(item))
          if (!roots.some((root) => inside(file, root))) {
            return json(403, { ok: false, error: '只允许检查工作区或桌面成品目录里的文件' })
          }
          const stamp = crypto.createHash('sha1')
            .update(file + ':' + fs.statSync(file).mtimeMs).digest('hex').slice(0, 12)
          const out = path.join(workspace, 'tmp', 'layout-check', stamp)
          fs.mkdirSync(out, { recursive: true })
          const run = (script, extra = []) => new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, ['-u', path.join(import.meta.dirname, '..', 'tools', script),
              file, '--out', out, ...extra], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
              windowsHide: true,
            })
            let output = ''
            child.stdout.on('data', (chunk) => { output += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { output += chunk.toString('utf8') })
            child.on('close', (code) => resolve({ code, output }))
          })
          await run('academic_layout_check.py')
          await run('academic_structure_check.py')
          await run('academic_visual_check.py', ['--no-render'])
          const read = (name) => {
            try { return JSON.parse(fs.readFileSync(path.join(out, name), 'utf8')) } catch { return null }
          }
          const layout = read('academic-layout-check.json')
          const structure = read('academic-structure-check.json')
          const visual = read('academic-visual-check.json')
          const sum = (value) => (value && value.summary) || { blocker: 0, warn: 0 }
          const a = sum(layout)
          const b = sum(structure)
          const c = sum(visual)
          return json(200, {
            ok: true, dir: out,
            blocker: (a.blocker || 0) + (b.blocker || 0) + (c.blocker || 0),
            warn: (a.warn || 0) + (b.warn || 0) + (c.warn || 0),
            layout: layout ? { blocker: a.blocker, warn: a.warn, pages: layout.pages.length } : null,
            structure: structure ? { blocker: b.blocker, warn: b.warn, pages: structure.pages } : null,
            visual: visual ? { blocker: c.blocker, warn: c.warn, pages: layout ? layout.pages.length : 0 } : null,
          })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 换图分组检查：成品旁边有 <stem>.image-groups.json 时跑 check_image_groups，FAIL 不允许保存
    route({
      path: '/ppt-workbench/group-check',
      handler: async (request, response) => {
        const reply = (value) => {
          response.writeHead(200, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const file = url.searchParams.get('path') || ''
          if (!file || !fs.existsSync(file)) return reply({ ok: false, error: '文件不存在：' + file })
          const sidecar = file.replace(/\.pptx$/i, '') + '.image-groups.json'
          const library = cfg.libraryRoot || DEFAULTS.libraryRoot
          let generated = false
          if (!fs.existsSync(sidecar)) {
            generated = await new Promise((resolve) => {
              const child = spawn(cfg.pythonPath, [path.join(library, 'tools', 'build_groups_for_pptx.py'), '--pptx', file], {
                env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }, windowsHide: true,
              })
              let out = ''
              child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
              child.stderr.on('data', (chunk) => { out += chunk.toString('utf8') })
              child.on('exit', (code) => resolve(code === 0 && fs.existsSync(sidecar)))
              child.on('error', () => resolve(false))
            })
            if (!generated) return reply({ ok: true, skipped: true, reason: '成品里没有可识别的图片槽' })
          }
          const result = await new Promise((resolve) => {
            const child = spawn(cfg.pythonPath, [path.join(library, 'tools', 'check_image_groups.py'), '--pptx', file, '--groups', sidecar, '--ir'], {
              env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }, windowsHide: true,
            })
            let out = ''
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.on('exit', (code) => resolve({ code, out }))
            child.on('error', (error) => resolve({ code: -1, out: error.message }))
          })
          const text = result.out.trim()
          const ok = result.code === 0 && !/FAIL|不一致|错误/i.test(text)
          return reply({ ok, skipped: false, generated, detail: text.slice(-600) })
        } catch (error) {
          return reply({ ok: false, error: error.message })
        }
      },
    })

    // 保存前校验：用 PowerPoint COM 静默打开一次，打不开就不让存（OPC 通过但 PowerPoint 可能仍报损坏）
    route({
      path: '/ppt-workbench/verify-open',
      handler: async (request, response) => {
        const reply = (value) => {
          response.writeHead(200, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const file = url.searchParams.get('path') || ''
          if (!file || !fs.existsSync(file)) return reply({ ok: false, error: '文件不存在：' + file })
          const escaped = String(file).replace(/'/g, "''")
          const script = [
            "$ErrorActionPreference = 'Stop'",
            "$app = New-Object -ComObject PowerPoint.Application",
            "try {",
            "  $p = $app.Presentations.Open('" + escaped + "', $true, $false, $false)",
            "  Write-Output ('OK ' + $p.Slides.Count)",
            "  $p.Close()",
            "} catch {",
            "  Write-Output ('ERR ' + $_.Exception.Message)",
            "} finally {",
            "  $app.Quit()",
            "}",
          ].join('\n')
          const encoded = Buffer.from(script, 'utf16le').toString('base64')
          const result = await new Promise((resolve) => {
            const child = spawn('powershell.exe', ['-NoProfile', '-EncodedCommand', encoded], { windowsHide: true })
            let out = ''
            child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.stderr.on('data', (chunk) => { out += chunk.toString('utf8') })
            child.on('exit', () => resolve(out.trim()))
            child.on('error', (error) => resolve('ERR ' + error.message))
          })
          const ok = /^OK\s+(\d+)/m.test(result)
          const slides = (result.match(/^OK\s+(\d+)/m) || [])[1]
          const error = (result.match(/^ERR\s+(.+)$/m) || [])[1]
          return reply({ ok, slides: slides ? Number(slides) : 0, error: error || (ok ? '' : result.slice(-300)) })
        } catch (error) {
          return reply({ ok: false, error: error.message })
        }
      },
    })

    // 图片预检：格式/尺寸/透明通道，加入时就能发现 HEIC、损坏、画幅问题
    route({
      path: '/ppt-workbench/image-preflight',
      handler: async (request, response) => {
        const reply = (value) => {
          response.writeHead(200, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply({ ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) raw += chunk.toString('utf8')
          const body = JSON.parse(raw || '{}')
          const files = (Array.isArray(body.files) ? body.files : []).slice(0, 40)
          const library = cfg.libraryRoot || DEFAULTS.libraryRoot
          const results = []
          for (const file of files) {
            const result = await new Promise((resolve) => {
              const child = spawn(cfg.pythonPath, [path.join(library, 'tools', 'prepare_image.py'), '--image', String(file)], {
                env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }, windowsHide: true,
              })
              let out = ''
              child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
              child.on('exit', () => {
                try { resolve(JSON.parse(out.trim().split(/\r?\n/).pop() || '{}')) }
                catch (_error) { resolve({ ok: false, error: '预检失败：' + out.slice(-200) }) }
              })
              child.on('error', (error) => resolve({ ok: false, error: error.message }))
            })
            results.push({ file, ...result })
          }
          const bad = results.filter((item) => !item.ok)
          return reply({ ok: bad.length === 0, results, bad: bad.length })
        } catch (error) {
          return reply({ ok: false, error: error.message })
        }
      },
    })

    // 素材预览：按素材名 + 页号直接取 free/previews/<素材名>/pNN.jpg（不依赖客户端绝对路径）
    route({
      path: '/ppt-workbench/material-preview',
      handler: async (request, response) => {
        const url = new URL(request.url, 'http://127.0.0.1')
        const name = String(url.searchParams.get('name') || '').replace(/[\\/:*?"<>|]/g, '')
        const page = Math.max(1, Math.round(Number(url.searchParams.get('page') || 1)))
        const dir = path.join(workspace, 'free', 'previews', name)
        if (!name || !fs.existsSync(dir)) {
          response.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' })
          return response.end('not found')
        }
        const files = fs.readdirSync(dir).filter((file) => /^p\d+\.(jpg|png)$/i.test(file)).sort()
        const wanted = 'p' + String(page).padStart(2, '0')
        let target = path.join(dir, wanted + '.jpg')
        if (!fs.existsSync(target)) target = path.join(dir, wanted + '.png')
        if (!fs.existsSync(target)) target = files[page - 1] ? path.join(dir, files[page - 1]) : ''
        if (!target || !fs.existsSync(target)) {
          response.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' })
          return response.end('not found')
        }
        const type = target.toLowerCase().endsWith('.png') ? 'image/png' : 'image/jpeg'
        response.writeHead(200, { 'content-type': type, 'cache-control': 'no-cache' })
        fs.createReadStream(target).pipe(response)
      },
    })

    // 内容稿台账：确认过的逐页文字/数字/来源，改动只复查受影响页
    // 交付检查卡：把平滑/占位/字母、图文重叠、清单核对接成一张报告（带规则版本）
    route({
      path: '/ppt-workbench/delivery-report',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        const runPython = (script, args, timeout) => new Promise((resolve) => {
          const child = spawn(cfg.pythonPath, [script, ...args], {
            env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
            windowsHide: true,
          })
          let out = ''
          let err = ''
          const timer = setTimeout(() => { try { child.kill() } catch (_error) {} }, timeout || 240000)
          child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
          child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
          child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out, err: error.message }) })
          child.on('exit', (code) => { clearTimeout(timer); resolve({ code, out, err }) })
        })
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 200000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          const deck = path.resolve(String(body.pptx || ''))
          if (!fs.existsSync(deck)) return reply(404, { ok: false, error: 'missing' })
          const library = cfg.libraryRoot || DEFAULTS.libraryRoot
          const ruleVersion = '2026-11-28'
          const checks = []

          const postfix = await runPython(path.join(library, 'tools', 'postfix_deck.py'),
            ['--pptx', deck].concat(
              Number(body.expect && body.expect.pages) > 0 ? ['--expect-pages', String(Math.round(Number(body.expect.pages)))] : [],
              Number(body.expect && body.expect.letters) > 0 ? ['--expect-letters', String(Math.round(Number(body.expect.letters)))] : [],
            ), 240000)
          let postfixData = null
          const line = postfix.out.trim().split(/\r?\n/).pop() || ''
          try { postfixData = JSON.parse(line) } catch (_error) { postfixData = null }
          const postfixErrors = (postfixData && postfixData.errors) || []
          checks.push({
            id: 'postfix',
            title: '平滑 / 占位 / 字母数',
            status: postfix.code === 0 && postfixData && postfixData.ok ? 'PASS' : 'FAIL',
            detail: postfixData
              ? (postfixErrors.length ? postfixErrors.map((item) => item.message).join('；') : ('补平滑 ' + (postfixData.morphAdded || 0) + ' 页'))
              : ((postfix.err || postfix.out || 'postfix 失败').slice(-300)),
          })

          const slots = await runPython(path.join(import.meta.dirname, '..', 'tools', 'check_slots.py'),
            ['--pptx', deck], 120000)
          checks.push({
            id: 'slots',
            title: '图文重叠',
            status: slots.code === 0 ? 'PASS' : 'FAIL',
            detail: (slots.out || slots.err || '').trim().split(/\r?\n/).slice(-2).join(' / ').slice(0, 300),
          })

          if (body.manifest && fs.existsSync(path.resolve(String(body.manifest)))) {
            const pages = (Array.isArray(body.pages) ? body.pages : []).map((n) => Number(n)).filter((n) => n > 0)
            const planArgs = [deck, '--manifest', path.resolve(String(body.manifest))]
            if (pages.length) planArgs.push('--pages', pages.join(','))
            else planArgs.push('--all')
            const plan = await runPython(path.join(import.meta.dirname, '..', 'tools', 'check_against_plan.py'), planArgs, 240000)
            checks.push({
              id: 'plan',
              title: '清单核对' + (pages.length ? '（受影响页）' : ''),
              status: plan.code === 0 ? 'PASS' : 'FAIL',
              detail: (plan.out || plan.err || '').trim().split(/\r?\n/).slice(-2).join(' / ').slice(0, 300),
            })
          }

          // 图片分组：成品旁有 *.image-groups.json / image-groups*.json 时校验同组同图
          const deckDir = path.dirname(deck)
          let groupFile = ''
          for (const name of fs.readdirSync(deckDir)) {
            if (/\.image-groups\.json$/.test(name) || /^image-groups(\.[^/]+)?\.json$/.test(name)) {
              groupFile = path.join(deckDir, name)
              break
            }
          }
          if (!groupFile && body.groups && fs.existsSync(path.resolve(String(body.groups)))) {
            groupFile = path.resolve(String(body.groups))
          }
          if (groupFile) {
            const groupCheck = await runPython(path.join(library, 'tools', 'check_image_groups.py'),
              ['--pptx', deck, '--groups', groupFile], 120000)
            const groupOut = (groupCheck.out || groupCheck.err || '').trim().split(/\r?\n/).slice(-2).join(' / ')
            checks.push({
              id: 'imageGroups',
              title: '图片分组（同组同图）',
              status: groupCheck.code === 0 ? 'PASS' : 'FAIL',
              detail: groupOut.slice(0, 300),
            })
          }

          // 结构报告：页数、标题数、正文块数（修改模式的改稿依据）
          const structure = await runPython(path.join(import.meta.dirname, '..', 'tools', 'analyze_text_structure.py'),
            ['--pptx', deck, '--brief'], 120000)
          if (structure.code === 0) {
            const lines = (structure.out || '').trim().split(/\r?\n/).filter(Boolean)
            const titles = lines.filter((line) => /标题：\s*[^|\s]/.test(line)).length
            checks.push({
              id: 'structure',
              title: '结构报告',
              status: 'PASS',
              detail: lines.length + ' 页 / 有标题 ' + titles + ' 页',
            })
          }

          const failed = checks.filter((item) => item.status !== 'PASS')
          return reply(200, {
            ok: failed.length === 0,
            ruleVersion,
            pages: (postfixData && postfixData.pages) || null,
            morphAdded: (postfixData && postfixData.morphAdded) || 0,
            checks,
            failed: failed.map((item) => item.title + '：' + item.detail),
          })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/page-spec',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const dir = path.join(workspace, 'free', 'spec')
          fs.mkdirSync(dir, { recursive: true })
          const rawName = String(url.searchParams.get('name') || 'pages').replace(/[\\/:*?"<>|]/g, '_').slice(0, 40)
          const file = path.join(dir, rawName + '.json')
          if (request.method === 'GET') {
            if (!fs.existsSync(file)) return reply(404, { ok: false, error: 'not saved' })
            return reply(200, { ok: true, spec: JSON.parse(fs.readFileSync(file, 'utf8')) })
          }
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
            if (raw.length > 2000000) throw new Error('body too large')
          }
          const body = JSON.parse(raw || '{}')
          fs.writeFileSync(file, JSON.stringify(body.spec || {}, null, 1), 'utf8')
          return reply(200, { ok: true, path: file })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    // 内容稿导出 Markdown（带来源）
    route({
      path: '/ppt-workbench/page-spec/export',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
          }
          const body = JSON.parse(raw || '{}')
          const dir = path.join(workspace, 'free', 'spec')
          const name = String(body.name || 'pages').replace(/[\\/:*?"<>|]/g, '_').slice(0, 40)
          const source = path.join(dir, name + '.json')
          if (!fs.existsSync(source)) return reply(404, { ok: false, error: 'spec not saved' })
          const spec = JSON.parse(fs.readFileSync(source, 'utf8'))
          const lines = ['# ' + (spec.title || name), '']
          for (const page of spec.pages || []) {
            lines.push('## 第 ' + page.pageNo + ' 页 · ' + (page.kind === 'orig' ? '原稿页' : (page.material || '素材页')))
            if (page.title) lines.push('- 标题：' + page.title)
            for (const point of page.points || []) lines.push('- 要点：' + point)
            if ((page.numbers || []).length) lines.push('- 数字：' + page.numbers.join(' / '))
            if ((page.sources || []).length) lines.push('- 来源：' + page.sources.join(' / '))
            lines.push('')
          }
          const target = path.join(dir, name + '.md')
          fs.writeFileSync(target, lines.join('\n'), 'utf8')
          return reply(200, { ok: true, path: target })
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    // 只复查指定页（内容稿改动后的影响页）
    route({
      path: '/ppt-workbench/recheck-pages',
      handler: async (request, response) => {
        const reply = (status, value) => {
          response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
          response.end(JSON.stringify(value))
        }
        try {
          if (request.method !== 'POST') return reply(405, { ok: false, error: 'method not allowed' })
          let raw = ''
          for await (const chunk of request) {
            raw += chunk.toString('utf8')
          }
          const body = JSON.parse(raw || '{}')
          const deck = path.resolve(String(body.pptx || ''))
          if (!fs.existsSync(deck)) return reply(404, { ok: false, error: 'pptx missing' })
          const pages = (Array.isArray(body.pages) ? body.pages : []).map((n) => Number(n)).filter((n) => n > 0)
          if (!pages.length) return reply(400, { ok: false, error: 'pages empty' })
          const script = path.join(import.meta.dirname, '..', 'tools', 'check_against_plan.py')
          const args = [script, deck, '--pages', pages.join(',')]
          if (body.manifest) args.push('--manifest', path.resolve(String(body.manifest)))
          const child = spawn(cfg.pythonPath, args, {
            env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
            windowsHide: true,
          })
          let out = ''
          let err = ''
          child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
          child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
          child.on('error', (error) => reply(500, { ok: false, error: error.message }))
          child.on('exit', (code) => reply(200, {
            ok: code === 0,
            code,
            pages,
            output: (out || err || '').trim().slice(-4000),
          }))
        } catch (error) {
          return reply(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/plan-check',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const target = path.resolve(String(url.searchParams.get('path') || ''))
          if (!target || !/\.pptx$/i.test(target) || !allowedFile(target)) {
            return json(400, { ok: false, error: 'path not allowed' })
          }
          // build_page 生成时写的核对结果（面板直接读，不猜聊天文本）
          const sidecar = target.replace(/\.pptx$/i, '.check.json')
          if (!fs.existsSync(sidecar)) return json(200, { ok: true, exists: false })
          const data = JSON.parse(fs.readFileSync(sidecar, 'utf8'))
          return json(200, { ok: true, exists: true, data })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/drafts',
      resource: async () => {
        try {
          fs.mkdirSync(draftsDir, { recursive: true })
          const items = []
          for (const name of fs.readdirSync(draftsDir)) {
            if (!name.toLowerCase().endsWith('.pptx')) continue
            const full = path.join(draftsDir, name)
            const stat = fs.statSync(full)
            if (!stat.isFile()) continue
            const stem = name.replace(/\.pptx$/i, '')
            const preview = ['.png', '.jpg', '.jpeg']
              .map((ext) => path.join(draftsDir, stem + ext))
              .find((candidate) => fs.existsSync(candidate)) || ''
            items.push({ name, path: full, preview, mtime: stat.mtimeMs })
          }
          items.sort((a, b) => b.mtime - a.mtime)
          return json(200, { ok: true, drafts: items, dir: draftsDir })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    // 最近成品：只读列出桌面成品目录 + 工作区输出目录里的 pptx（按修改时间倒序）
    route({
      path: '/ppt-workbench/recent',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const limit = Math.min(60, Math.max(1, Number(url.searchParams.get('limit')) || 24))
          const collect = (dir, depth) => {
            let entries = []
            try { entries = fs.readdirSync(dir, { withFileTypes: true }) } catch (_error) { return }
            for (const entry of entries) {
              const full = path.join(dir, entry.name)
              if (entry.isDirectory()) {
                if (depth > 0 && !/^[_.]/.test(entry.name) && entry.name !== 'node_modules') collect(full, depth - 1)
                continue
              }
              if (!/\.pptx$/i.test(entry.name) || entry.name.startsWith('~$')) continue
              let stat = null
              try { stat = fs.statSync(full) } catch (_error) { continue }
              if (!stat.isFile()) continue
              const stem = entry.name.replace(/\.pptx$/i, '')
              const preview = ['.png', '.jpg', '.jpeg']
                .map((ext) => path.join(dir, stem + ext))
                .find((candidate) => fs.existsSync(candidate)) || ''
              files.push({
                name: entry.name,
                path: full,
                preview,
                mtime: stat.mtimeMs,
                size: stat.size,
                where: dir,
              })
            }
          }
          const files = []
          collect(desktop, 0)
          collect(path.join(workspace, 'out'), 1)
          files.sort((a, b) => b.mtime - a.mtime)
          return json(200, { ok: true, files: files.slice(0, limit), desktop })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/file',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const requested = path.resolve(String(url.searchParams.get('path') || ''))
          const action = String(url.searchParams.get('action') || '')
          const target = fs.existsSync(requested) ? requested : (findPptxByRunId(requested) || requested)
          if (!allowedFile(target) || !/\.pptx$/i.test(target)) {
            return json(400, { ok: false, error: 'path not allowed' })
          }
          if (action === 'save') {
            if (!fs.existsSync(target)) return json(404, { ok: false, error: 'missing' })
            fs.mkdirSync(desktop, { recursive: true })
            const base = path.basename(target)
            let destination = path.join(desktop, base)
            let index = 1
            while (fs.existsSync(destination)) {
              destination = path.join(desktop, base.replace(/\.pptx$/i, '') + '-' + index + '.pptx')
              index += 1
            }
            fs.copyFileSync(target, destination)
            const receipt = writeSaveReceipt(target, destination, 'save')
            return json(200, { ok: true, path: destination, receipt })
          }
          if (action === 'draft') {
            if (!fs.existsSync(target)) return json(404, { ok: false, error: 'missing' })
            fs.mkdirSync(draftsDir, { recursive: true })
            const base = path.basename(target)
            const date = new Date().toISOString().slice(0, 10).replace(/-/g, '')
            let destination = path.join(draftsDir, date + '-' + base)
            let index = 1
            while (fs.existsSync(destination)) {
              destination = path.join(draftsDir, date + '-' + base.replace(/\.pptx$/i, '') + '-' + index + '.pptx')
              index += 1
            }
            fs.copyFileSync(target, destination)
            const receipt = writeSaveReceipt(target, destination, 'draft')
            return json(200, { ok: true, path: destination, receipt })
          }
          if (action === 'delete') {
            if (!inside(target, workspace) || !fs.existsSync(target)) {
              return json(400, { ok: false, error: 'delete not allowed' })
            }
            fs.unlinkSync(target)
            return json(200, { ok: true })
          }
          return json(400, { ok: false, error: 'unknown action' })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/claim',
      resource: async (request) => {
        const url = new URL(request.url, 'http://127.0.0.1')
        const sessionId = String(url.searchParams.get('session') || '')
        if (sessionId) workbenchSessions.add(sessionId)
        return json(200, { ok: true, session: sessionId || null })
      },
    })

    route({
      path: '/ppt-workbench/question',
      resource: async (request) => {
        const url = new URL(request.url, 'http://127.0.0.1')
        const sessionId = String(url.searchParams.get('session') || '')
        for (const entry of hostQuestions.values()) {
          if (entry.sessionId !== sessionId) continue
          return json(200, {
            ok: true,
            question: { callId: entry.callId, questions: entry.questions },
          })
        }
        return json(200, { ok: true, question: null })
      },
    })

    route({
      path: '/ppt-workbench/answer',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const sessionId = String(url.searchParams.get('session') || '')
          const callId = String(url.searchParams.get('callId') || 'live')
          const encoded = String(url.searchParams.get('answers') || '')
          const decoded = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'))
          const answers = Array.isArray(decoded) ? decoded : decoded.answers
          if (!Array.isArray(answers)) return json(400, { ok: false, error: 'answers must be an array' })
          const key = sessionId + '\u0000' + callId
          const entry = hostQuestions.get(key)
          if (!entry) return json(409, { ok: false, error: 'question not pending' })
          hostQuestions.delete(key)
          entry.resolve({ answers })
          return json(200, { ok: true })
        } catch (error) {
          return json(400, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/permission',
      resource: async (request) => {
        try {
          const url = new URL(request.url, 'http://127.0.0.1')
          const sessionId = String(url.searchParams.get('session') || '')
          const preset = String(url.searchParams.get('preset') || 'danger-full-access')
          const agent = ctx.agents.get(sessionId)
          if (!agent) return json(404, { ok: false, error: 'agent not live' })
          const controller = new AbortController()
          const result = await ctx.commands.execute(agent, '/permission ' + preset, [], controller.signal)
          return json(200, { ok: true, result })
        } catch (error) {
          return json(500, { ok: false, error: error.message })
        }
      },
    })

    route({
      path: '/ppt-workbench/approval',
      resource: async (request) => {
        const url = new URL(request.url, 'http://127.0.0.1')
        const sessionId = String(url.searchParams.get('session') || '')
        const entry = hostApprovals.get(sessionId)
        if (!entry) return json(200, { ok: true, approval: null })
        const req = entry.request || {}
        return json(200, {
          ok: true,
          approval: {
            tool: req.tool || '',
            reason: req.reason || '',
            displayReason: req.displayReason || '',
          },
        })
      },
    })

    route({
      path: '/ppt-workbench/approval-answer',
      resource: async (request) => {
        const url = new URL(request.url, 'http://127.0.0.1')
        const sessionId = String(url.searchParams.get('session') || '')
        const outcome = String(url.searchParams.get('outcome') || '')
        if (outcome !== 'allowed-once' && outcome !== 'rejected') {
          return json(400, { ok: false, error: 'invalid outcome' })
        }
        const entry = hostApprovals.get(sessionId)
        if (!entry) return json(409, { ok: false, error: 'approval not pending' })
        hostApprovals.delete(sessionId)
        entry.resolve(outcome)
        return json(200, { ok: true })
      },
    })

    // 效果库统一效果目录（由库侧产出；工作台这里只读+校验，不写库）
    route({
      path: '/ppt-workbench/effect-catalog',
      resource: async () => {
        const result = await readEffectCatalog(library)
        if (result.ok) return json(200, { ok: true, catalog: result.catalog, file: result.file })
        return json(result.code === 'missing' ? 404 : 422, {
          ok: false, code: result.code,
          error: result.error || '效果目录校验失败',
          errors: result.errors || [],
          file: result.file,
        })
      },
    })

    ctx.effect(() => () => disposers.forEach((dispose) => dispose()))
  }

  const resultShape = {
    type: 'object',
    additionalProperties: false,
    properties: {
      ok: { type: 'boolean' },
      code: { type: 'integer' },
      summary: { type: 'string' },
      logPath: { type: 'string' },
      effectId: { type: 'string' },
      effectDir: { type: 'string' },
      workbenchReady: { type: 'boolean' },
      applied: { type: 'boolean' },
      suiteVersion: { type: 'string' },
      fromVersion: { type: 'string' },
      toVersion: { type: 'string' },
      backupBase: { type: 'string' },
      previewBackupRoot: { type: 'string' },
    },
    required: ['ok', 'code', 'summary'],
  }

  const render = (_a, v) =>
    [{ type: 'text', text: `${v.ok ? 'OK' : 'FAILED'} (exit ${v.code})\n${v.summary}` + (v.logPath ? `\n日志：${v.logPath}` : '') }]

  /** 转换前检查输出目录：能创建、能写探针、能清理。 */
  const checkWritableDir = (target) => {
    const dir = path.resolve(String(target || ''))
    if (!dir) return '输出目录为空'
    try {
      fs.mkdirSync(dir, { recursive: true })
      const probe = path.join(dir, '.dsh-write-test-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7))
      fs.writeFileSync(probe, 'ok', 'utf8')
      fs.unlinkSync(probe)
      return ''
    } catch (error) {
      return '输出目录不可写：' + dir + '；' + (error && error.message ? error.message : String(error))
        + '。请改到工作区 .tmp/ 或修复目录权限后重试。'
    }
  }

  /** 直通工具 */
  const passthrough = (toolName, file, description, example) => {
    register({
      name: toolName,
      description: `${description}\n脚本 scripts/${file}；参数以数组给出，例：${example}。完整输出写入日志文件，仅回传末尾摘要。`,
      parameters: {
        args: { type: 'array', required: true, description: '命令行参数数组', items: { type: 'string' } },
      },
      output: { schema: resultShape, render },
      async execute(args) {
        if (!Array.isArray(args.args) || args.args.length === 0) {
          return { ok: false, code: -1, summary: 'args 不能为空' }
        }
        return runScript(cfg, file, args.args)
      },
    })
  }

  // 1. pptx → svg（生成类：需 confirm）
  register({
    name: 'pm_pptx_to_svg',
    description: 'PPTX 拆成逐页 SVG。生成类操作，需 confirm:true；不给 confirm 时只回显将要执行的参数。',
    parameters: {
      pptx: { type: 'string', required: true, description: '源 .pptx 绝对路径' },
      output: { type: 'string', description: '输出目录（绝对路径）' },
      roundtrip: { type: 'boolean', description: '往返模式' },
      confirm: { type: 'boolean', description: '确认执行' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.pptx) return { ok: false, code: -1, summary: '缺少 pptx（源 .pptx 绝对路径）' }
      const argv = [path.resolve(args.pptx)]
      if (args.output) argv.push('-o', path.resolve(args.output))
      if (args.roundtrip) argv.push('--roundtrip')
      if (!args.confirm) {
        return { ok: true, code: 0, summary: `待确认：pptx_to_svg.py ${argv.join(' ')}` }
      }
      if (args.output) {
        const problem = checkWritableDir(args.output)
        if (problem) return { ok: false, code: -1, summary: problem }
      }
      return runScript(cfg, 'pptx_to_svg.py', argv)
    },
  })

  // 2. svg → pptx（生成类：需 confirm）
  register({
    name: 'pm_svg_to_pptx',
    description: '把项目目录里的 SVG 组装为可编辑 PPTX（位置参数是项目根目录；默认读 svg_output/，往返模式读 authoring-svg-flat/）。生成类操作，需 confirm:true；不给确认只回显参数。',
    parameters: {
      project: { type: 'string', required: true, description: '项目/往返工作区根目录（绝对路径，脚本的位置参数）' },
      sourceDir: { type: 'string', description: '项目内 SVG 源子目录（-s，默认 svg_output/）' },
      output: { type: 'string', description: '输出 .pptx（绝对路径）' },
      format: { type: 'string', description: '画幅，如 ppt169' },
      roundtrip: { type: 'boolean', description: '往返模式' },
      confirm: { type: 'boolean', description: '确认执行' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.project) return { ok: false, code: -1, summary: '缺少 project（项目根目录）' }
      const argv = [path.resolve(args.project)]
      if (args.sourceDir) argv.push('-s', args.sourceDir)
      if (args.output) argv.push('-o', path.resolve(args.output))
      if (args.format) argv.push('-f', args.format)
      if (args.roundtrip) argv.push('--roundtrip')
      if (!args.confirm) {
        return { ok: true, code: 0, summary: `待确认：svg_to_pptx.py ${argv.join(' ')}` }
      }
      {
        const target = args.output ? path.dirname(path.resolve(args.output)) : path.resolve(args.project)
        const problem = checkWritableDir(target)
        if (problem) return { ok: false, code: -1, summary: problem }
      }
      const result = await runScript(cfg, 'svg_to_pptx.py', argv)
      if (result && result.ok) {
        const target = args.output
          ? path.resolve(args.output)
          : newestPptx(path.join(path.resolve(args.project), 'exports'))
        if (target) await normalizePptxMedia(cfg, target)
      }
      return result
    },
  })

  // 3. 体检（只读）
  register({
    name: 'pm_pptx_intake',
    description: '抽取 PPTX 结构化体检素材（只读）。脚本要求必须给输出目录。',
    parameters: {
      pptx: { type: 'string', required: true, description: '源 .pptx 绝对路径' },
      out: { type: 'string', required: true, description: '输出目录（绝对路径，必填）' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.pptx) return { ok: false, code: -1, summary: '缺少 pptx（源 .pptx 绝对路径）' }
      if (!args.out) return { ok: false, code: -1, summary: '缺少 out（体检素材输出目录，脚本必填）' }
      const problem = checkWritableDir(args.out)
      if (problem) return { ok: false, code: -1, summary: problem }
      return runScript(cfg, 'pptx_intake.py', [path.resolve(args.pptx), '-o', path.resolve(args.out)])
    },
  })

  // 4. 交付检查（只读）
  register({
    name: 'pm_delivery_check',
    description: '交付前风险检查（只读，不改文件）。',
    parameters: { pptx: { type: 'string', required: true, description: '成品 .pptx 绝对路径' } },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.pptx) return { ok: false, code: -1, summary: '缺少 pptx（成品 .pptx 绝对路径）' }
      return runScript(cfg, 'pptx_delivery_check.py', [path.resolve(args.pptx)])
    },
  })

  // 5–8. 只读直通
  passthrough('pm_opc_validate', 'pptx_opc_validation.py', 'OPC 包结构校验（只读）。', '["成品.pptx"]')
  passthrough('pm_svg_quality', 'svg_quality_checker.py', 'SVG 质检（只读）。', '["svgs/"]')
  passthrough('pm_text_measure', 'text_measure.py', '文本测量与换行建议（只读，子命令 measure / wrap / box / calibrate）。', '["measure","--size","18","市场洞察"]')
  passthrough('pm_preset_shape', 'preset_shape_svg.py', '打印预设形状 SVG 片段（只读，子命令 list / describe / render / render-batch；fill/stroke 至少给一个）。', '["render","--id","shape-1","--frame","0","0","200","100","--fill","#4472C4","roundRect"]')

  // 9. 动画 / 切换注册表（只读；脚本本身不改 PPTX）
  passthrough(
    'pm_animations',
    'pptx_animations.py',
    '动画/切换注册表查询（只读）。脚本只输出动画/切换定义，不修改 PPTX；注入切换请用 svg_to_pptx 的 -t，对象动画走 ppt-master 构建流程。',
    '["--list"]、["--describe","entrance_fly"]、["--describe-transition","morph"]',
  )

  // 10–12. 模板
  passthrough('pm_template_import', 'pptx_template_import.py', '导入 PPTX 模板素材；会写出 `<pptx_stem>_template_import/` 目录，务必用 -o 指定输出位置（--manifest-only 也会写目录）。', '["源.pptx","-o","<输出目录>","--manifest-only"]')
  register({
    name: 'pm_apply_template',
    description: '把模板工作区装入项目（写入）。建议先 dryRun:true 看映射，再 confirm。',
    parameters: {
      project: { type: 'string', required: true, description: '已初始化项目根目录（绝对路径）' },
      roots: { type: 'array', description: '模板工作区根目录', items: { type: 'string' } },
      dryRun: { type: 'boolean', description: '只打印映射，不写文件' },
      confirm: { type: 'boolean', description: '确认写入' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.project) return { ok: false, code: -1, summary: '缺少 project（已初始化项目根目录）' }
      const argv = [path.resolve(args.project)]
      for (const r of args.roots || []) argv.push('--root', path.resolve(r))
      if (args.dryRun) argv.push('--dry-run')
      if (!args.dryRun && !args.confirm) {
        return { ok: true, code: 0, summary: `待确认：apply_template.py ${argv.join(' ')}（建议先 dryRun）` }
      }
      return runScript(cfg, 'apply_template.py', argv)
    },
  })
  register({
    name: 'pm_template_preview',
    description: '生成模板预览 PPTX。生成类操作，需 confirm:true；不给确认只回显参数。',
    parameters: {
      template: { type: 'string', required: true, description: '模板工作区根目录（含 templates/design_spec.md，绝对路径）' },
      output: { type: 'string', description: '输出 .pptx（绝对路径）' },
      extraArgs: { type: 'array', description: '额外参数（如 --force、--native-charts-and-tables）', items: { type: 'string' } },
      confirm: { type: 'boolean', description: '确认执行' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.template) return { ok: false, code: -1, summary: '缺少 template（模板工作区根目录）' }
      const argv = [path.resolve(args.template)]
      if (args.output) argv.push('-o', path.resolve(args.output))
      if (Array.isArray(args.extraArgs)) argv.push(...args.extraArgs)
      if (!args.confirm) {
        return { ok: true, code: 0, summary: `待确认：template_preview_pptx.py ${argv.join(' ')}` }
      }
      return runScript(cfg, 'template_preview_pptx.py', argv)
    },
  })

  // 14. 整份文本拆分（只读）
  register({
    name: 'ppt_split_text',
    description: '把一份 docx/txt/md 文档按目标页数拆成每页正文（只读）。搭建多页 PPT 时，如果用户提供整份文档，先用它拆分并把每页内容展示给用户确认，不要逐页让用户复制。.doc 需先转 .docx。',
    parameters: {
      file: { type: 'string', required: true, description: 'docx / txt / md 绝对路径' },
      pages: { type: 'number', required: true, description: '目标页数' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          ok: { type: 'boolean' },
          code: { type: 'integer' },
          summary: { type: 'string' },
          source: { type: 'string' },
          totalChars: { type: 'integer' },
          warnings: { type: 'array', items: { type: 'string' } },
          pages: {
            type: 'array',
            items: {
              type: 'object',
              additionalProperties: false,
              properties: {
                page: { type: 'integer' },
                chars: { type: 'integer' },
                text: { type: 'string' },
              },
              required: ['page', 'chars', 'text'],
            },
          },
        },
        required: ['ok', 'code', 'summary', 'pages'],
      },
      render: (_a, v) => [{
        type: 'text',
        text: `${v.ok ? 'OK' : 'FAILED'} (exit ${v.code})\n${v.summary}\n`
          + (v.pages || []).map((page) => `P${page.page} · ${page.chars}字：${page.text.slice(0, 100)}`).join('\n'),
      }],
    },
    async execute(args) {
      const file = path.resolve(String(args.file || ''))
      const pages = Math.max(1, Math.min(80, Number(args.pages) || 0))
      if (!file || !fs.existsSync(file)) return { ok: false, code: -1, summary: '文件不存在：' + file, pages: [] }
      const script = path.join(import.meta.dirname, '..', 'tools', 'split_text.py')
      if (!fs.existsSync(script)) return { ok: false, code: -1, summary: 'split_text.py missing', pages: [] }
      const result = await new Promise((resolve) => {
        const child = spawn(cfg.pythonPath, [script, '--file', file, '--pages', String(pages)], {
          env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
          windowsHide: true,
        })
        let out = ''
        let err = ''
        child.stdout.on('data', (chunk) => { out += chunk.toString('utf8') })
        child.stderr.on('data', (chunk) => { err += chunk.toString('utf8') })
        child.on('error', (error) => resolve({ code: -1, out, err: error.message }))
        child.on('close', (code) => resolve({ code: code ?? -1, out, err }))
      })
      const payload = (() => {
        try { return JSON.parse(result.out.slice(result.out.indexOf('{'))) } catch (_error) { return null }
      })()
      if (!payload || payload.ok !== true) {
        return {
          ok: false, code: result.code || 1,
          summary: (payload && payload.error) || (result.err || result.out || '拆分失败').slice(-800),
          pages: [],
        }
      }
      return {
        ok: true, code: 0,
        summary: `已拆成 ${payload.pages.length} 页，共 ${payload.totalChars} 字`
          + (payload.warnings && payload.warnings.length ? '；' + payload.warnings.join('；') : ''),
        source: payload.source,
        totalChars: payload.totalChars,
        warnings: payload.warnings || [],
        pages: payload.pages,
      }
    },
  })

  // 13. 形状布尔运算（只读源 SVG；输出片段文件）
  register({
    name: 'pm_shape_boolean',
    description: '对 SVG 中指定 id 的闭合形状或文本轮廓做 PowerPoint 兼容的布尔运算（union/combine/fragment/intersect/subtract），输出规范 path 片段；源 SVG 不会被修改。片段写入文件并回传路径，长片段不会整段塞进上下文。',
    parameters: {
      svg: { type: 'string', required: true, description: '源 SVG 绝对路径（含操作数元素的 id）' },
      operation: { type: 'string', required: true, enum: ['union', 'combine', 'fragment', 'intersect', 'subtract'], description: '布尔运算类型' },
      sources: { type: 'array', required: true, description: '操作数元素 id，按合并顺序；至少两个', items: { type: 'string' } },
      id: { type: 'string', required: true, description: '结果 id（fragment 时为结果基名）' },
      fill: { type: 'string', description: '覆盖主形状的实色填充；none 表示无填充' },
      fillOpacity: { type: 'number', description: '填充不透明度 0–1' },
      stroke: { type: 'string', description: '覆盖主形状的实色描边；none 表示无描边' },
      strokeWidth: { type: 'number', description: '描边宽度（SVG 页面单位）' },
      strokeOpacity: { type: 'number', description: '描边不透明度 0–1' },
      fontDirs: { type: 'array', description: '文本操作数的额外字体目录（可多个）', items: { type: 'string' } },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!args.svg) return { ok: false, code: -1, summary: '缺少 svg（源 SVG 绝对路径）' }
      if (!args.operation) return { ok: false, code: -1, summary: '缺少 operation（union/combine/fragment/intersect/subtract）' }
      if (!Array.isArray(args.sources) || args.sources.length < 2) {
        return { ok: false, code: -1, summary: 'sources 至少需要两个操作数 id' }
      }
      if (!args.id) return { ok: false, code: -1, summary: '缺少 id（结果 id）' }
      const argv = ['render', '--operation', String(args.operation)]
      for (const source of args.sources) argv.push('--source', String(source))
      argv.push('--id', String(args.id))
      if (args.fill !== undefined) argv.push('--fill', String(args.fill))
      if (args.fillOpacity !== undefined) argv.push('--fill-opacity', String(args.fillOpacity))
      if (args.stroke !== undefined) argv.push('--stroke', String(args.stroke))
      if (args.strokeWidth !== undefined) argv.push('--stroke-width', String(args.strokeWidth))
      if (args.strokeOpacity !== undefined) argv.push('--stroke-opacity', String(args.strokeOpacity))
      for (const dir of args.fontDirs || []) argv.push('--font-dir', path.resolve(dir))
      argv.push(path.resolve(args.svg))
      const base = cfg.logDir || path.join(os.tmpdir(), 'pm-workbench')
      const fragmentPath = path.join(base, 'fragments', `${String(args.id)}-${stamp()}.fragment.svg`)
      return runCapture(cfg, 'shape_boolean_svg.py', argv, fragmentPath)
    },
  })

  // 作者学习入库：把工作区里已确认的预览 + spec/recipe 发布到用户库
  register({
    name: 'publish_user_effect',
    description: '把工作区内已确认的用户效果发布到用户库，或带 effectId 更新已有用户效果（保持 ID，写入用户库、重建有效库并刷新 ppt-effects skill）。spec.json 的 versions 可显式声明多版本预览。只能在用户看过预览并明确确认后调用；不会修改基础库。',
    parameters: {
      sourceDir: { type: 'string', required: true, description: '工作区内的效果源目录（含 spec.json / recipe.md；可带 preview/pNN.jpg）' },
      name: { type: 'string', required: true, description: '效果名（用户确认过的名称）' },
      summary: { type: 'string', required: true, description: '一句话说明（用户确认过）' },
      group: { type: 'string', description: '分组，默认 motion' },
      kind: { type: 'string', description: '类型，默认 page' },
      previewDir: { type: 'string', description: '可选预览帧目录（pNN.jpg）；默认 sourceDir/preview' },
      baseEffectId: { type: 'string', description: '可选；要覆盖的基础效果 ID（不修改基础库，文件写入用户库）；与 effectId 互斥' },
      effectId: { type: 'string', description: '可选；更新已有用户效果时给原 ID（保持稳定 ID）' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
        return { ok: false, code: 1, summary: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot。' }
      }
      if (!args.sourceDir) return { ok: false, code: -1, summary: '缺少 sourceDir（工作区内效果源目录）' }
      if (!args.name) return { ok: false, code: -1, summary: '缺少 name（效果名）' }
      if (!args.summary) return { ok: false, code: -1, summary: '缺少 summary（一句话说明）' }
      const workspaceRoot = path.resolve(cfg.workspaceRoot || DEFAULTS.workspaceRoot)
      const sourceDir = path.isAbsolute(String(args.sourceDir))
        ? path.resolve(String(args.sourceDir))
        : path.resolve(workspaceRoot, String(args.sourceDir))
      try {
        const common = {
          baseRoot: cfg.baseLibraryRoot,
          userRoot: cfg.userLibraryRoot,
          effectiveRoot: path.resolve(cfg.libraryRoot || DEFAULTS.libraryRoot),
          workspaceRoot,
          sourceDir,
          name: args.name,
          summary: args.summary,
          group: args.group,
          kind: args.kind,
          previewDir: args.previewDir,
          baseEffectId: args.baseEffectId,
        }
        const effectId = String(args.effectId || '').trim()
        if (effectId && String(args.baseEffectId || '').trim()) {
          return { ok: false, code: -1, summary: '不能同时提供 effectId 和 baseEffectId' }
        }
        const result = effectId
          ? updateUserEffect({ ...common, effectId })
          : publishUserEffect(common)
        invalidateEffectsSkill()
        const ready = result.effect.status.workbench === 'ready'
        return {
          ok: true,
          code: 0,
          summary: `${effectId ? '已更新' : (result.effect.baseOverride ? '已覆盖基础效果' : '已发布用户效果')} ${result.effectId}（${result.effect.name}）。`
            + (ready ? `workbench 已就绪（${result.preview.frames} 帧）` : '尚未带预览，workbench=pending')
            + '；基础库未改。',
          effectId: result.effectId,
          effectDir: result.effectDir,
          workbenchReady: ready,
        }
      } catch (error) {
        return { ok: false, code: 1, summary: '发布失败：' + (error && error.message ? error.message : String(error)) }
      }
    },
  })

  register({
    name: 'delete_user_effect',
    description: '删除一个已发布到用户效果库的效果（旧内容备份到用户库 _backups，重建有效库并刷新 ppt-effects skill）。只能在用户明确确认后调用；不会修改基础库。',
    parameters: {
      effectId: { type: 'string', required: true, description: '要删除的用户效果 ID（效果U-...）' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
        return { ok: false, code: 1, summary: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot。' }
      }
      if (!args.effectId) return { ok: false, code: -1, summary: '缺少 effectId' }
      const workspaceRoot = path.resolve(cfg.workspaceRoot || DEFAULTS.workspaceRoot)
      try {
        const result = deleteUserEffect({
          baseRoot: cfg.baseLibraryRoot,
          userRoot: cfg.userLibraryRoot,
          effectiveRoot: path.resolve(cfg.libraryRoot || DEFAULTS.libraryRoot),
          workspaceRoot,
          effectId: args.effectId,
        })
        invalidateEffectsSkill()
        return {
          ok: true,
          code: 0,
          summary: `已删除用户效果 ${result.effectId}（${result.effect.name}）；备份：${result.backupEffectDir}；基础库未改。`,
          effectId: result.effectId,
        }
      } catch (error) {
        return { ok: false, code: 1, summary: '删除失败：' + (error && error.message ? error.message : String(error)) }
      }
    },
  })

  register({
    name: 'set_base_effect_visibility',
    description: '隐藏或恢复一个基础效果：隐藏写入用户库 baseDeletions，恢复移除；不改基础库文件，重建有效库并刷新 skill。只能在用户明确确认后调用。',
    parameters: {
      effectId: { type: 'string', required: true, description: '基础效果 ID' },
      hidden: { type: 'boolean', required: true, description: 'true=隐藏；false=恢复' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
        return { ok: false, code: 1, summary: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot。' }
      }
      if (!args.effectId) return { ok: false, code: -1, summary: '缺少 effectId（基础效果 ID）' }
      if (typeof args.hidden !== 'boolean') return { ok: false, code: -1, summary: 'hidden 必须是 true / false' }
      try {
        const common = {
          baseRoot: cfg.baseLibraryRoot,
          userRoot: cfg.userLibraryRoot,
          effectiveRoot: path.resolve(cfg.libraryRoot || DEFAULTS.libraryRoot),
          workspaceRoot: path.resolve(cfg.workspaceRoot || DEFAULTS.workspaceRoot),
          effectId: args.effectId,
        }
        const result = args.hidden === true
          ? hideBaseEffect(common)
          : restoreBaseEffect(common)
        invalidateEffectsSkill()
        return {
          ok: true,
          code: 0,
          summary: (args.hidden === true ? '已隐藏' : '已恢复')
            + `基础效果 ${result.effectId}（${result.effect.name}）；`
            + (args.hidden === true ? '基础库文件未改，' : '')
            + `用户隐藏列表 ${result.baseDeletions.length} 项；备份：${result.backupCatalog}。`,
          effectId: result.effectId,
          hidden: result.hidden,
        }
      } catch (error) {
        return { ok: false, code: 1, summary: '设置基础效果可见性失败：' + (error && error.message ? error.message : String(error)) }
      }
    },
  })

  register({
    name: 'update_effect_library',
    description: '从本地套件 zip 或解压目录更新基础效果库与工作台预览包（保留用户层和用户预览，重建有效库）。默认只检查；只有用户明确确认后传 confirm=true 才写入。不更新插件本体或 ppt-master 技能；插件本体由更新弹窗的「下载并更新插件」或安装器更新，技能按需更新。',
    parameters: {
      suitePath: { type: 'string', required: true, description: '套件 zip 或已解压套件目录（含 suite.json）的绝对路径或工作区相对路径' },
      confirm: { type: 'boolean', description: '用户明确确认后才传 true；不传/false 只检查并返回计划' },
      force: { type: 'boolean', description: '允许基础库版本降级；默认拒绝' },
    },
    output: { schema: resultShape, render },
    async execute(args) {
      if (!cfg.baseLibraryRoot || !cfg.userLibraryRoot) {
        return { ok: false, code: 1, summary: '当前不是三层库模式；请先配置 baseLibraryRoot / userLibraryRoot。' }
      }
      if (!args.suitePath) return { ok: false, code: -1, summary: '缺少 suitePath（本地套件 zip 或解压目录）' }
      const workspaceRoot = path.resolve(cfg.workspaceRoot || DEFAULTS.workspaceRoot)
      const suitePath = path.isAbsolute(String(args.suitePath))
        ? path.resolve(String(args.suitePath))
        : path.resolve(workspaceRoot, String(args.suitePath))
      try {
        const result = updateLibraryFromSuite({
          baseRoot: cfg.baseLibraryRoot,
          userRoot: cfg.userLibraryRoot,
          effectiveRoot: path.resolve(cfg.libraryRoot || DEFAULTS.libraryRoot),
          workspaceRoot,
          suitePath,
          apply: args.confirm === true,
          force: args.force === true,
        })
        if (result.applied) invalidateEffectsSkill()
        const versionText = (result.fromVersion || '?') + ' → ' + (result.toVersion || '?')
        if (!result.applied) {
          const warnings = (result.warnings || []).slice(0, 2).join('；')
          return {
            ok: true,
            code: 0,
            summary: `检查通过：基础库 ${versionText}；套件 ${result.suiteVersion || '?'}；预览 ${result.previewFiles} 个文件。`
              + '尚未写入；用户确认后请带 confirm=true 再调用。插件本体不在本工具更新（发行版可在更新弹窗点「下载并更新插件」，或走安装器）。'
              + (warnings ? ' ' + warnings : ''),
            applied: false,
            suiteVersion: result.suiteVersion,
            fromVersion: result.fromVersion,
            toVersion: result.toVersion,
          }
        }
        return {
          ok: true,
          code: 0,
          summary: `已更新基础库 ${versionText}；有效库已重建并刷新 skill。`
            + `旧基础库备份：${result.backupBase}；`
            + `预览旧文件备份：${result.previewBackupRoot || '无覆盖文件'}。`
            + '插件本体与 ppt-master 技能未更新。',
          applied: true,
          suiteVersion: result.suiteVersion,
          fromVersion: result.fromVersion,
          toVersion: result.toVersion,
          backupBase: result.backupBase,
          previewBackupRoot: result.previewBackupRoot || '',
        }
      } catch (error) {
        return { ok: false, code: 1, summary: '更新失败：' + (error && error.message ? error.message : String(error)) }
      }
    },
  })
}
