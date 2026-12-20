// 自包含路由契约测试：现场造 2 页 pptx + 2 张 png，验证关键路由；缺 Python 时 SKIP。
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath, pathToFileURL } from 'node:url'

const PLUGIN = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const WORKSPACE = process.env.DSH_WORKSPACE ? path.resolve(process.env.DSH_WORKSPACE) : path.resolve(PLUGIN, '..')
const tmp = path.join(WORKSPACE, 'tmp', 'route-fixture')
if (!process.env.DSH_WORKSPACE) process.env.DSH_WORKSPACE = WORKSPACE

function pythonPath() {
  if (process.env.DSH_PYTHON) return process.env.DSH_PYTHON
  try {
    const yml = fs.readFileSync(path.join(PLUGIN, 'cordis.patch.yml'), 'utf8')
    const match = yml.match(/pythonPath:\s*'([^']+)'/) || yml.match(/pythonPath:\s*"([^"]+)"/)
    if (match) return match[1]
  } catch (_error) { /* ignore */ }
  return 'python'
}

function makeFixture() {
  fs.mkdirSync(path.join(tmp, 'out'), { recursive: true })
  const script = path.join(tmp, 'make_fixture.py')
  fs.writeFileSync(script, [
    'from pptx import Presentation',
    'from pptx.util import Inches',
    'from PIL import Image',
    'import sys',
    'deck, image = sys.argv[1], sys.argv[2]',
    'prs = Presentation()',
    'prs.slides.add_slide(prs.slide_layouts[6])',
    'slide = prs.slides.add_slide(prs.slide_layouts[6])',
    'box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))',
    'box.text_frame.text = "route fixture"',
    'prs.save(deck)',
    'Image.new("RGB", (64, 36), (40, 80, 160)).save(image)',
  ].join('\n'), 'utf8')
  const deck = path.join(tmp, 'fixture.pptx')
  const image = path.join(tmp, 'fixture.png')
  execFileSync(pythonPath(), [script, deck, image], { stdio: 'pipe', windowsHide: true })
  return { deck, image }
}

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

let fixture
try {
  fixture = makeFixture()
} catch (error) {
  console.log('SKIP 路由契约：没有可用的 Python / python-pptx（' + String(error.message).slice(0, 120) + '）')
  process.exit(0)
}

const mod = await import(pathToFileURL(path.join(PLUGIN, 'lib', 'index.js')).href)
const routes = []
const skillProviders = []
const ctx = {
  tools: { register() {} },
  commands: { register() {} },
  webServer: { register(def) { routes.push(def); return () => {} } },
  agents: { list: () => [] },
  skills: { registerProvider(factory) { skillProviders.push(factory); return () => {} } },
  effect: (fn) => { if (typeof fn === 'function') { try { fn() } catch (_error) {} } },
}
mod.apply(ctx, { pythonPath: pythonPath() })
check('runtime skill wired', Array.isArray(mod.inject) && mod.inject.includes('skills')
  && skillProviders.length === 2, 'provider=' + skillProviders.length)

const post = async (routePath, body) => {
  const route = routes.find((item) => item.path === routePath)
  if (!route) return { status: -1, payload: { ok: false, error: 'route missing' } }
  const payload = JSON.stringify(body)
  const request = { method: 'POST', async *[Symbol.asyncIterator]() { yield Buffer.from(payload, 'utf8') } }
  let done
  const wait = new Promise((resolve) => { done = resolve })
  const response = { status: 0, text: '', writeHead(status) { this.status = status }, end(value) { this.text = String(value || ''); done() } }
  route.handler(request, response).catch((error) => { response.status = -1; response.text = JSON.stringify({ ok: false, error: String(error.message) }); done() })
  await wait
  let parsed = {}
  try { parsed = JSON.parse(response.text || '{}') } catch (_error) { parsed = {} }
  return { status: response.status, payload: parsed }
}

const imported = await post('/ppt-workbench/import-deck', { pptx: fixture.deck })
check('import-deck', imported.status === 200 && imported.payload.ok && imported.payload.deck.pages.length === 2,
  imported.payload.ok ? imported.payload.deck.pages.length + ' 页' : String(imported.payload.error))

const refilled = await post('/ppt-workbench/refill-images', { pptx: fixture.deck, images: [fixture.image] })
check('refill-images', refilled.status === 200 && refilled.payload.ok, refilled.payload.ok ? path.basename(refilled.payload.out) : String(refilled.payload.error))

const target = path.join(tmp, 'out', 'r20260101010101-abcd.pptx')
fs.copyFileSync(fixture.deck, target)
const postfixed = await post('/ppt-workbench/postfix', { pptx: target })
check('postfix', postfixed.status === 200 && postfixed.payload.ok === true,
  'errors=' + ((postfixed.payload.errors || []).length) + ' morphAdded=' + postfixed.payload.morphAdded)

const fileRoute = routes.find((item) => item.path === '/ppt-workbench/file')
const draft = await fileRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/file?action=draft&path=' + encodeURIComponent(target), method: 'GET' })
const draftPayload = await draft.json()
check('file draft', draft.status === 200 && draftPayload.ok === true, draftPayload.ok ? path.basename(draftPayload.path) : String(draftPayload.error))
// 清掉这次测试写进 drafts\ 的副本，别让「我的草稿」积一堆 fixture
if (draftPayload.ok && draftPayload.path) {
  await fileRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/file?action=delete&path=' + encodeURIComponent(draftPayload.path), method: 'GET' })
}

