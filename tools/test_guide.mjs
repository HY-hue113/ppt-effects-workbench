// 小鲸娘引导测试：现有新手引导扩展功能总览 + 小鲸娘形象，不启动 DSH、不写文件。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = fs.readFileSync(path.join(ROOT, 'client.js'), 'utf8')
const head = 'const TOUR_OVERVIEW = '
const start = source.indexOf(head)
const end = source.indexOf('      // 旧版队列流程', start)
if (start < 0 || end < 0) throw new Error('无法抽取 TOUR_OVERVIEW')
const literal = source.slice(start + head.length, end).trim()
const TOUR_OVERVIEW = new Function('return ' + literal)()
const multiHead = 'const questionIsMulti = '
const multiStart = source.indexOf(multiHead)
const multiEnd = source.indexOf('    const toggleAnswerChoice = ', multiStart)
if (multiStart < 0 || multiEnd < 0) throw new Error('无法抽取 questionIsMulti')
const questionIsMulti = new Function('return ' + source.slice(multiStart + multiHead.length, multiEnd).trim())()
const choiceHead = 'const toggleAnswerChoice = '
const choiceStart = source.indexOf(choiceHead)
const choiceEnd = source.indexOf('    // 从事件流里还原', choiceStart)
if (choiceStart < 0 || choiceEnd < 0) throw new Error('无法抽取 toggleAnswerChoice')
const toggleAnswerChoice = new Function('return ' + source.slice(choiceStart + choiceHead.length, choiceEnd).trim())()
const results = []
const check = (name, ok) => {
  results.push({ name, ok })
  console.log((ok ? 'PASS ' : 'FAIL ') + name)
}

check('功能总览覆盖六个入口与设置', Array.isArray(TOUR_OVERVIEW)
  && TOUR_OVERVIEW.length === 8
  && TOUR_OVERVIEW.map((step) => step.selector).join(',').includes('[data-tour="nav-new"]')
  && TOUR_OVERVIEW.some((step) => step.selector === '[data-tour="nav-template"]')
  && TOUR_OVERVIEW.some((step) => step.selector === '[data-tour="nav-drafts"]')
  && TOUR_OVERVIEW.some((step) => step.selector === '[data-tour="nav-result"]')
  && TOUR_OVERVIEW.some((step) => step.selector === '[data-tour="settings-open"]'))
const body = TOUR_OVERVIEW.map((step) => step.title + ' ' + step.body).join(' ')
check('总览文案说明三种模式与常见操作', ['动效', '学术', '自由创作', '模板学习与更新', '我的草稿', '最近成品']
  .every((label) => body.includes(label)))
check('顶部引导菜单加入功能总览入口', source.includes("key: 'overview'")
  && source.includes("label: '功能总览'")
  && source.includes('const openOverviewTour')
  && source.includes('openOverviewTour()')
  && source.includes('tourOverview'))
check('引导菜单只高亮一个当前项', source.includes('const current = choice.overview')
  && source.includes('(!tourOverview && mode === choice.mode'))
check('自动首次引导优先用总览', source.includes('setTourOverview(true)')
  && source.includes('const [tourOverview, setTourOverview]'))
check('现有引导框内嵌小鲸娘', source.includes('function DshMascot')
  && source.includes("'/ppt-workbench/mascot/dsh'")
  && source.includes('h(DshMascot, { size: 56 })')
  && source.includes('h(DshMascot, { size: 40 })')
  && source.includes("'aria-label': '小鲸娘新手导引'")
  && source.includes("}, '鲸')"))
check('导航目标带 data-tour 锚点', source.includes("'data-tour': 'nav-' + key"))
check('帮助页不再单列独立功能地图卡', !source.includes('WorkbenchGuide')
  && !source.includes('看小鲸娘功能地图'))
check('单选选项切换会清掉旧选中', toggleAnswerChoice(['A'], 'B', false).join('|') === 'B'
  && source.includes('toggleAnswerChoice(current, label, multi)'))
check('多选问题识别两种字段写法', questionIsMulti({ multiSelect: true }) === true
  && questionIsMulti({ multi_select: true }) === true
  && questionIsMulti({}) === false)
check('多选选项可以保留并取消旧选中', toggleAnswerChoice(['A'], 'B', true).join('|') === 'A|B'
  && toggleAnswerChoice(['A', 'B'], 'A', true).join('|') === 'B')
const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
