// 一次性冒烟：把 client.js 里新加的素材弹窗抽出来，用假 React 渲染一遍，
// 1) 确认用到的 S.* 样式键都真实存在；2) 确认组件在“列表态 / 放大态”都能渲染出预期文字。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')

// ---- 1. 取出 S 字面量 ----
const sStart = source.indexOf('const S = {')
if (sStart < 0) throw new Error('找不到 const S')
let i = source.indexOf('{', sStart)
let depth = 0
let end = -1
for (let p = i; p < source.length; p += 1) {
  const ch = source[p]
  if (ch === '{') depth += 1
  else if (ch === '}') {
    depth -= 1
    if (depth === 0) { end = p; break }
  }
}
const sLiteral = source.slice(i, end + 1)
const MONO = 'mono'
const S = new Function('MONO', 'return (' + sLiteral + ')')(MONO)
console.log('S keys:', Object.keys(S).length)

// ---- 2. 取出组件块 ----
const blockStart = source.indexOf('const MATERIAL_KIND_LABEL')
const blockEnd = source.indexOf('function DraftsModal(props)')
if (blockStart < 0 || blockEnd < 0) throw new Error('找不到素材弹窗代码块')
const block = source.slice(blockStart, blockEnd)

const usedKeys = [...new Set([...block.matchAll(/\bS\.([A-Za-z0-9_]+)/g)].map((m) => m[1]))]
const missing = usedKeys.filter((key) => !(key in S))
console.log('S keys used by picker:', usedKeys.join(', '))
if (missing.length) {
  console.error('FAIL 缺少样式键:', missing.join(', '))
  process.exitCode = 1
} else {
  console.log('PASS 样式键齐全')
}

// ---- 3. 假 React 渲染 ----
const hookQueue = []
const React = {
  createElement: (type, props, ...children) => ({ type, props: props || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) }),
  useState: (initial) => {
    const value = hookQueue.length ? hookQueue.shift() : (typeof initial === 'function' ? initial() : initial)
    return [value === undefined ? (typeof initial === 'function' ? initial() : initial) : value, () => {}]
  },
  useEffect: () => {},
  useCallback: (fn) => fn,
  useMemo: (fn) => fn(),
  useRef: (value) => ({ current: value }),
}
const h = React.createElement

const text = (node) => {
  if (node === null || node === undefined) return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(text).join(' ')
  return text(node.children)
}

const freeze = (value) => Object.freeze(value)
const tray = [{ name: '内容-动态时间轴', kind: 'PAGE', pages: 1, pageNo: 1 }]
const props = {
  index: {
    categories: ['开场', '目录', '内容', '结尾'],
    items: [
      { cat: '开场', name: '开场-扫光动画', kind: 'OPEN', pages: 1, frames: 1 },
      { cat: '内容', name: '内容-动态时间轴', kind: 'PAGE', pages: 1 },
      { cat: '内容', name: '内容-图片轮播', kind: 'PAGE', pages: 18, img: [3, 4, 4, 4, 4, 4, 4, 4, 4, 3, 2, 3, 4, 4, 4, 4, 4, 2], frames: 18 },
    ],
  },
  tray,
  onPick: () => {},
  onClose: () => {},
}

// 先求值组件定义（拿到 MaterialKindLabel 等常量后，再直接调用）
const scope = { React, h, S, MATERIAL_KIND_LABEL: null, MATERIAL_STYLE: null }
const body = block.replace('const MATERIAL_KIND_LABEL', 'var MATERIAL_KIND_LABEL')
  .replace('const MATERIAL_STYLE', 'var MATERIAL_STYLE')
const freeShotUrl = (row, page) => (row && row.frames ? '/preview?name=' + encodeURIComponent(row.name) + '&page=' + page : '')
const freeShotPath = (row, page) => (row && row.frames ? 'C:/shots/' + row.name + '/p' + page + '.jpg' : '')
const evaluate = new Function('React', 'h', 'S', 'freeShotUrl', 'freeShotPath', body + '\nreturn { MaterialPicker, ConfirmDialog, SaveGateDialog, QueuePagePreview, mergeOrigRows, armClearKey, pageSlice, MATERIAL_KIND_LABEL, MATERIAL_STYLE }')
const lib = evaluate(React, h, S, freeShotUrl, freeShotPath)
console.log('kind labels:', JSON.stringify(lib.MATERIAL_KIND_LABEL))

