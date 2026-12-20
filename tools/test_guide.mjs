// 小鲸娘功能地图渲染测试：只抽 WorkbenchGuide 纯展示组件，不启动 DSH、不写文件。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = fs.readFileSync(path.join(ROOT, 'client.js'), 'utf8')
const start = source.indexOf('    function WorkbenchGuide(props) {')
const end = source.indexOf('    function DocRow(props) {', start)
if (start < 0 || end < 0) throw new Error('无法抽取 WorkbenchGuide')
const block = source.slice(start, end)
const h = (type, props, ...children) => ({
  type,
  props: props || {},
  children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false),
})
const S = {
  card: {}, hint: {}, actionsRow: {}, primary: {}, button: {}, cardHead: {}, cardTitle: {}, cardNote: {},
}
const WorkbenchGuide = new Function('h', 'S', block + '\nreturn WorkbenchGuide')(h, S)
const called = []
const tree = WorkbenchGuide({
  onNew: () => called.push('new'),
  onGallery: () => called.push('gallery'),
  onTemplate: () => called.push('template'),
  onDrafts: () => called.push('drafts'),
  onResults: () => called.push('results'),
  onSettings: () => called.push('settings'),
  onAuthoring: () => called.push('authoring'),
  onUpdate: () => called.push('update'),
})
const text = (node) => {
  if (node === null || node === undefined) return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(text).join(' ')
  return text(node.children)
}
const hasMascotImage = (node) => {
  if (!node || typeof node !== 'object') return false
  if (Array.isArray(node)) return node.some(hasMascotImage)
  if (node.type === 'img' && node.props.src === '/ppt-workbench/mascot/dsh') return true
  return hasMascotImage(node.children)
}
const findButton = (label) => {
  let found = null
  const visit = (node) => {
    if (found || !node || typeof node !== 'object') return
    if (Array.isArray(node)) { node.forEach(visit); return }
    if (node.type === 'button' && text(node).includes(label)) { found = node; return }
    visit(node.children)
  }
  visit(tree)
  return found
}
const body = text(tree)
const results = []
const check = (name, ok) => {
  results.push({ name, ok })
  console.log((ok ? 'PASS ' : 'FAIL ') + name)
}
check('功能地图包含六个入口', ['新建', '效果库', '模板学习与更新', '我的草稿', '最近成品', '帮助与设置']
  .every((label) => body.includes(label)))
check('常见任务覆盖 PPT/学习/更新/草稿', ['第一次做 PPT', '学一个新模板', '更新效果库', '审核一份草稿']
  .every((label) => body.includes(label)))
check('包含小鲸娘形象与兜底字', hasMascotImage(tree) && body.includes('小鲸娘的提醒'))
const newButton = findButton('开始新建')
if (newButton && typeof newButton.props.onClick === 'function') newButton.props.onClick()
check('开始新建按钮动作可用', called.includes('new'))
const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
