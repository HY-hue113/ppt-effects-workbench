// 纯函数桩测试：直接从 client.js 里按标记抽取，测的就是上线的那份源码。
// 用法：node tools/test_view_model.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const source = fs.readFileSync(path.join(here, '..', 'client.js'), 'utf8')
const start = source.indexOf('// ---- pure helpers 开始')
const end = source.indexOf('// ---- pure helpers 结束 ----')
if (start < 0 || end < 0) {
  console.error('找不到 pure helpers 标记，测试中止')
  process.exit(2)
}
const code = source.slice(start, end)
const helpers = new Function(code + '\nreturn { stageOfTool, auditPath, parseDeliveryAudit, answerMemoryKey }')()
const { stageOfTool, auditPath, parseDeliveryAudit, answerMemoryKey } = helpers

let failures = 0
const eq = (label, actual, expected) => {
  const ok = JSON.stringify(actual) === JSON.stringify(expected)
  if (!ok) failures += 1
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok ? '' : '  期望 ' + JSON.stringify(expected) + ' 实得 ' + JSON.stringify(actual)))
}

// ---- stageOfTool ----
eq('stage: read', stageOfTool('read', 'manifest.json'), '探素材')
eq('stage: grep', stageOfTool('grep', 'foo'), '探素材')
eq('stage: write', stageOfTool('write', 'build.py'), '写脚本')
eq('stage: pwsh 构建', stageOfTool('pwsh', 'python build.py'), '构建')
eq('stage: pwsh 渲染', stageOfTool('pwsh', 'python render_preview.py out.pptx'), '渲染')
eq('stage: pwsh 执行', stageOfTool('pwsh', 'Get-ChildItem'), '执行')
eq('stage: read_image', stageOfTool('read_image', 'p01.png'), '看图')
eq('stage: delivery', stageOfTool('pm_delivery_check', ''), '自检')
eq('stage: opc', stageOfTool('pm_opc_validate', ''), '自检')
eq('stage: pm 转换', stageOfTool('pm_pptx_to_svg', ''), '转换')
eq('stage: 问答', stageOfTool('ask_user_question', ''), '等你回答')

// ---- answerMemoryKey ----
eq('memory: 字体', answerMemoryKey({ header: '字体', question: '用哪个？' }) !== '', true)
eq('memory: 字号', answerMemoryKey({ header: '字号', question: '多少 pt？' }) !== '', true)
eq('memory: 保存类', answerMemoryKey({ header: '存 / 不存', question: '存不存？' }), '')
eq('memory: 删除类', answerMemoryKey({ header: '草稿', question: '保留还是删除？' }), '')
eq('memory: 结构', answerMemoryKey({ header: '结构确认', question: '是否照此搭建？' }), '')

// ---- auditPath ----
eq('auditPath 归一', auditPath('C:\\A\\B.PPTX'), 'c:/a/b.pptx')

// ---- parseDeliveryAudit ----
const callFrame = (id, name, args) => ({
  kind: 'event',
  event: { type: 'tool/call', data: { callId: id, name, arguments: JSON.stringify(args) } },
})
const resultFrame = (id, text) => ({
  kind: 'event',
  event: { type: 'tool/result', data: { toolCallId: id, message: { content: [{ type: 'text', text }] } } },
})
const file = 'C:/work/out/deck.pptx'
const passAudit = parseDeliveryAudit([
  callFrame('c1', 'pm_delivery_check', { pptx: file }),
  resultFrame('c1', 'OK (exit 0)\n  "errors": [],\n  "advisories": [ { "code": "font_portability" } ]'),
  callFrame('c2', 'pm_opc_validate', { pptx: file }),
  resultFrame('c2', 'OK (exit 0)'),
])
eq('audit 通过: delivery.ok', passAudit.delivery.ok, true)
eq('audit 通过: advisory 数', passAudit.delivery.advisoryCount, 1)
eq('audit 通过: opc.ok', passAudit.opc.ok, true)
eq('audit 通过: 绑定路径', passAudit.delivery.file, 'c:/work/out/deck.pptx')

const failAudit = parseDeliveryAudit([
  callFrame('c3', 'pm_delivery_check', { pptx: file }),
  resultFrame('c3', 'OK (exit 0)\n  "errors": [ { "code": "broken_ref" }, { "code": "x" } ]\n  "advisories": []'),
])
eq('audit 有错: delivery.ok', failAudit.delivery.ok, false)
eq('audit 有错: error 数', failAudit.delivery.errorCount, 2)

const crashedAudit = parseDeliveryAudit([
  callFrame('c4', 'pm_delivery_check', { pptx: file }),
  resultFrame('c4', 'FAILED (exit 2)'),
])
eq('audit 工具失败不误判通过', crashedAudit.delivery.ok, false)

const otherFile = parseDeliveryAudit([
  callFrame('c5', 'pm_delivery_check', { pptx: 'C:/other/x.pptx' }),
  resultFrame('c5', 'OK (exit 0) "errors": [] "advisories": []'),
])
eq('audit 绑定另一个文件', otherFile.delivery.file, 'c:/other/x.pptx')

// 助手用 pwsh 直接跑脚本时也要认
const pwshAudit = parseDeliveryAudit([
  callFrame('c6', 'pwsh', { command: 'python scripts/pptx_delivery_check.py "C:/work/out/deck.pptx"' }),
  resultFrame('c6', 'OK (exit 0)\n  "errors": []\n  "advisories": []'),
  callFrame('c7', 'pwsh', { command: 'python scripts/pptx_opc_validation.py C:/work/out/deck.pptx' }),
  resultFrame('c7', 'OK (exit 0)'),
])
eq('audit 认 pwsh 跑交付脚本', [Boolean(pwshAudit.delivery && pwshAudit.delivery.ok), Boolean(pwshAudit.opc && pwshAudit.opc.ok)], [true, true])
eq('audit pwsh 抓到文件路径', pwshAudit.delivery && pwshAudit.delivery.file, 'c:/work/out/deck.pptx')

console.log('')
console.log(failures === 0 ? '全部通过' : failures + ' 项失败')
process.exit(failures === 0 ? 0 : 1)