// 列表态
hookQueue.length = 0
const listTree = lib.MaterialPicker(props)
const listText = text(listTree)
console.log('列表态文字片段:', listText.slice(0, 160).replace(/\s+/g, ' '))
const listOk = listText.includes('选择素材') && listText.includes('内容 (2)') && listText.includes('备选区 1 个')
console.log(listOk ? 'PASS 列表态渲染' : 'FAIL 列表态渲染')

// 放大态：第 3/18 页
hookQueue.length = 0
hookQueue.push(undefined, { ...props.index.items[2], page: 3 })
const zoomTree = lib.MaterialPicker(props)
const zoomText = text(zoomTree).replace(/\s+/g, ' ')
const zoomOk = zoomText.includes('第 3 / 18 页') && zoomText.includes('只翻这个素材的页') && zoomText.includes('内容-图片轮播') && zoomText.includes('本页需 4 张图')
console.log(zoomOk ? 'PASS 放大态渲染' : 'FAIL 放大态渲染：' + zoomText.slice(0, 200))
if (!(listOk && zoomOk)) process.exitCode = 1

// 空分类
hookQueue.length = 0
const emptyTree = lib.MaterialPicker({ ...props, tray: [] })
const emptyText = text(emptyTree).replace(/\s+/g, ' ')
console.log(emptyText.includes('备选区 0 个') ? 'PASS 空备选区' : 'FAIL 空备选区')


// 确认弹窗
const dialogText = text(lib.ConfirmDialog({ title: '图片太少啦', text: '图片太少啦，默认复用最后一张哦', detail: '需要 4 张，现在 2 张。', okLabel: '确定', cancelLabel: '再加点', onOk: () => {}, onCancel: () => {} })).replace(/\s+/g, ' ')
const dialogOk = dialogText.includes('图片太少啦') && dialogText.includes('再加点') && dialogText.includes('需要 4 张，现在 2 张')
console.log(dialogOk ? 'PASS ConfirmDialog 渲染' : 'FAIL ConfirmDialog 渲染: ' + dialogText.slice(0, 160))
if (!dialogOk) process.exitCode = 1

// 保存弹窗：三分支齐全、且不含任何图片节点
const saveTree = lib.SaveGateDialog({
  path: 'C:/work/out/deck.pptx',
  busy: false,
  note: '',
  blockers: ['交付自检'],
  blocking: true,
  onPreview: () => {},
  onSave: () => {},
  onDraft: () => {},
  onDelete: () => {},
  onRecheck: () => {},
})
const saveText = text(saveTree).replace(/\s+/g, ' ')
const findImages = (node) => {
  if (!node || typeof node !== 'object') return 0
  if (Array.isArray(node)) return node.reduce((sum, item) => sum + findImages(item), 0)
  const count = node.type === 'img' ? 1 : 0
  return count + findImages(node.children)
}
const imgCount = findImages(saveTree)
const saveOk = saveText.includes('预览 PPT')
  && saveText.includes('存到成品区')
  && saveText.includes('保存到草稿')
  && saveText.includes('删除并返回')
  && imgCount === 0
console.log(saveOk ? 'PASS SaveGateDialog 三分支且无预览图' : 'FAIL SaveGateDialog: ' + saveText.slice(0, 180) + ' imgs=' + imgCount)
if (!saveOk) process.exitCode = 1


// 缩略图与放大图
const hasImg = (node) => {
  if (!node || typeof node !== "object") return false
  if (Array.isArray(node)) return node.some(hasImg)
  if (node.type === "img") return true
  return hasImg(node.children)
}
const thumbOk = hasImg(listTree)
console.log(thumbOk ? "PASS 列表缩略图渲染" : "FAIL 列表缩略图渲染")
const zoomImgOk = hasImg(zoomTree)
console.log(zoomImgOk ? "PASS 放大态显示参考件图" : "FAIL 放大态显示参考件图")
if (!thumbOk || !zoomImgOk) process.exitCode = 1

