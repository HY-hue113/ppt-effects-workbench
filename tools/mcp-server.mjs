#!/usr/bin/env node
// Read-only MCP stdio server for PPT effects.
// It exposes the effective library (and optional layer status) to external MCP clients.
// Startup diagnostics go to stderr; stdout is reserved for newline-delimited JSON-RPC.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import readline from 'node:readline'
import { fileURLToPath } from 'node:url'
import { EFFECT_CATALOG_FILENAME } from '../lib/effect-catalog.js'
import { readLibraryStatus } from '../lib/library-status.js'

const SERVER_NAME = 'ppt-effects-workbench-mcp'
const SERVER_VERSION = '1.1.0'
const DEFAULT_CONFIG = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench.json')

function isInside(parent, child) {
  const relative = path.relative(parent, child)
  return relative === '' || (!path.isAbsolute(relative) && relative.split(path.sep)[0] !== '..')
}

function readJson(file, label) {
  if (!fs.existsSync(file)) throw new Error(label + '不存在：' + file)
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (_error) {
    throw new Error(label + '不是有效 JSON：' + file)
  }
}

function cliOptions(argv) {
  const result = {}
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    if (arg === '-h') {
      result.help = true
      continue
    }
    if (arg === '--stdio' || arg === '--help') {
      result[arg] = true
      continue
    }
    for (const key of ['--config', '--library', '--base', '--user']) {
      if (arg === key) {
        result[key.slice(2)] = argv[index + 1] || ''
        index += 1
        break
      }
      if (arg.startsWith(key + '=')) {
        result[key.slice(2)] = arg.slice(key.length + 1)
        break
      }
    }
  }
  return result
}

function resolveContext(options = {}) {
  const configPath = path.resolve(String(options.config || process.env.PPT_EFFECTS_WORKBENCH_CONFIG || DEFAULT_CONFIG))
  let config = {}
  if (fs.existsSync(configPath)) config = readJson(configPath, '工作台配置')
  const libraryRoot = path.resolve(String(options.library || process.env.PPT_EFFECTS_LIB || config.libraryRoot || ''))
  if (!libraryRoot) throw new Error('未配置效果库路径（libraryRoot / --library / PPT_EFFECTS_LIB）')
  return {
    configPath,
    libraryRoot,
    baseRoot: String(options.base || config.baseLibraryRoot || '').trim(),
    userRoot: String(options.user || config.userLibraryRoot || '').trim(),
  }
}

function loadCatalog(context) {
  const file = path.join(context.libraryRoot, EFFECT_CATALOG_FILENAME)
  const catalog = readJson(file, '效果目录')
  if (!Array.isArray(catalog.effects)) throw new Error('效果目录缺少 effects 数组')
  return catalog
}

function readTextInside(root, relative) {
  if (!relative) return ''
  const target = path.resolve(root, ...String(relative).replace(/\\/g, '/').split('/'))
  if (!isInside(root, target)) throw new Error('文件路径越出效果库：' + relative)
  if (!fs.existsSync(target) || !fs.statSync(target).isFile()) return ''
  return fs.readFileSync(target, 'utf8')
}

function summarizeEffect(effect) {
  return {
    id: effect.id,
    name: effect.name,
    group: effect.group,
    kind: effect.kind,
    summary: effect.summary,
    layer: effect.layer || 'base',
    baseOverride: effect.baseOverride === true,
    frames: effect.frames,
    shotDir: effect.shotDir,
    status: effect.status,
  }
}

function listEffects(context, args = {}) {
  const catalog = loadCatalog(context)
  const query = String(args.query || '').trim().toLowerCase()
  const group = String(args.group || '').trim().toLowerCase()
  const kind = String(args.kind || '').trim().toLowerCase()
  const layer = String(args.layer || '').trim().toLowerCase()
  const limitRaw = Number(args.limit)
  const limit = Number.isFinite(limitRaw) && limitRaw > 0 ? Math.min(100, Math.floor(limitRaw)) : 30
  const effects = catalog.effects
    .filter((effect) => {
      if (group && String(effect.group || '').toLowerCase() !== group) return false
      if (kind && String(effect.kind || '').toLowerCase() !== kind) return false
      if (layer && String(effect.layer || 'base').toLowerCase() !== layer) return false
      if (!query) return true
      return [effect.id, effect.name, effect.summary, effect.group, effect.kind]
        .some((value) => String(value || '').toLowerCase().includes(query))
    })
    .map(summarizeEffect)
  return {
    total: catalog.effects.length,
    matched: effects.length,
    returned: effects.slice(0, limit).length,
    effects: effects.slice(0, limit),
  }
}

function getEffect(context, args = {}) {
  const id = String(args.id || '').trim()
  if (!id) throw new Error('缺少效果 id')
  const catalog = loadCatalog(context)
  const effect = catalog.effects.find((item) => item && item.id === id)
  if (!effect) throw new Error('找不到效果：' + id)
  const skill = effect.skill || {}
  return {
    effect,
    recipe: readTextInside(context.libraryRoot, skill.recipe),
    spec: readTextInside(context.libraryRoot, skill.spec),
  }
}