// 最近成品：桌面成品目录 / 工作区 out 按 mtime 倒序列出，并带上同名预览图
// 注意：配置里的 desktopDir 会覆盖测试参数，这里把 fixture 放进工作区 out/，不碰用户桌面
const recentDir = path.join(WORKSPACE, 'out')
fs.mkdirSync(recentDir, { recursive: true })
const recentDeck = path.join(recentDir, 'route-recent.pptx')
fs.copyFileSync(fixture.deck, recentDeck)
fs.copyFileSync(fixture.image, path.join(recentDir, 'route-recent.png'))
const recentRoute = routes.find((item) => item.path === '/ppt-workbench/recent')
const recent = await recentRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/recent?limit=5', method: 'GET' })
const recentPayload = await recent.json()
const recentHit = (recentPayload.files || []).find((item) => item.name === 'route-recent.pptx')
check('recent 成品列表', recent.status === 200 && recentPayload.ok === true && Boolean(recentHit),
  recentPayload.ok ? (recentPayload.files || []).length + ' 个' : String(recentPayload.error))
check('recent 带预览图', Boolean(recentHit && recentHit.preview && recentHit.preview.endsWith('route-recent.png')),
  recentHit ? String(recentHit.preview) : 'missing')
try { fs.rmSync(recentDeck, { force: true }); fs.rmSync(path.join(recentDir, 'route-recent.png'), { force: true }) } catch (_error) { /* ignore */ }

// 内容稿台账：保存 / 读取 / 导出
const callHandler = async (routePath, url, body) => {
  const route = routes.find((item) => item.path === routePath)
  if (!route) return { status: -1, payload: { ok: false, error: 'route missing' } }
  let done
  const wait = new Promise((resolve) => { done = resolve })
  const request = {
    method: body ? 'POST' : 'GET',
    url,
    async *[Symbol.asyncIterator]() { if (body) yield Buffer.from(JSON.stringify(body), 'utf8') },
  }
  const response = {
    status: 0, text: '',
    writeHead(status) { this.status = status },
    end(value) { this.text = String(value || ''); done() },
  }
  route.handler(request, response).catch((error) => {
    response.status = -1
    response.text = JSON.stringify({ ok: false, error: String(error.message) })
    done()
  })
  await wait
  let payload = {}
  try { payload = JSON.parse(response.text || '{}') } catch (_error) { payload = {} }
  return { status: response.status, payload }
}

const spec = { title: 'route-spec', confirmed: true, pages: [{ pageNo: 1, kind: 'material', material: '开场-词云', pageIn: 1, title: '词云', points: ['a'], numbers: ['1'], sources: ['s'] }] }
const specSave = await callHandler('/ppt-workbench/page-spec', 'http://127.0.0.1/ppt-workbench/page-spec?name=route-test', { spec })
const specLoad = await callHandler('/ppt-workbench/page-spec', 'http://127.0.0.1/ppt-workbench/page-spec?name=route-test')
check('page-spec 保存/读取', specSave.status === 200 && specLoad.status === 200 && specLoad.payload.ok === true)

const specExport = await callHandler('/ppt-workbench/page-spec/export', 'http://127.0.0.1/ppt-workbench/page-spec/export', { name: 'route-test' })
check('page-spec 导出讲稿', specExport.status === 200 && specExport.payload.ok === true && fs.existsSync(specExport.payload.path))

// 交付检查卡：postfix + 图文重叠（可选清单）合成报告，带规则版本
const delivery = await post('/ppt-workbench/delivery-report', { pptx: target, expect: { pages: 2, letters: 0 } })
const deliveryOk = delivery.status === 200 && delivery.payload && Array.isArray(delivery.payload.checks)
  && delivery.payload.checks.length >= 2 && Boolean(delivery.payload.ruleVersion)
check('delivery-report 交付检查卡', deliveryOk,
  deliveryOk ? (delivery.payload.ruleVersion + ' · ' + delivery.payload.checks.map((item) => item.status).join('/')) : String(delivery.payload && (delivery.payload.error || 'no checks')))

// 动效视频：free-media 相对路径（人工导出的 mp4）
const videoDir = path.join(WORKSPACE, 'free', 'previews', 'effect-videos')
fs.mkdirSync(videoDir, { recursive: true })
const videoFile = path.join(videoDir, '_route-test.mp4')
fs.writeFileSync(videoFile, Buffer.from('000000206674797069736F6D0000020069736F6D69736F32', 'hex'))
const mediaRoute = routes.find((item) => item.path === '/ppt-workbench/free-media')
const mediaResult = await mediaRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/free-media?rel=' + encodeURIComponent('previews/effect-videos/_route-test.mp4'), method: 'GET' })
check('free-media 动效视频', mediaResult && mediaResult.status === 200, '相对路径 mp4')

// 相对预览图（free-shot）：客户端不再写死绝对路径
const shotDir = path.join(WORKSPACE, 'free', 'previews', '_route-test')
fs.mkdirSync(shotDir, { recursive: true })
fs.copyFileSync(fixture.image, path.join(shotDir, 'p01.jpg'))
const shotRoute = routes.find((item) => item.path === '/ppt-workbench/free-shot')
const shotResult = await shotRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/free-shot?rel=' + encodeURIComponent('previews/_route-test/p01.jpg'), method: 'GET' })
check('free-shot', shotResult && shotResult.status === 200, '相对路径预览图')

const failed = results.filter((item) => !item.ok)
if (failed.length) process.exitCode = 1
process.exit(failed.length ? 1 : 0)