// 页预览浮层：原稿页 / 素材页 / 缺图页
const rows = [
  { type: 'orig', pageNo: 1, pageLabel: 'P1', preview: 'C:/x/p01.png', hasText: true },
  { type: 'material', name: '内容-图片轮播', pages: 11, pageNo: 3, img: [3, 4, 4], frames: 11 },
  { type: 'orig', pageNo: 2, pageLabel: 'P2', preview: '', hasText: false },
]
const needOf = (row) => (Array.isArray(row.img) ? (row.img[(row.pageNo || 1) - 1] || 0) : 0)
const qp1 = text(lib.QueuePagePreview({ rows, index: 0, needOf, totalNeed: 10, onPrev: () => {}, onNext: () => {}, onClose: () => {} })).replace(/\s+/g, ' ')
const okOrig = qp1.includes('原稿 P1') && qp1.includes('第 1 / 3 张卡')
const qp2 = text(lib.QueuePagePreview({ rows, index: 1, needOf, totalNeed: 10, onPrev: () => {}, onNext: () => {}, onClose: () => {} })).replace(/\s+/g, ' ')
const okMat = qp2.includes('内容-图片轮播') && qp2.includes('第 3 / 11 页') && qp2.includes('本页需 4 张图') && qp2.includes('整册需 10 张')
const qp3 = text(lib.QueuePagePreview({ rows, index: 2, needOf, totalNeed: 10, onPrev: () => {}, onNext: () => {}, onClose: () => {} })).replace(/\s+/g, ' ')
const okNoImg = qp3.includes('还没有预览图') && qp3.includes('没有文字')
console.log(okOrig ? 'PASS 页预览-原稿' : 'FAIL 页预览-原稿')
console.log(okMat ? 'PASS 页预览-素材页信息' : 'FAIL 页预览-素材页信息: ' + qp2.slice(0, 160))
console.log(okNoImg ? 'PASS 页预览-缺图提示' : 'FAIL 页预览-缺图提示')
if (!(okOrig && okMat && okNoImg)) process.exitCode = 1

// 原稿合并：重复加入不增卡，新预览覆盖旧卡，旧预览不丢
const existing = [
  { id: 'a1', type: 'orig', path: 'C:/deck.pptx', pageNo: 1, pageLabel: 'P1', preview: '' },
  { id: 'a2', type: 'orig', path: 'C:/deck.pptx', pageNo: 2, pageLabel: 'P2', preview: 'C:/old/p02.png' },
]
const pagesIn = [
  { index: 1, texts: ['t'], images: 1 },
  { index: 2, texts: [], images: 0 },
  { index: 3, texts: ['x'], images: 2 },
]
const merged = lib.mergeOrigRows(existing, 'C:/deck.pptx', pagesIn, (pageNo) => (pageNo === 1 ? 'C:/new/p01.png' : ''))
const okMerge = merged.length === 3
  && merged[0].id === 'a1' && merged[0].preview === 'C:/new/p01.png'
  && merged[1].id === 'a2' && merged[1].preview === 'C:/old/p02.png' && merged[1].hasText === false
  && merged[2].pageNo === 3 && merged[2].preview === ''
console.log(okMerge ? 'PASS 原稿合并去重' : 'FAIL 原稿合并: ' + JSON.stringify(merged))
if (!okMerge) process.exitCode = 1

// 两段式清空：第一次点只进入待确认，第二次点同一个键才执行
const arm1 = lib.armClearKey('', 'queue')
const arm2 = lib.armClearKey('queue', 'queue')
const arm3 = lib.armClearKey('tray', 'queue')
const okArm = arm1.armed === false && arm1.next === 'queue'
  && arm2.armed === true && arm2.next === ''
  && arm3.armed === false && arm3.next === 'queue'