function libraryStatus(context) {
  if (!context.baseRoot || !context.userRoot) {
    throw new Error('三层库未配置：需要 baseLibraryRoot 与 userLibraryRoot')
  }
  return readLibraryStatus({
    baseRoot: context.baseRoot,
    userRoot: context.userRoot,
    effectiveRoot: context.libraryRoot,
  })
}

export const toolDefinitions = [
  {
    name: 'library_status',
    description: '读取当前工作台三层库状态：基础库/用户库/有效库版本、gitHead、效果数和生成时间。只读。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'list_effects',
    description: '列出当前有效库里的效果，可按关键词、分组、类型、来源层过滤。返回摘要，不返回长文本。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '在 id/名称/说明/分组/类型中搜索' },
        group: { type: 'string', description: '按 group 精确筛选，如 motion / academic' },
        kind: { type: 'string', description: '按 kind 精确筛选，如 page / overview' },
        layer: { type: 'string', enum: ['base', 'user'] },
        limit: { type: 'number', description: '返回条数，默认 30，最大 100' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'get_effect',
    description: '按效果 ID 读取目录条目、recipe.md 和 spec.json。只读。',
    inputSchema: {
      type: 'object',
      properties: { id: { type: 'string', description: '效果 ID，如 效果1' } },
      required: ['id'],
      additionalProperties: false,
    },
  },
]

export function createMcpContext(options = {}) {
  return resolveContext(options)
}

export async function handleMcpMessage(message, context) {
  const request = message || {}
  const id = request.id
  if (request.method === 'initialize') {
    return {
      jsonrpc: '2.0',
      id,
      result: {
        protocolVersion: String(request.params && request.params.protocolVersion || '2024-11-05'),
        capabilities: { tools: {} },
        serverInfo: { name: SERVER_NAME, version: SERVER_VERSION },
      },
    }
  }
  if (request.method === 'notifications/initialized') return null
  if (request.method === 'ping') return { jsonrpc: '2.0', id, result: {} }
  if (request.method === 'tools/list') {
    return { jsonrpc: '2.0', id, result: { tools: toolDefinitions } }
  }
  if (request.method === 'tools/call') {
    const name = String(request.params && request.params.name || '')
    const args = (request.params && request.params.arguments) || {}
    try {
      let value
      if (name === 'library_status') value = libraryStatus(context)
      else if (name === 'list_effects') value = listEffects(context, args)
      else if (name === 'get_effect') value = getEffect(context, args)
      else {
        return {
          jsonrpc: '2.0',
          id,
          result: {
            content: [{ type: 'text', text: '未知工具：' + name }],
            isError: true,
          },
        }
      }
      return {
        jsonrpc: '2.0',
        id,
        result: {
          content: [{ type: 'text', text: JSON.stringify(value, null, 2) }],
        },
      }
    } catch (error) {
      return {
        jsonrpc: '2.0',
        id,
        result: {
          content: [{ type: 'text', text: error && error.message ? error.message : String(error) }],
          isError: true,
        },
      }
    }
  }
  return {
    jsonrpc: '2.0',
    id,
    error: { code: -32601, message: 'Method not found: ' + String(request.method || '') },
  }
}

export async function startStdioServer(options = {}) {
  const context = createMcpContext(options)
  const input = process.stdin
  const output = process.stdout
  const lines = readline.createInterface({ input, crlfDelay: Infinity })
  lines.on('line', async (line) => {
    const text = line.trim()
    if (!text) return
    let message
    try {
      message = JSON.parse(text)
    } catch (_error) {
      output.write(JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }) + '\n')
      return
    }
    try {
      const response = await handleMcpMessage(message, context)
      if (response) output.write(JSON.stringify(response) + '\n')
    } catch (error) {
      output.write(JSON.stringify({
        jsonrpc: '2.0',
        id: message && message.id !== undefined ? message.id : null,
        error: { code: -32603, message: error && error.message ? error.message : String(error) },
      }) + '\n')
    }
  })
  return lines
}

function printHelp() {
  process.stdout.write([
    'PPT effects workbench MCP stdio server',
    '',
    'Usage: node tools/mcp-server.mjs [--library <effectiveRoot>] [--base <baseRoot>] [--user <userRoot>] [--config <json>]',
    'Without flags it reads ~/.dsh/ppt-effects-workbench.json and PPT_EFFECTS_LIB.',
    'stdout is MCP JSON-RPC; startup diagnostics go to stderr.',
    '',
  ].join('\n'))
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const options = cliOptions(process.argv.slice(2))
  if (options.help || options.h) {
    printHelp()
  } else {
    startStdioServer(options).catch((error) => {
      process.stderr.write('MCP server failed: ' + (error && error.message ? error.message : String(error)) + '\n')
      process.exitCode = 1
    })
  }
}
