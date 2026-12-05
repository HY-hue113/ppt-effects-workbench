// 流程自检：从 client.js 抽真实的 pageImages（不再复制一份逻辑），覆盖固定页/动态素材/重复加入。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const text = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')

const start = text.indexOf('const FREE_ASSET_INDEX')
const block = text.slice(start, text.indexOf('FREE_ASSET_INDEX END', start))
const items = [...block.matchAll(/\{ cat: "([^"]+)", name: "([^"]+)", kind: "([^"]+)", pages: (\d+)(?:, img: \[([^\]]*)\])?/g)]
  .map((m) => ({
    cat: m[1],
    name: m[2],
    img: m[5] ? m[5].split(',').map((v) => Number(v.trim())) : [],
  }))
const find = (name) => {
  const item = items.find((row) => row.name === name)
  if (!item) throw new Error('素材不存在：' + name)
  return item
}

// 直接抽 client.js 里的真实现
const allLines = text.split('\r\n')
const fnStartLine = allLines.findIndex((line) => line.includes('const pageImages = (row) => {'))
if (fnStartLine < 0) throw new Error('找不到 pageImages')
let fnEndLine = fnStartLine
while (fnEndLine < allLines.length && allLines[fnEndLine] !== '    }') fnEndLine += 1
const fnSrc = allLines.slice(fnStartLine, fnEndLine + 1).join('\r\n')
const pageImages = new Function(fnSrc + '\r\nreturn pageImages')()
const need = (queue) => queue.reduce((sum, row) => sum + pageImages(row), 0)

const wheel = find('内容-图片轮播')
const slider = find('内容-中式滑块')
const love = find('开场-love字动')

const expect = (label, actual, wanted) => {
  const ok = actual === wanted
  console.log((ok ? 'PASS ' : 'FAIL ') + label + '：期望 ' + wanted + ' 实得 ' + actual)
  if (!ok) process.exitCode = 1
}

// 固定页：按参考件该页图片槽
expect('固定页 图片轮播 P3', pageImages({ type: 'material', name: wheel.name, img: wheel.img, pageNo: 3 }), wheel.img[2])
expect('固定页 中式滑块 P2', pageImages({ type: 'material', name: slider.name, img: slider.img, pageNo: 2 }), slider.img[1])
expect('原稿页不计', pageImages({ type: 'orig', pageNo: 1 }), 0)

// 动态素材：按用户选的图数（N 图 → M 页），不再用参考件某页的槽数
expect('动态 love 4 图', pageImages({ type: 'material', name: love.name, img: love.img, pageNo: 1, dyn: { rule: '2n+2' }, imgCount: 4 }), 4)
expect('动态 中式滑块 5 图', pageImages({ type: 'material', name: slider.name, img: slider.img, pageNo: 1, dyn: { rule: 'n+1' }, imgCount: 5 }), 5)
expect('动态素材未选图数退回参考页', pageImages({ type: 'material', name: love.name, img: love.img, pageNo: 1, dyn: { rule: '2n+2' } }), love.img[0])

// 固定页素材：按 spec 允许的最大照片数封顶，排除装饰图
const label = find('内容-动态标签')
const nav = find('内容-纵横导航')
const zipper = find('内容-压缩展开')
const blur = find('内容-模糊遮罩')
expect('纯矢量素材（max 0）需求 0', pageImages({ type: 'material', name: label.name, img: label.img, pageNo: 1, dyn: { rule: 'fixed', images: [0, 0] } }), 0)
expect('纵横导航每页 11 blip → 封顶 2', pageImages({ type: 'material', name: nav.name, img: nav.img, pageNo: 1, dyn: { rule: 'fixed', images: [0, 2] } }), 2)
expect('压缩展开每页 3 槽 → 3', pageImages({ type: 'material', name: zipper.name, img: zipper.img, pageNo: 1, dyn: { rule: 'fixed', images: [16, 16] } }), 3)
expect('模糊遮罩每页 2 槽、max 5 → 2', pageImages({ type: 'material', name: blur.name, img: blur.img, pageNo: 1, dyn: { rule: 'fixed', images: [1, 5] } }), 2)

// 混排 + 重复加入
const queue = [
  { type: 'orig', pageNo: 1 },
  { type: 'material', name: love.name, img: love.img, pageNo: 1, dyn: { rule: '2n+2' }, imgCount: 4 },
  { type: 'material', name: love.name, img: love.img, pageNo: 1, dyn: { rule: '2n+2' }, imgCount: 4 },
  { type: 'material', name: wheel.name, img: wheel.img, pageNo: 3 },
]
expect('混排（love×2 + 轮播 P3）', need(queue), 4 + 4 + wheel.img[2])
expect('动态 love 超上限按 5 封顶', pageImages({ type: 'material', name: love.name, img: love.img, pageNo: 1, dyn: { rule: '2n+2', images: [1, 5] }, imgCount: 9 }), 5)
console.log('全部通过')