console.log(okArm ? 'PASS 两段式清空判定' : 'FAIL 两段式清空: ' + JSON.stringify({ arm1, arm2, arm3 }))
if (!okArm) process.exitCode = 1

// 列表分页：一页 12 个
const eighteen = Array.from({ length: 18 }, (_, index) => ({ name: 'n' + index }))
const firstPage = lib.pageSlice(eighteen, 0, 12)
const secondPage = lib.pageSlice(eighteen, 1, 12)
const okPage = firstPage.length === 12 && firstPage[0].name === 'n0' && firstPage[11].name === 'n11'
  && secondPage.length === 6 && secondPage[0].name === 'n12'
console.log(okPage ? 'PASS 列表分页 12/页' : 'FAIL 分页: ' + firstPage.length + '/' + secondPage.length)
if (!okPage) process.exitCode = 1





// 保存门禁：blocking 时出现两段式出口
const gateBlocked = text(lib.SaveGateDialog({
  path: 'x.pptx', busy: false, blocking: true, blockers: ['缺平滑'],
  onPreview: () => {}, onSave: () => {}, onDraft: () => {}, onDelete: () => {}, onRecheck: () => {},
})).replace(/\s+/g, ' ')
const okForce = gateBlocked.includes('我知道，仍要存') && gateBlocked.includes('先别存')
console.log(okForce ? 'PASS 保存门禁出口' : 'FAIL 保存门禁出口')
if (!okForce) process.exitCode = 1

// 效果19 双版本：版本按钮必须放进底部 bar（之前绝对定位被黑幕盖住点不到）
const clientSrc = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8')
const barAt = clientSrc.indexOf('S.lightboxBar')
const versionAt = clientSrc.indexOf('versions.length > 1 ? h(\'div\'', barAt)
const okVersions = barAt > 0 && versionAt > barAt && !clientSrc.includes("position: 'absolute', top: 16, left: '50%'")
console.log(okVersions ? 'PASS 效果19 版本按钮在 bar 内' : 'FAIL 效果19 版本按钮位置')
if (!okVersions) process.exitCode = 1

// 多参考件效果（2/11/13/17/19）：动效与自由创作提示词都必须带「先问版本」
const motionAt = clientSrc.indexOf("mode === 'motion'")
const variantCallAt = clientSrc.indexOf('pushVariantLines(lines)', motionAt)
const variantCalls = (clientSrc.match(/pushVariantLines\(lines\)/g) || []).length
const okVariant = motionAt > 0 && variantCallAt > motionAt && variantCalls === 1
  && clientSrc.includes('多参考件效果') && clientSrc.includes('不许默认挑一个参考件')
console.log(okVariant ? 'PASS 多参考件先问版本（动效/自由创作）' : 'FAIL 多参考件提示词')
if (!okVariant) process.exitCode = 1

// 内容稿台账：客户端入口 + 路由 + 检查器 --pages
const specSrc = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8')
const checkerSrc = fs.readFileSync(new URL('./check_against_plan.py', import.meta.url), 'utf8')
const okSpec = specSrc.includes('/ppt-workbench/page-spec') && specSrc.includes('只复查受影响页')
  && checkerSrc.includes("'--pages'")
console.log(okSpec ? 'PASS 内容稿台账入口/路由/--pages' : 'FAIL 内容稿台账接线')
if (!okSpec) process.exitCode = 1

// 交付检查卡 + 断点恢复接线
const gateSrc = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8')
const okGate = gateSrc.includes('/ppt-workbench/delivery-report') && gateSrc.includes('载入上次提示词')
  && gateSrc.includes('ppt-workbench-last-run')
console.log(okGate ? 'PASS 交付检查卡/断点恢复接线' : 'FAIL 交付检查卡接线')
if (!okGate) process.exitCode = 1

// 动效视频播放接线
const videoSrc = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8')
const okVideo = videoSrc.includes('/ppt-workbench/free-media') && videoSrc.includes('播放动效')
console.log(okVideo ? 'PASS 动效视频播放接线' : 'FAIL 动效视频接线')
if (!okVideo) process.exitCode = 1
