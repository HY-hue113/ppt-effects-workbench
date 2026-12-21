// 工作台质量门：一键跑语法、全部回归测试和 healthcheck。
// 用法：node tools/quality_gate.mjs
// 通过后仍要做 docs/QUALITY-GATE.md 的人工验收与出稿质量对比。
import { spawnSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

const steps = [
  { name: '语法 client.js', args: ['--check', 'client.js'] },
  { name: '语法 lib/index.js', args: ['--check', 'lib/index.js'] },
  { name: '语法 lib/effect-catalog.js', args: ['--check', 'lib/effect-catalog.js'] },
  { name: '运行时 skill 提供器', file: 'tools/test_effects_skill.mjs' },
  { name: '视图模型', file: 'tools/test_view_model.mjs' },
  { name: '整页视图', file: 'tools/test_pages.mjs' },
  { name: '界面冒烟', file: 'tools/test_ui_smoke.mjs' },
  { name: '路由契约', file: 'tools/test_routes.mjs' },
  { name: '图片需求', file: 'tools/test_image_need.mjs' },
  { name: '自由创作状态', file: 'tools/test_free_state.mjs' },
  { name: '效果目录', file: 'tools/test_effect_catalog.mjs' },
  { name: '库叠加层', file: 'tools/test_library_overlay.mjs' },
  { name: '库叠加 Host 接线', file: 'tools/test_library_overlay_host.mjs' },
  { name: '用户效果发布', file: 'tools/test_user_publish.mjs' },
  { name: '基础库更新', file: 'tools/test_library_update.mjs' },
  { name: 'Release 检查/下载', file: 'tools/test_release_update.mjs' },
  { name: '插件本体自更新', file: 'tools/test_plugin_update.mjs' },
  { name: '安装器自更新', file: 'tools/test_install_self_update.mjs' },
  { name: '预览帧 PNG→JPG', file: 'tools/test_preview_jpg.mjs' },
  { name: '作者草稿审核', file: 'tools/test_authoring_drafts.mjs' },
  { name: 'MCP 只读服务', file: 'tools/test_mcp_server.mjs' },
  { name: '引导与选项状态', file: 'tools/test_guide.mjs' },
  { name: '原库/快照对比与同步', file: 'tools/test_source_snapshot_diff.mjs' },
  { name: '发布包一致性', file: 'tools/test_release.mjs' },
  { name: '工作台 healthcheck（offline）', file: 'tools/healthcheck.mjs', extra: ['--offline'] },
]

let failed = 0
for (const step of steps) {
  const args = step.file ? [path.join(ROOT, step.file), ...(step.extra || [])] : step.args
  const started = Date.now()
  const result = spawnSync(process.execPath, args, {
    cwd: ROOT,
    encoding: 'utf8',
    env: process.env,
    windowsHide: true,
    maxBuffer: 16 * 1024 * 1024,
  })
  const output = String(result.stdout || '') + String(result.stderr || '')
  const seconds = ((Date.now() - started) / 1000).toFixed(1)
  const ok = result.status === 0
  if (ok) {
    console.log(`PASS ${step.name} (${seconds}s)`)
  } else {
    failed += 1
    console.log(`FAIL ${step.name} (${seconds}s)`)
    const lines = output.trim().split(/\r?\n/).filter(Boolean)
    for (const line of lines.slice(-8)) console.log('  ' + line)
    if (result.error) console.log('  ' + String(result.error.message || result.error))
  }
}

console.log('')
console.log(failed === 0
  ? '质量门自动项全部通过；继续做人工验收和出稿质量对比（见 docs/QUALITY-GATE.md）。'
  : '质量门失败 ' + failed + ' 项；不要合并/发布。')
process.exitCode = failed === 0 ? 0 : 1
