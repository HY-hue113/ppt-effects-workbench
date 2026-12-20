// MCP stdio server unit test: protocol handling and read-only tools, no network.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createMcpContext, handleMcpMessage } from './mcp-server.mjs'

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}
function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text, 'utf8')
}
function contentJson(response) {
  const item = response && response.result && response.result.content && response.result.content[0]
  return item ? JSON.parse(item.text) : null
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-mcp-server-'))
try {
  const base = path.join(tmp, 'base')
  const user = path.join(tmp, 'user')
  const effective = path.join(tmp, 'effective')
  write(path.join(base, 'effect-catalog.json'), JSON.stringify({
    catalogVersion: 1,
    generatedAt: '2026-12-20T00:00:00Z',
    previewRoot: 'free/previews',
    library: { version: '1.0.0', gitHead: 'abc1234' },
    effects: [{ id: '效果1', name: '基础效果', group: 'motion', kind: 'page', summary: '基础说明' }],
  }))
  write(path.join(user, 'effect-catalog.json'), JSON.stringify({
    catalogVersion: 1,
    generatedAt: '2026-12-20T00:00:00Z',
    effects: [],
  }))
  write(path.join(effective, 'effective-library.json'), JSON.stringify({
    kind: 'ppt-effects-effective-library',
    schemaVersion: 1,
    generatedAt: '2026-12-20T00:00:00Z',
    baseVersion: '1.0.0',
    baseGitHead: 'abc1234',
    baseEffects: 1,
    userEffects: 0,
  }))
  write(path.join(effective, 'effect-catalog.json'), JSON.stringify({
    catalogVersion: 1,
    generatedAt: '2026-12-20T00:00:00Z',
    effects: [
      {
        id: '效果1', name: '基础效果', group: 'motion', kind: 'page', summary: '基础说明',
        skill: { recipe: 'effects/001/recipe.md', spec: 'effects/001/spec.json' },
      },
      {
        id: '效果U-ABC', name: '用户效果', group: 'motion', kind: 'page', summary: '用户说明',
        layer: 'user',
        skill: { recipe: 'effects/U-ABC/recipe.md', spec: 'effects/U-ABC/spec.json' },
      },
    ],
  }))
  write(path.join(effective, 'effects', '001', 'recipe.md'), '# base recipe\n')
  write(path.join(effective, 'effects', '001', 'spec.json'), '{"name":"基础效果"}\n')
  write(path.join(effective, 'effects', 'U-ABC', 'recipe.md'), '# user recipe\n')
  write(path.join(effective, 'effects', 'U-ABC', 'spec.json'), '{"name":"用户效果"}\n')

  const context = createMcpContext({ library: effective, base, user })
  const initialized = await handleMcpMessage({
    jsonrpc: '2.0', id: 1, method: 'initialize',
    params: { protocolVersion: '2024-11-05' },
  }, context)
  check('initialize 返回工具能力',
    initialized && initialized.result
      && initialized.result.capabilities.tools
      && initialized.result.serverInfo.name === 'ppt-effects-workbench-mcp')

  const listed = await handleMcpMessage({ jsonrpc: '2.0', id: 2, method: 'tools/list' }, context)
  check('tools/list 暴露库状态/列表/详情',
    listed && Array.isArray(listed.result.tools)
      && listed.result.tools.map((tool) => tool.name).join(',') === 'library_status,list_effects,get_effect')

  const status = await handleMcpMessage({
    jsonrpc: '2.0', id: 3, method: 'tools/call',
    params: { name: 'library_status', arguments: {} },
  }, context)
  const statusData = contentJson(status)
  check('library_status 返回三层库摘要',
    statusData && statusData.base && statusData.base.version === '1.0.0'
      && statusData.effective.baseEffects === 1 && !status.result.isError)

  const list = await handleMcpMessage({
    jsonrpc: '2.0', id: 4, method: 'tools/call',
    params: { name: 'list_effects', arguments: { query: '用户' } },
  }, context)
  const listData = contentJson(list)
  check('list_effects 支持关键词过滤', listData
    && listData.matched === 1 && listData.effects[0].id === '效果U-ABC'
    && listData.effects[0].layer === 'user')

  const detail = await handleMcpMessage({
    jsonrpc: '2.0', id: 5, method: 'tools/call',
    params: { name: 'get_effect', arguments: { id: '效果1' } },
  }, context)
  const detailData = contentJson(detail)
  check('get_effect 返回 recipe 与 spec',
    detailData && detailData.recipe.includes('base recipe')
      && detailData.spec.includes('基础效果')
      && detailData.effect.id === '效果1')

  const missing = await handleMcpMessage({
    jsonrpc: '2.0', id: 6, method: 'tools/call',
    params: { name: 'nope', arguments: {} },
  }, context)
  check('未知工具返回 isError 而不崩溃', missing && missing.result && missing.result.isError === true)

  const badMethod = await handleMcpMessage({ jsonrpc: '2.0', id: 7, method: 'unknown' }, context)
  check('未知 JSON-RPC 方法返回标准错误',
    badMethod && badMethod.error && badMethod.error.code === -32601)
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
