// 整页视图冒烟：把草稿 / 最近成品 / 效果库三个页面组件抽出来，用假 React 渲染，
// 1) 确认 page 模式不再套弹窗（没有 overlay）；2) 确认关键按钮与空状态文字存在；
// 3) 确认侧栏与视图接线（view=drafts/results/gallery）与 CSS 收口规则没丢。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')

let failures = 0
const check = (ok, label, detail) => {
  console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok || !detail ? '' : '：' + detail))
  if (!ok) failures += 1
}

// ---- S 字面量 ----
const sStart = source.indexOf('const S = {')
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
const S = new Function('MONO', 'return (' + source.slice(i, end + 1) + ')')()

// ---- 抽三个组件的源码块 ----
const between = (startMark, endMark) => {
  const start = source.indexOf(startMark)
  const stop = source.indexOf(endMark, start + startMark.length)
  if (start < 0 || stop < 0) throw new Error('抽取失败：' + startMark)
  return source.slice(start, stop)
}
const galleryBlock = between('    function PreviewGallery(props) {', '    // ---- 素材弹窗')
const draftsBlock = between('    function DraftsModal(props) {', '    // 最近成品整页')
const resultsBlock = between('    // 最近成品整页', '    function WorkbenchSection(props) {')

// ---- 假 React ----
const React = {
  createElement: (type, props, ...children) => ({
    type,
    props: props || {},
    children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false),
  }),
  useState: (initial) => [typeof initial === 'function' ? initial() : initial, () => {}],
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
const classes = (node, found = []) => {
  if (!node || typeof node !== 'object') return found
  if (Array.isArray(node)) { node.forEach((child) => classes(child, found)); return found }
  if (node.props && typeof node.props.className === 'string') found.push(node.props.className)
  classes(node.children, found)
  return found
}
const findByProp = (node, key, value) => {
  if (!node || typeof node !== 'object') return null
  if (Array.isArray(node)) {
    for (const child of node) {
      const hit = findByProp(child, key, value)
      if (hit) return hit
    }
    return null
  }
  if (node.props && node.props[key] === value) return node
  return findByProp(node.children, key, value)
}

const stubs = {
  React,
  h,
  S,
  MONO: 'mono',
  PathInput: (props) => h('input', { value: props.value || '' }),
  Lightbox: (props) => h('div', null, 'lightbox'),
  Segmented: (props) => h('div', { 'aria-label': props.label },
    (Array.isArray(props.options) ? props.options : []).map(([id, label]) => h('button', { key: id }, label))),
  AuthorDraftsPanel: (props) => h('div', null, 'author drafts panel'),
  shotFileUrl: (dir, file) => '/free-shot?rel=' + dir + '/' + file,
  window: { confirm: () => true, open: () => {}, localStorage: { getItem: () => null, setItem: () => {} } },
  document: { addEventListener: () => {}, removeEventListener: () => {} },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) }),
}
const exported = new Function(...Object.keys(stubs),
  galleryBlock + '\n' + draftsBlock + '\n' + resultsBlock
  + '\nreturn { PreviewGallery, DraftsModal, ResultsPage }')(...Object.values(stubs))

// ---- 草稿整页 ----
const drafts = [
  { path: 'D:\\work\\drafts\\20261212-a.pptx', name: 'a.pptx', preview: 'D:\\work\\drafts\\a.png' },
  { path: 'D:\\work\\drafts\\20261212-b.pptx', name: 'b.pptx', preview: '' },
]
const draftsPage = exported.DraftsModal({
  page: true, drafts,
  onClose: () => {}, onOpenNew: () => {}, onView: () => {}, onRemove: () => {}, onAdd: () => true, onStart: () => {},
})
const draftsText = text(draftsPage).replace(/\s+/g, ' ')
const draftsClasses = classes(draftsPage)
check(draftsClasses.includes('w-page w-page-drafts'), '草稿页带整页容器类名')
check(!draftsClasses.includes('w-page '), '草稿页不再复用弹窗 overlay', draftsClasses.join('|'))
check(draftsText.includes('我的草稿') && draftsText.includes('＋ 新建一册'), '草稿页标题与新建入口')
check(draftsText.includes('a.pptx') && draftsText.includes('继续编辑') && draftsText.includes('存到成品区') && draftsText.includes('删除文件'), '草稿卡片操作齐全')
check(!draftsText.includes('关闭'), '草稿整页没有「关闭」按钮')

const draftsEmpty = text(exported.DraftsModal({
  page: true, drafts: [], onClose: () => {}, onOpenNew: () => {}, onView: () => {}, onRemove: () => {}, onAdd: () => true, onStart: () => {},
})).replace(/\s+/g, ' ')
check(draftsEmpty.includes('还没有草稿'), '草稿空状态有提示')

// ---- 最近成品整页 ----
const items = [
  { path: 'D:\\Desktop\\Deepseek的ppt\\效果19.pptx', name: '效果19.pptx', mtime: Date.now() - 5 * 60000, size: 2.4 * 1024 * 1024, preview: 'D:\\x\\效果19.png' },
  { path: 'D:\\work\\free\\20261212\\成品.pptx', name: '成品.pptx', mtime: Date.now() - 26 * 3600000, size: 900 * 1024, preview: '' },
]
const resultsPage = exported.ResultsPage({
  items, desktop: 'D:\\Desktop\\Deepseek的ppt', busy: false, error: '',
  onRefresh: () => {}, onOpen: () => {}, onReveal: () => {}, onOpenNew: () => {},
})
const resultsText = text(resultsPage).replace(/\s+/g, ' ')
const resultsClasses = classes(resultsPage)
check(resultsClasses.includes('w-page w-page-results'), '成品页带整页容器类名')
for (const label of ['最近成品', '预览图', '页级编辑', '打开 PPT', '复制路径', '在文件夹中显示', '刷新']) {
  check(resultsText.includes(label), '成品页有「' + label + '」')
}
check(resultsText.includes('5 分钟前') && resultsText.includes('2.4 MB'), '成品页显示相对时间与体积')
check(!resultsText.includes('预览图 预览图'), '成品页不重复渲染')

const resultsEmpty = text(exported.ResultsPage({
  items: [], desktop: '', busy: false, error: '', onRefresh: () => {}, onOpen: () => {}, onReveal: () => {}, onOpenNew: () => {},
})).replace(/\s+/g, ' ')
check(resultsEmpty.includes('还没有成品'), '成品空状态有提示')

const resultsError = text(exported.ResultsPage({
  items: [], desktop: '', busy: false, error: '读取最近成品失败：x', onRefresh: () => {}, onOpen: () => {}, onReveal: () => {}, onOpenNew: () => {},
})).replace(/\s+/g, ' ')
check(resultsError.includes('读取最近成品失败'), '成品读取失败有提示')

// ---- 效果库整页 ----
const galleryItems = [
  { id: '效果12', group: 'motion', kind: 'page', name: '目录-滑动显示', summary: '两段式目录', thumb: 'data:,', frames: 3, shotDir: 'previews/12' },
]
const galleryPage = exported.PreviewGallery({
  page: true, items: galleryItems, title: '效果库',
  families: [{ family: '动效', count: 23 }, { family: '学术', count: 12 }],
  activeFamily: '全部', totalCount: 35, onFamily: () => {},
  search: '', onSearch: () => {}, onPick: () => {}, onClose: () => {}, pageSize: 12,
})
const galleryText = text(galleryPage).replace(/\s+/g, ' ')
const galleryClasses = classes(galleryPage)
check(galleryClasses.includes('w-page w-page-gallery'), '效果库页带整页容器类名')
for (const label of ['效果库', '动效 (23)', '学术 (12)', '全部 (35)', '目录-滑动显示']) {
  check(galleryText.includes(label), '效果库页有「' + label + '」')
}
check(Boolean(findByProp(galleryPage, 'placeholder', '搜索效果名 / 说明')), '效果库页有搜索框')
check(!galleryText.includes('单击选中 · 角标/双击放大'), '整页模式不再显示弹窗操作提示')
check(galleryText.includes('回到第 2 步'), '整页模式提示点选后回第 2 步')

// ---- 接线：侧栏 / CSS / 视图 ----
check(/setNavActive\('gallery'\); setView\('gallery'\)/.test(source), '侧栏「效果库」切到整页视图')
check(/setNavActive\('drafts'\); setView\('drafts'\)/.test(source), '侧栏「我的草稿」切到整页视图')
check(/setNavActive\('result'\); setView\('results'\)/.test(source), '侧栏「最近成品」切到整页视图')
check(source.includes('className: \'w-content\''), '内容列有 w-content 标记')
check(source.includes('[data-view="drafts"] .w-content > *:not(.w-page-drafts)'), 'CSS 收口：草稿整页')
check(source.includes('[data-view="results"] .w-content > *:not(.w-page-results)'), 'CSS 收口：成品整页')
check(source.includes('[data-view="gallery"] .w-content > *:not(.w-page-gallery)'), 'CSS 收口：效果库整页')
check(source.includes('[data-view="help"] .w-content > *:not(.w-page-help)'), 'CSS 收口：帮助整页')
check(source.includes("view === 'gallery' ? h(PreviewGallery, {"), '主区渲染效果库整页')
check(source.includes("view === 'results' ? h(ResultsPage, {"), '主区渲染成品整页')
check(source.includes("view === 'drafts' ? h(DraftsModal, {"), '主区渲染草稿整页')

// 第 1 步：三个长条选模式、不再放「我的草稿」按钮；设置 / 固定顺序搬到帮助
check(source.includes("MODES.map(([value, label]) => h('button'"), '第 1 步用三个长条选模式')
const modeCardAt = source.indexOf("className: 'w-new-mark w-k-mode' }, '1. 选择模式'")
const modeCard = source.slice(modeCardAt, modeCardAt + 1400)
check(modeCardAt > 0 && !modeCard.includes('我的草稿'), '模式卡不再有「我的草稿」按钮')
check(source.includes("className: 'w-page-help w-help-card w-help-tabs'")
  && source.includes("className: 'w-page-help w-help-card w-help-pane'")
  && source.includes('[data-view="new"] .w-help-card'),
  '帮助页分类容器/卡片已标类，新建视图隐藏')
check(source.includes('const HELP_TABS = [') && source.includes("['guide', '快速上手']")
  && source.includes("['settings', '位置与设置']") && source.includes("['support', '疑难与文档']")
  && !source.includes("['tools', '底层工具']"),
  '帮助页三个用户分类：快速上手 / 位置与设置 / 疑难与文档')
check(source.includes("'data-help-tab': helpTab")
  && source.includes('[data-help-tab="guide"] .w-content > .w-help-pane'),
  '帮助页分类切换由 data-help-tab 驱动')
check(source.includes("setView('help'); setNavActive('help'); setHelpTab('settings')"),
  '顶栏「工作台设置」直达帮助页设置分类')
check(source.includes('打开手动兜底面板') && source.includes("id: 'advanced-tools'"),
  '帮助页底层工具提供手动兜底面板入口')
check(source.includes('Object.fromEntries(') && source.includes('TOOL_GROUPS.map((group) => [group.title, true])'),
  '帮助页底层工具默认折叠，搜索时展开')
check(source.includes("'返回工作台'"), '帮助页保留返回工作台入口（窄屏隐藏侧栏时可用）')
check(source.includes('保存位置') && source.includes('成品区（保存成品）')
  && source.includes('工作区（草稿和中间文件）')
  && source.includes('setupConfig && setupConfig.desktopDir')
  && source.includes('修改保存位置 / 路径配置'),
  '位置与设置里展示成品区/工作区并给出修改入口')
check(source.includes("'保存位置与环境'") && source.includes('高级路径与环境')
  && source.includes('setupAdvancedOpen'),
  '路径弹窗先给成品区，工作区/效果库/环境收进高级')
check(!source.includes('outputDir') && !source.includes('默认输出目录'),
  '删除与成品区重复的默认输出目录设置')
check(source.includes("if (payload.config && payload.config.workspaceRoot) WORKSPACE_DIR")
  && source.includes("if (payload.config && payload.config.libraryRoot) LIB_PATH"),
  '保存路径后立即刷新客户端工作区/效果库路径')
check(source.includes("pickDirectory: ctx.uiWorkspace")
  && source.includes("typeof ctx.uiWorkspace.pickDirectory === 'function'")
  && source.includes("folderInputRow('desktopDir'")
  && source.includes("folderInputRow('workspaceRoot'")
  && source.includes("folderInputRow('libraryRoot'")
  && source.includes("'选择文件夹'"),
  '路径配置弹窗使用 DSH 目录选择器，成品区/工作区/效果库均可选')
check(source.includes("'自动检查通过'") && source.includes("'自动检查有 '")
  && source.includes('路径类可用「选择文件夹」改'),
  '配置弹窗给出自动检查摘要和缺项处理提示')
check(source.includes('遇到问题') && source.includes('检查并修复')
  && source.includes('展开高级诊断') && source.includes('收起高级诊断'),
  '疑难与文档先给可用操作，技术项收进高级诊断')
check(source.includes("repairOpen ? h('div'")
  && source.includes('REPAIR_FOLDER_FIELDS') && source.includes('REPAIR_FILE_FIELDS')
  && source.includes("'选择 Python'") && source.includes("'选择 PowerPoint'")
  && source.includes('保存并重新检查') && source.includes('只自动检查，不会自动安装软件'),
  '疑难与文档提供「检查并修复」流程：自动检查、按项选择路径/程序、保存后复查')
check(source.includes('复制诊断信息') && source.includes('查看高级诊断')
  && source.includes('buildRepairReport') && source.includes('legacyCopyText')
  && source.includes('工作台插件文件缺失：在 DSH 插件管理里'),
  '检查并修复提供诊断复制/高级诊断跳转，字体和插件问题有具体步骤')
check(source.includes('当前环境不能打开文件夹选择器')
  && source.includes('当前环境不能读取本地文件路径')
  && source.includes('复制失败；请截图本窗口')
  && source.includes("const openDiagnostics = () => {")
  && source.includes('setHelpDiagnosticsOpen(true)'),
  '选择器/剪贴板不可用时都有可见 fallback 提示，高级诊断跳转真实展开')
check(source.includes('const [helpDiagnosticsOpen, setHelpDiagnosticsOpen] = React.useState(false)')
  && (source.match(/display: helpDiagnosticsOpen \? 'block' : 'none'/g) || []).length >= 2,
  '自检文档与 Host 诊断默认隐藏，展开高级诊断后才显示')
check(source.includes("onClick: () => setAdvancedOpen(false) }, '收起')"),
  '手动兜底面板提供明确的收起按钮')

// 分步模型：每个模式自己的步骤 + 按 data-mode/data-step 收口卡片
check(source.includes('const MODE_STEPS = {') && source.includes("key: 'effect'") && source.includes("key: 'material'"),
  '动效拆成 选效果 / 填素材 两步')
check(source.includes('[data-mode="${modeName}"][data-step="${index + 1}"] div:has(> div > .w-k-'), '按模式 + 步骤生成收口 CSS')
check(source.includes('className: \'w-new-mark w-k-effect\'') && source.includes('className: \'w-new-mark w-k-material\''),
  '动效两张卡分别标了 w-k-effect / w-k-material')
check(source.includes("key: 'palette'") && source.includes("key: 'layout'") && source.includes("key: 'logo'"),
  '学术拆成 配色 / 版式 / 校徽 三步')
check(source.includes('className: \'w-new-mark w-k-palette\'') && source.includes('className: \'w-new-mark w-k-layout\'')
  && source.includes('className: \'w-new-mark w-k-logo\''), '学术三张卡分别标了 palette / layout / logo')
check(source.includes("key: 'path'") && source.includes("key: 'queue'") && source.includes("key: 'assets'"),
  '自由创作拆成 路径 / 页序 / 图片文案 三步')
check(source.includes('className: \'w-new-mark w-k-path\'') && source.includes('className: \'w-new-mark w-k-queue\'')
  && source.includes('className: \'w-new-mark w-k-assets\''), '自由创作三张卡分别标了 path / queue / assets')
check(!source.includes("'下一步建议'"), '「下一步建议」卡已删除（所有模式）')
check(source.includes("'高级工具（工作区 / 换图 / 拼字）'") && source.includes('const [freeToolsOpen, setFreeToolsOpen]'),
  '基础准备 / 修改工具收进「高级工具」折叠')
check(source.includes('minHeight: 250') && source.includes('height: 120, borderRadius: 6'),
  '页序预览区加大（250 高、120 缩略图）')
check(source.includes('<PalettePicker') || source.includes('h(PalettePicker, { value: palette, onChange: setPalette, big: true })'),
  '配色选择器用大色块模式')
check(source.includes("'data-mode': mode"), '根节点带 data-mode')

// P3：自由创作第 3 步改成「打开编辑器」，旧队列留一份 legacy 回退
check(source.includes("key: 'editor'") && source.includes("'3. 打开编辑器'"), '自由创作第 3 步是打开编辑器')
check(source.includes('const LEGACY_FREE_STEPS') && source.includes("freeLegacy ? h('div', { id: 'stage-free-pages'"),
  '旧队列 / 素材卡收进 legacy 回退')
check(source.includes("className: 'w-new-mark w-k-editor'"), '编辑器卡标了 w-k-editor')
check(source.includes("'/ppt-workbench/compose-open?run='"), '客户端调 compose-open 起编辑器')
check(source.includes("'/ppt-workbench/compose?run='"), '客户端读 compose 状态')
check(source.includes('组合稿：') && source.includes('只按效果重建动效'),
  '提示词带「组合稿 + 只补动效」约束')
const hostSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'lib', 'index.js'), 'utf8')
check(hostSrc.includes("path: '/ppt-workbench/compose-open'") && hostSrc.includes("path: '/ppt-workbench/compose'"),
  '宿主有 compose-open / compose 路由')
check(source.includes("'&effect=' + encodeURIComponent(composeEffect.trim())"), '效果编号传给 compose-open')
check(source.includes('组合稿还没提交：先回编辑器点'), '确认页提示组合稿未提交/0 页')
check(source.includes('改用页级编辑器'), '旧版队列能切回新版编辑器')
const serverSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'page_editor_server.py'), 'utf8')
const pageEditorSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'page_editor.py'), 'utf8')
const materialGroupsSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'build_material_groups.py'), 'utf8')
const editorHtmlSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'page_editor.html'), 'utf8')
const clientSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')
const freeKitSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'free_kit.py'), 'utf8')
const editorScripts = [...editorHtmlSrc.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
let editorScriptError = ''
for (const match of editorScripts) {
  try { new Function(match[1]) } catch (error) { editorScriptError = error.message; break }
}
check(editorScripts.length > 0 && !editorScriptError,
  '页级编辑器的内联脚本语法正确' + (editorScriptError ? '：' + editorScriptError : ''))
check(serverSrc.includes("'/api/render-status'") && serverSrc.includes('total_pages'), '编辑器有渲染进度接口')
check(editorHtmlSrc.includes('预览渲染中 ') && editorHtmlSrc.includes('renderNote'), '编辑器显示渲染进度（N / 总页数）')
check(serverSrc.includes('def image_refs') && serverSrc.includes('def apply_images'), '图片槽覆盖背景/填充/图片形状')
check(serverSrc.includes('offscreen') && editorHtmlSrc.includes('在画布外'), '标注画布外的轮播图')
check(serverSrc.includes('def apply_images') && serverSrc.includes('assign'), '支持按页指定图片顺序')
check(editorHtmlSrc.includes('insTabs') && editorHtmlSrc.includes('renderImagePanel')
  && !editorHtmlSrc.includes('data-mode="object"') && !editorHtmlSrc.includes('data-mode="fill"')
  && !editorHtmlSrc.includes('tabFill'), '页级编辑器只保留图片页签')
check(editorHtmlSrc.includes("if (shape.kind !== 'image') return;")
  && editorHtmlSrc.includes('imgObjectSection') && !editorHtmlSrc.includes('当前文本框')
  && !editorHtmlSrc.includes('renderFillPanel') && !editorHtmlSrc.includes('pendingText.size'),
  '页级编辑器去掉文本功能：只留图片热区和图片内容编辑')
check(serverSrc.includes("'/api/page-images'") && editorHtmlSrc.includes('renderPageImgs'), '面板里能看到本页的图（含画布外）')
check(!editorHtmlSrc.includes('id="imgDrawer"'), '换图抽屉已移除')
check(editorHtmlSrc.includes('按页分配') && editorHtmlSrc.includes('renderAssignBox'), '面板里有按页分配')
check(serverSrc.includes('def image_refs') && serverSrc.includes("'/api/images'"), '换图接口：槽位统计 + 批量替换')
check(editorHtmlSrc.includes('全册换图') && editorHtmlSrc.includes('runImageFill'), '换图（本页默认 + 全册高级）')
check(serverSrc.includes("'/api/box'") && serverSrc.includes('save_pptx_inplace'), '旧 /api/box 接口保留兼容（界面不再调用）')
check(!editorHtmlSrc.includes('function attachDrag') && !editorHtmlSrc.includes("fetch('/api/box'")
  && !editorHtmlSrc.includes("classList.contains('hnd')")
  && editorHtmlSrc.includes('只改内容；位置、大小等版式请在生成流程或 PowerPoint 里调整'),
  '页级编辑器只改内容，不提供拖动/缩放位置大小')
check(editorHtmlSrc.includes("el.onclick = (event) => { event.stopPropagation(); select(shape); }")
  && editorHtmlSrc.includes("el.classList.add('on')") && !editorHtmlSrc.includes("className = 'hnd '"),
  '仍可点选对象，但不生成缩放控制点')
check(serverSrc.includes('def ensure_pdf') && serverSrc.includes('def pdf_png'), '预览走 PDF + PyMuPDF 渲染')
check(serverSrc.includes('chunk=8') && serverSrc.includes("'--no-compare'"), '组合稿预览按批渲染（不再逐页开会）')
check(serverSrc.includes('replaced-%s.pptx'), '换原稿时先存快照再重建')
check(source.includes('换一份新的'), '可以清空组合稿另开一份')
check(serverSrc.includes("--effect") && serverSrc.includes("'effect': (effect or '')"), '组合稿服务接收 --effect 并写进 compose.json')
check(source.includes('要套的效果编号（可选）') && source.includes('composeEffect.trim()'), '自由创作可填效果编号并写进提示词')
check(source.includes('修改模式要先填原稿 pptx 路径'), '修改模式没原稿时拦住并提示')
check(hostSrc.includes('--compose') && hostSrc.includes('composeServers'), '宿主按 run 复用编辑器实例')
// 导航按钮在下面（内容之后），不在顶部
check(source.includes('最后一步：确认后点上面的「开始制作（工作台）」'), '页脚有上一步 / 下一步（最后一步给发起提示）')
check(source.includes("'下一步：' + stepPlan[stepIndex].title"), '页脚提示下一步做什么')
check(!source.includes('> .cardHead >'), 'CSS 不再引用不存在的 .cardHead 类')
check(!source.includes('data-step="1"] div:has'), '旧的步骤 :has 收口已移除')
check(!source.includes('我要做什么'), '「我要做什么」四张卡已删除')

// 点选效果后回第 2 步
const pickAt = source.indexOf('const pickFromGalleryPage = (item) => {')
const pickBody = source.slice(pickAt, pickAt + 520)
check(pickAt > 0 && pickBody.includes('setStep(2)') && pickBody.includes("setView('new')"), '点选效果回第 2 步')
check(pickAt > 0 && pickBody.includes("setMode('motion')") && pickBody.includes("setMode('academic')"), '点选效果同时切到对应模式')

// ---- P0：缩略图拖拽排序 / 自动填文本 / 只重渲脏页 ----
check(editorHtmlSrc.includes('.thumb.drop') && editorHtmlSrc.includes('放这里'), '缩略图有 .thumb.drop 高亮')
check(editorHtmlSrc.includes('function wireThumbDrag') && editorHtmlSrc.includes('box.draggable = true'),
  '缩略图可拖动排序')
const dropBlock = editorHtmlSrc.slice(editorHtmlSrc.indexOf("box.addEventListener('drop'"))
const dropBody = dropBlock.slice(0, dropBlock.indexOf("  }" + ")") + 1)
check(dropBody.includes("pageOp('move'"), '松手（drop）时才调 /api/page/move', dropBody.slice(0, 120))
const dragoverAt = editorHtmlSrc.indexOf("box.addEventListener('dragover'")
const dragleaveAt = editorHtmlSrc.indexOf("box.addEventListener('dragleave'")
const dragoverBody = editorHtmlSrc.slice(dragoverAt, dragleaveAt > dragoverAt ? dragleaveAt : dragoverAt + 700)
check(dragoverAt > 0 && !dragoverBody.includes('pageOp(') && !dragoverBody.includes('fetch('),
  'dragover 只改高亮、不发请求')
check(editorHtmlSrc.includes('if (dragging) return;'), '拖拽过程中暂停缩略图轮询（零请求）')
check(editorHtmlSrc.includes('async function waitDirty'), '换图后只等脏页重渲（waitDirty）')
check(serverSrc.includes('class ComRender') && serverSrc.includes('def refresh_pages'),
  '服务端有常驻 COM 渲染器 + refresh_pages')
check(serverSrc.includes("result['pendingRender'] = self.mark_dirty_pages(dirty") && serverSrc.includes("result['rendered'] = []"),
  '/api/apply 只标脏，不自动重渲（等点「渲染」）')
check(serverSrc.includes("'dirty': sorted(self.stale_pages)"), '/api/render-status 报脏页')
check(serverSrc.includes("'/api/fill'") && serverSrc.includes('def fill_plan') && serverSrc.includes('def fill_slide'),
  '旧 /api/fill 接口保留兼容（页级编辑器 UI 不再调用）')
check(serverSrc.includes('access-control-allow-origin'), '旧跨端口接口仍放行 CORS（兼容）')
check(!source.includes('自动填文本（单页快填）') && !source.includes('setFillOpen')
  && !source.includes('requestFill') && !source.includes('composeBaseUrl'),
  '工作台不再直接往页级编辑器写文本')
check(source.includes("'文案 / 资料（可选，整份文档）'")
  && source.includes('文本由后台会话读取并填写/改写；页级编辑器不再改字、填文本。'),
  '三模式共用文案/资料入口，文本交给后台会话')
check(source.includes('不要重排页序、不要换图；文案由你处理')
  && source.includes('文本 / 文案：由你在会话中按用户资料或开工前问答填写、改写；工作台页级编辑器不再提供改字、填文本，所有模式一致。')
  && source.includes('排页序、换图、换色在编辑器里做；文案由后台会话处理'),
  '自由创作与提示词把文本交给后台，三模式一致')
const stageRunAt = source.indexOf("id: 'stage-run'")
const stageRunSrc = stageRunAt > 0 ? source.slice(stageRunAt, stageRunAt + 2600) : ''
check(stageRunSrc.includes("'文案 / 资料（可选，整份文档）'")
  && stageRunSrc.includes('文本由后台会话读取并填写/改写；页级编辑器不再改字、填文本。'),
  '确认发起卡三模式共用文案/资料入口')

// 页级编辑器的文本 UI 已删除；服务端旧接口暂时保留兼容
check(serverSrc.includes('def split_for_pages') && serverSrc.includes('from split_text import'),
  '服务端 split_text 按页拆接口保留（页级编辑器 UI 不再调用）')
check(serverSrc.includes("'/api/fill-document'") && serverSrc.includes('def save_fill_document'),
  '旧 /api/fill-document 服务端接口保留（页级编辑器 UI 不再调用）')
check(serverSrc.includes("payload.get('split')") && serverSrc.includes("payload.get('items')"),
  '/api/fill 支持 split / items / 单页三种入参')
check(serverSrc.includes("summary['titleShape']"), '批量接口仍给单页兼容字段（工作台那块不坏）')
check(serverSrc.includes("summary['pendingRender'] = self.mark_dirty_pages(pages_used"), '批量写入只标脏，不自动重渲')

// 交互细节：拖排序不重渲 / 选框不残留 / 空白处取消选中 / 文案不误导
check(serverSrc.includes('def permute_previews'), '拖排序只搬预览图、不整册重渲')
check(serverSrc.includes("print('[move]"), '拖排序日志记「搬了几张图 / 0 次重渲」')
check(editorHtmlSrc.includes('function clearSelection')
  && editorHtmlSrc.includes("el.classList.remove('on')")
  && !editorHtmlSrc.includes("querySelectorAll('.hnd')"),
  '切换选中时清掉上一个选框')
check(editorHtmlSrc.includes("$('stage').addEventListener('click'"), '点画面空白处取消选中')
check(editorHtmlSrc.includes('thumbsHint') && editorHtmlSrc.includes('拖动缩略图调整页序'), '缩略图栏有拖排序提示')
check(editorHtmlSrc.includes('保存修改（写回组合稿）'), '组合模式下保存按钮文案不误导')
check(editorHtmlSrc.includes('图直接搬家') && editorHtmlSrc.includes('state.stamp = Date.now()'),
  '拖排序后换版本戳、不吃浏览器缓存')

// 按键体检：重复按钮删掉、剩下的都在、异步面板不串味
check(!editorHtmlSrc.includes('id="openImg"') && !editorHtmlSrc.includes('id="openFill"'),
  '删掉头部的「换图 / 填文本」（右侧页签就够了）')
check(!editorHtmlSrc.includes('id="upPage"') && !editorHtmlSrc.includes('id="downPage"'),
  '删掉「上移 / 下移」（拖缩略图就行）')
check(editorHtmlSrc.includes('id="addMat"') && editorHtmlSrc.includes('id="submitCompose"'),
  '＋素材页 / 提交组合稿 还在（复制删除已挪到缩略图角标）')
check(editorHtmlSrc.includes("if (state.insMode !== 'image') return;"),
  '换图面板异步回来时先看页签，别盖掉别的面板')
check(editorHtmlSrc.includes('配色：未改'), '配色下拉没换色时显示「未改」，不假装已换')
check(serverSrc.includes('self.stale_pages.intersection_update(range(1, (Handler.total_pages or 0) + 1))'),
  '插 / 删页后对账总页数与脏页表')

check(serverSrc.includes('if self.prefetch_active:') && serverSrc.includes('跟预渲染抢实例'),
  '整册预渲染在跑时不再为缩略图单独开 PowerPoint')
check(serverSrc.includes('Handler.total_pages = int(result.get(') && serverSrc.includes('这里必须写类属性'),
  '插 / 删页用类属性对账（Handler 是每请求新建实例的）')

// 界面减肥：删掉冗余的「清空预览」、待保存处数写进保存按钮、检查文案说人话
check(!editorHtmlSrc.includes('id="fillReset"') && !editorHtmlSrc.includes('清空预览'),
  '删掉「清空预览」（切页 / 切页签 / 写入后本来就会清）')
check(editorHtmlSrc.includes("'保存换图 · ' + pending + ' 处'"),
  '待保存处数直接写在保存按钮上')
check(editorHtmlSrc.includes("save.classList.toggle('pending'") && editorHtmlSrc.includes('#save.pending'),
  '有未保存改动时保存按钮描琥珀边')
check(editorHtmlSrc.includes('检查：残留'), '保存后的检查文案改成「检查：残留 / 溢出」')

// 一/二批：页操作挪到缩略图、放映改图标、旧版队列只在出错时出现、填文本默认收起、长稿拖动
check(!editorHtmlSrc.includes('id="dupPage"') && !editorHtmlSrc.includes('id="delPage"')
  && editorHtmlSrc.includes('thumbActs'), '复制 / 删除挪到缩略图悬停角标')
check(editorHtmlSrc.includes("dup.title = '复制第 '") && editorHtmlSrc.includes("del.title = '删除第 '"),
  '角标作用在你指的那一页，不是当前页')
check(editorHtmlSrc.includes('wireThumbAutoScroll'), '拖到缩略图列表上下边缘自动滚动')
check(editorHtmlSrc.includes("box.addEventListener('dblclick'"), '双击缩略图可精确移到第 N 页')
check(editorHtmlSrc.includes('id="pendingBar"') && editorHtmlSrc.includes('还没保存'), '有未保存时出琥珀提示条')
check(editorHtmlSrc.includes('Shift+F5') && editorHtmlSrc.includes('会抢焦点'), '放映本页改图标 + Shift+F5')
check(source.includes('setComposeError') && source.includes("composeError ? h('button'"),
  '「打不开？切回旧版队列」只在编辑器起不来时出现')

check(serverSrc.includes('def mark_dirty_pages') && serverSrc.includes('self.mark_all_dirty()'),
  '编辑/页操作只标脏、只作废旧图，不再起整册预渲染')
check(serverSrc.includes("elif path == '/api/render'") && serverSrc.includes("self.refresh_pages(pages, reason='manual')"),
  '手动「渲染」走 /api/render 统一出图')

// 第三批：真撤销
check(serverSrc.includes("'/api/undo'") && serverSrc.includes('def undo_once'), '服务端有撤销（/api/undo + undo_once）')
check(serverSrc.includes("if not path.name.startswith('redo-')"), '撤销列表排除 redo 备份（否则会原地打转）')
check(serverSrc.includes("'-%06d'"), '快照文件名带微秒，同一秒两次操作不互相覆盖')
check(serverSrc.includes('os.replace(temp, deck)'), '恢复快照先写临时文件再替换（读不到半个文件）')
check(editorHtmlSrc.includes("fetch('/api/undo'") && editorHtmlSrc.includes('已撤销「'), '编辑器「撤销」按钮调 /api/undo')
check(editorHtmlSrc.includes('想回退点「撤销」'), '换色后提示可以撤销回退')

check(serverSrc.includes("if not path.with_suffix('.json').exists()"), '撤销只认带旁注的自动快照（手工备份不进撤销列表）')
check(serverSrc.includes("name.startswith('restart-')"), 'restart-* 手工备份被排除（曾经被误当成上一步）')
check(editorHtmlSrc.includes('已撤销「'), '撤销后提示撤的是什么')

// 缩略图 / 破图自愈
check(serverSrc.includes("image.save(scratch, format='PNG', optimize=True)"),
  '缩略图显式 PNG 格式（.tmp 后缀让 PIL 认不出，之前一直退回 1280 全图）')
check(serverSrc.includes("'no-store, must-revalidate'"), '编辑器 HTML 不缓存（刷新一定拿到新界面）')
check(editorHtmlSrc.includes('dataset.retried') && editorHtmlSrc.includes("retried = ''"),
  '缩略图/大图加载失败会自愈重试一次')

// 窄窗布局 / 配色占位
check(editorHtmlSrc.includes('flex-wrap: wrap') && editorHtmlSrc.includes('max-width: 1440px'),
  '窄窗头部换行 + 隐藏路径（右侧面板不会被挤出屏幕）')
check(editorHtmlSrc.includes("sel.insertBefore(blank, sel.firstChild)") && editorHtmlSrc.includes("sel.selectedIndex = 0"),
  '配色占位项永远在第一位，对不上就退回「未改」')

// 配色自检：换色必须真的换（预渲染第二轮不能跳过旧图）
check(serverSrc.includes('force_full') && serverSrc.includes('handler_cls.force_full = False'),
  '整册换色后下一轮预渲染强制全删重渲（否则"已存在就跳过"会把新配色挡在门外）')
check(serverSrc.includes('while time.time() < deadline and (Handler.prefetch_active or Handler.prefetch_again)'),
  '换色接口等重渲出完再返回（前端立刻取图不会拿到旧色）')
check(editorHtmlSrc.includes('期间下拉先锁住') && editorHtmlSrc.includes("note.textContent = '换色中："),
  '换色提示写清范围/耗时 + 下拉锁住 + 顶部进度')

// 撤销要把配色字段也退回去 + 撤销后下一次操作必须重新留快照
check(serverSrc.includes("self.compose['palette'] = result.get('palette') or ''"),
  '撤销会把 compose.palette 一起退回（否则下拉还显示换后的颜色）')
check(serverSrc.includes("(snaps / 'last-token.txt').unlink()"),
  '撤销后清掉快照 token（否则下一次操作"内容没变"就不留快照，第二次撤销报没有可撤销）')
check(serverSrc.includes("'palette': (self.compose or {}).get('palette') or ''"),
  '快照旁注记下当时的配色，撤销才能还原')

// 预览与稿件不一致时自愈
check(serverSrc.includes('手动渲染模式') && serverSrc.includes("self.send_header('x-pending', '1')")
  && !serverSrc.includes('current != (Handler.rendered_stamp'),
  '预览缺图只给占位图，不再自愈自动出图')
check(serverSrc.includes("data['autoRender'] = False") && serverSrc.includes("data['pendingRender'] = sorted(self.stale_pages)"),
  '/api/data 告诉前端「手动渲染」和待渲染页')
check(editorHtmlSrc.includes('id="render"') && editorHtmlSrc.includes('function renderPending') && editorHtmlSrc.includes('autoRender === false'),
  '编辑器有「渲染」按钮；等待逻辑在手动模式下不再轮询出图')
check(serverSrc.includes("'refreshing': int(self.refresh_active or 0),") && serverSrc.includes("'prefetch': bool(self.prefetch_active)"),
  'render-status 报 refreshing / prefetch（区分自动预渲染和手动渲染）')
check(serverSrc.includes('Handler.rendered_stamp = _pdf_stamp(self.deck)'),
  '脏页重渲完 / 搬页后同步戳，别让守卫误判')

// 换图面板：插入图片和整页底图都要能换，标注写清各是几位
check(editorHtmlSrc.includes('页有图片位') && editorHtmlSrc.includes('整页底图 ${bgTotal}'),
  '换图面板统计"共 N 个图片位：插入 X + 整页底图 Y"')
check(editorHtmlSrc.includes('「全册换图」会把它们全部换掉'), '全册换图的覆盖范围写清楚')
check(editorHtmlSrc.includes("' 位</span>'") && editorHtmlSrc.includes("bits.join(' · ')"),
  '按页分配每行标出 插入/画布外/底图 各几位')
check(editorHtmlSrc.includes('点 1 张会循环填满这一页所有位，含底图'), '按页分配说明循环填充规则')
check(editorHtmlSrc.includes('本页换图') && editorHtmlSrc.includes('只改第 ${page} 页，其他页的图不会动'),
  '换图默认只呈现当前页，并写明不改其他页')
check(editorHtmlSrc.includes('imgReplacePage') && editorHtmlSrc.includes('runImageFill([page])')
  && editorHtmlSrc.includes('imgAdvancedToggle'), '有独立的“替换本页”和高级全册入口')
check(editorHtmlSrc.includes('imgFiles.push(file)') && editorHtmlSrc.includes('imgFiles.splice(index, 1)')
  && editorHtmlSrc.includes('imgClear'), '选入的源图可追加、逐张移除、清空')

// 单文件模式：改字/换图/填文本/调页序 都要能用，且只写编辑副本（旧 /api/box 保留兼容）
check(serverSrc.includes('def work_deck') && serverSrc.includes("stem + '.edited.pptx'"),
  '单文件模式写 <原件>.edited.pptx，不碰用户原件')
check(serverSrc.includes("WRITE_SINGLE = ('/api/fill', '/api/box', '/api/images', '/api/page/move'"),
  '单文件模式放行 fill/box/images/调页序/删页')
check(serverSrc.includes("Handler.deck_origin") && !serverSrc.includes('self.deck).stem + \'.edited'),
  '编辑副本名按原件派生（不会出现 .edited.edited.pptx）')

// 换色范围：Ctrl 点缩略图多选，只改选中的页
check(editorHtmlSrc.includes("if (event.ctrlKey || event.metaKey)") && editorHtmlSrc.includes('togglePick'),
  'Ctrl/⌘ 点缩略图切换「换色范围」')
check(editorHtmlSrc.includes('pickRange') && editorHtmlSrc.includes('event.shiftKey'), 'Shift 点连选一片页')
check(editorHtmlSrc.includes('.thumb.picked') && editorHtmlSrc.includes("'已选 ' + n + ' 页 ✕'"),
  '选中的页有标记 + 头部有「已选 N 页」可点清空')
check(editorHtmlSrc.includes("body: JSON.stringify({ name, pages })"), '换色请求带上选中页')
check(freeKitSrc.includes("'--pages'") && freeKitSrc.includes('parse_pages_arg'),
  'free_kit 支持 --pages 1,3,5-7')
check(freeKitSrc.includes('if only:') && freeKitSrc.includes('按页改色不动主题'),
  '按页改色不动主题/母版（否则等于整册换）')
check(serverSrc.includes('partial') && serverSrc.includes("'changed': changed"),
  '换完回报哪些页真的变了、哪些没变')

// 顶部流程条：加素材 → 给图 → 文字 → 保存 → 提交
check(editorHtmlSrc.includes('id="flowBar"') && editorHtmlSrc.includes('function renderFlow'),
  '编辑器顶部有流程条（素材 → 图片 → 文字 → 保存 → 提交）')
check(editorHtmlSrc.includes('② 图片') && editorHtmlSrc.includes("'需 ' + need + ' 张"),
  '流程条显示素材声明的图片需求张数和本册图片位数')
check(serverSrc.includes("row['imageCount'] = len(groups)"),
  '/api/materials 带上材质声明的图片张数（image-groups.json）')
check(serverSrc.includes("'parts': self.compose.get('parts') or []"),
  '/api/data 带回 compose.parts，流程条才能算素材份数')

// 动态素材：选素材时确认图数 → 页数
check(editorHtmlSrc.includes("pagesForImgCount") && editorHtmlSrc.includes("是动态素材"),
  '选动态素材时弹确认（给几张图 → 页数）')
check(editorHtmlSrc.includes("(m.dyn && m.dyn.rule && m.dyn.rule !== 'fixed' ? ' · <b"),
  '素材卡片上标出「页数可调」')
check(serverSrc.includes("row['dyn'] = item.get('dynamic')") && serverSrc.includes("row['body'] = body"),
  '/api/materials 下发 dyn 规则与主体块页范围')
check(serverSrc.includes("while extra > 0 and block"), '按目标页数补插主体块（InsertFromFile 一次只能搬一份源页）')

// 素材清单要带 dynamic / pageRule（工作区 free/assets.json 由 tools/free_assets.py 生成）
{
  // 插件仓库自带 free/assets.json；安装在 workspace/ppt-effects-workbench 时它就在插件目录里。
  // 优先读插件自带的，没有再退回工作区的（旧布局 / 开发时用 workspace 的生成结果）。
  const candidates = [
    path.join(PLUGIN_ROOT, 'free', 'assets.json'),
    path.join(PLUGIN_ROOT, '..', 'free', 'assets.json'),
  ]
  const assetsPath = candidates.find((file) => fs.existsSync(file)) || candidates[1]
  try {
    const assets = JSON.parse(fs.readFileSync(assetsPath, 'utf8'))
    const mats = assets.materials || {}
    const dyn = Object.values(mats).filter((m) => (m.dynamic || {}).rule && m.dynamic.rule !== 'fixed')
    check(dyn.length >= 3, '素材清单里有动态素材（当前 ' + dyn.length + ' 个）')
    const love = mats['开场-love字动'] || {}
    check((love.dynamic || {}).rule === '2n+2', '开场-love字动 的规则是 2n+2（页数 = 图数×2+2）')
    check(!!(love.pageRule && love.pageRule.repeatable), '素材带 pageRule（可重复结构 head/单元/tail）')
  } catch (error) {
    check(false, '读不到工作区 free/assets.json：' + error.message)
  }
}
check(serverSrc.includes("'dyn': meta.get('dynamic') or meta.get('dyn')"),
  '服务端把 dynamic 作为 dyn 下发')
check(serverSrc.includes('lib_effects / preview'), '素材清单里的相对路径按效果库解析')

// 素材插入体检
check(serverSrc.includes('def material_health') && serverSrc.includes("report['missing']"),
  '插入素材后做体检（声明图位 / 底图被挡 / 帧拍平）')
check(serverSrc.includes("result['health'] = check"), '插入响应带上体检结果')
check(editorHtmlSrc.includes('素材插入体检') && editorHtmlSrc.includes('体检通过'),
  '编辑器把体检结果显示出来（有问题报警，没问题也说一句）')
check(serverSrc.includes("if 'palette' in payload:") , '提交组合稿不再把 palette 清空')

// 手改记账 + 重跑保护
check(serverSrc.includes('def mark_manual') && serverSrc.includes("self.compose.setdefault('manual', {})"),
  '编辑器把改过的页记进 compose.manual')
check(serverSrc.includes("self.mark_manual(dirty, 'text', changed_texts)") && serverSrc.includes("self.mark_manual(result['pages'], 'image')"),
  '改字/换图/填文本/局部换色都记一笔（旧拖框接口也保留）')
check(serverSrc.includes("'manual': self.compose.get('manual') or {}"), '/api/data 下发手改页清单')
check(editorHtmlSrc.includes("' · 手改 ' + manualCount + ' 页'"), '流程条显示「手改 N 页」')
check(clientSrc.includes('手改页（用户已在页级编辑器逐页调过，内容不要重写）'),
  '发起会话时提示词带上手改页，避免被重写')

// 批量删页
check(serverSrc.includes("path == '/api/page/delete-many'") && serverSrc.includes('reverse=True'),
  '批量删页接口存在（从大到小删，页号不会串）')
check(serverSrc.includes('至少留一页'), '批量删页不允许把整册删光')
check(editorHtmlSrc.includes("id=\"pickDelete\"") && editorHtmlSrc.includes("删除选中的 ' + pages.length + ' 页"),
  '编辑器里「删除选中」按钮 + 二次确认')
check(serverSrc.includes("'/api/page/delete-many': '批量删页'"), '撤销列表里显示「批量删页」')

// 保存按钮的语义要一眼看懂
check(editorHtmlSrc.includes("'保存换图 · ' + pending + ' 处'"), '保存按钮只承诺"换图"，并带处数')
check(editorHtmlSrc.includes("'没有未保存的改动'") && editorHtmlSrc.includes('save.disabled ='),
  '没有暂存改动时按钮置灰、文案直说')

// 等待弹窗 + 提交前拦截
check(editorHtmlSrc.includes('id="busy"') && editorHtmlSrc.includes('function busyShow'),
  '等待类操作用中心弹窗（背景压暗，挡住误点）')
check(editorHtmlSrc.includes('function guardAsk') && editorHtmlSrc.includes("' 处没保存'"),
  '提交前有未保存改动会弹确认（保存并提交 / 放弃并提交 / 取消）')
check(editorHtmlSrc.includes('async function savePending') && editorHtmlSrc.includes("$('save').onclick = () => savePending()"),
  '保存逻辑抽成 savePending()，可被"先保存再提交"复用')

// 四种模式的提示词都要在（工作台模式改了却漏提示词＝白改）
check(clientSrc.includes('以这份草稿 PPT 为修改基准，进入动效模式') && clientSrc.includes('问我效果编号、素材张数、四要素'),
  '动效模式提示词：草稿基准 + 先问效果/张数/四要素')
check(clientSrc.includes('以这份草稿 PPT 为基准，进入学术模式') && clientSrc.includes('先问我配色（学术蓝 / 红 / 绿 / 紫）'),
  '学术模式提示词：先问配色/版式/校徽/四要素')
check(clientSrc.includes('模式：自由创作模式 · 修改') && clientSrc.includes('按这份原稿做加页 / 减页 / 换页'),
  '自由创作·修改：在用户原稿上加页/减页/换页')
check(clientSrc.includes('模式：自由创作模式 · 创制') && clientSrc.includes('从零搭：草稿只作参考素材'),
  '自由创作·创制：从零搭、草稿只作参考')
check(clientSrc.includes('不要重排页序、不要换图；文案由你处理'),
  '组合稿提示词有硬性约束（文案交给后台，不改页序/图片）')
check(clientSrc.includes('是否以完全权限') || clientSrc.includes('完全权限'),
  '发起会话前会问是否给完全权限')

// 动效/学术成品在编辑器里的保护
check(serverSrc.includes('def page_flags') && serverSrc.includes("'morph': morph"), '服务端按页检测 morph 转场')
check(serverSrc.includes("data['flags']") && serverSrc.includes("'pages': flags"), '/api/data 下发每页的 morph/nav 标志')
check(editorHtmlSrc.includes('function riskyOpText') && editorHtmlSrc.includes('这册有 ') ,
  '删页/调页序前按体质弹确认')
check(editorHtmlSrc.includes('id="traitBar"') && editorHtmlSrc.includes('改效果/改结构请回工作台重新发起会话'),
  '编辑器顶部提示这册的体质与安全边界')

// 单文件模式：写 compose 之前必须判空（换图 500 的回归）
check(serverSrc.includes("if self.compose:      # 单文件模式没有组合状态") ,
  '单文件模式换图不再往 None 上写 compose.imageFill')

// 动效成品不推页级编辑 + 弹窗被拦时的兜底链接
check(clientSrc.includes("props.mode === 'motion' ? null : h('button'") ,
  '动效模式的保存门禁卡不显示「页级编辑」')
check(clientSrc.includes('mode: mode,') && clientSrc.includes('SaveGateDialog, {'),
  'WorkbenchSection 把 mode 传给保存门禁卡')
check((clientSrc.match(/在新窗口打开页级编辑台/g) || []).length >= 2,
  '保存门禁卡与最近成品都有「在新窗口打开」兜底链接')
check(clientSrc.includes('const opened = window.open(data.url') && clientSrc.includes('窗口被拦了'),
  'window.open 返回值判断，被拦时给出链接而不是谎称已打开')

// 带动画的形状不算越界 + 编辑器认得出"这页有动画"
const slotsSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'tools', 'check_slots.py'), 'utf8')
check(slotsSrc.includes('_animated_ids') && slotsSrc.includes('shape_out_of_page_animated'),
  '体检：带动画形状的越界只 WARN，不判 FAIL')
check(serverSrc.includes("anim = '<p:timing' in xml") && serverSrc.includes("'anim': sum("),
  '服务端按页标记带动画（p:timing）')
check(editorHtmlSrc.includes('traits.anim') && editorHtmlSrc.includes('页带动画'),
  '编辑器体质条告诉用户这册有几页带动画')
check(editorHtmlSrc.includes('删掉这些页会把该页动画一起删掉'),
  '删带动画的页时先说清后果')

// 手改保护：框级记录 + 提示词规则
check(serverSrc.includes('def mark_manual(self, pages, field, texts=None)') && serverSrc.includes("'texts': box_texts"),
  '服务端把「手改」记到具体框（框名 → hash/text/at）')
check(serverSrc.includes("self.mark_manual(dirty, 'text', changed_texts)") && serverSrc.includes("self.mark_manual(pages_used, 'text', filled_texts)"),
  '改字(apply) 与自动填文本(fill) 都传具体框名给 mark_manual')
check(source.includes('手改框清单') && source.includes('手改保护规则'), '提示词里给出手改框清单与保护规则')
check(source.includes('不要再派给别的框（防重复）') && source.includes('汇总成一次询问'),
  '提示词写清：同内容视为已填防重复、相似不同汇总一次问')
check(serverSrc.includes('def _text_hash') && serverSrc.includes("re.sub(r'[\\s\\u3000]+'"),
  '手改 hash 忽略空白（用于与文档比对同段）')

// 自动填文本默认跳过手改框
check(serverSrc.includes('overwriteManual') && serverSrc.includes('skippedManual') && serverSrc.includes("manual_texts"),
  '填文本默认跳过手改框，返回 skippedManual')
check(!editorHtmlSrc.includes('fillOverwrite') && !editorHtmlSrc.includes('overwriteManual: fill.overwriteManual === true'),
  '页级编辑器不再提供整份填文本面板')
check(serverSrc.includes("manual_texts = ((self.compose or {}).get('manual') or {}).get(str(page)"),
  '按框匹配手改记录（页 → 框名）')

// 清点不漏：空文本框 / 四类图片载体（bg / bgFill / fill / pic，含组合图片填充）
check(pageEditorSrc.includes("'empty': not shape.text_frame.text.strip()"),
  '编辑器扫描把空文本框也收进来（19 页稿 88 个文本框、6 个空）')
check(pageEditorSrc.includes("'frame': frame") && pageEditorSrc.includes("else 'autoshape'"),
  '文本框按来源分类（textbox / placeholder / autoshape），装饰空自选图形不算')
check(serverSrc.includes('def slide_carriers') && serverSrc.includes("out = {'bg': [], 'bgFill': [], 'fill': [], 'pic': []}"),
  '四类图片载体统一清点：bg / bgFill / fill / pic')
check(serverSrc.includes("useBgFill") && serverSrc.includes("grpSpPr"),
  '形状用幻灯片背景填充（useBgFill）与组合图片填充（grpSpPr）都在清点里')
check(serverSrc.includes("'bgfill': bgfill") && serverSrc.includes("'carrier': carrier"),
  'image_refs 给每张图标出载体，并单列 useBgFill 形状')
check(serverSrc.includes("REASONS = {'bg'") && serverSrc.includes("'bgFill': '形状的幻灯片背景填充丢了'"),
  '素材体检按载体分别判断，bgFill/fill 不再落到 else 当作没问题')
check(serverSrc.includes("ok = (shape_name in names) if shape_name else bool(names)"),
  '体检带 shape 名逐形状核对')

// 后置清点识别器 + 动效 spec 的两种写法
check(serverSrc.includes('def deck_inventory') && serverSrc.includes("self.compose['inventory']"),
  '提交时自动跑清点识别器并写进 compose')
check(serverSrc.includes("inv_path = Path(self.deck).parent / 'inventory.json'"),
  '清点结果落盘 inventory.json（和组合稿一起给会话）')
check(serverSrc.includes('inheritedBgPages') && serverSrc.includes("'tables': 0, 'charts': 0, 'smartart': 0"),
  '清点覆盖母版/版式背景、表格/图表/SmartArt')
check(source.includes('清点清单（编辑器提交时自动识别，先看这份再动手）') && source.includes('compose.inventory.summary'),
  '提示词带上清点清单与提醒')
check(hostSrc.includes('const variants =') && hostSrc.includes('photoFamilies') && hostSrc.includes('declared'),
  '动效图片张数：variants（002）与 photoFamilies（023）不再误判成不强制给图')

// 母版/版式背景：识别 + 单页脱钩
check(serverSrc.includes('def page_bg_source') && serverSrc.includes("return 'master'") && serverSrc.includes("'slide'"),
  '能判断背景图来自 本页/版式/母版')
check(serverSrc.includes('def detach_page_background') && serverSrc.includes("c_sld.insert(0, bg_copy)"),
  '把母版背景复制成本页自己的（p:bg 放在 spTree 前）')
check(serverSrc.includes("'/api/page/background-detach'") && serverSrc.includes('WRITE_SINGLE'),
  '背景脱钩有独立路由且单文件模式可写')
check(editorHtmlSrc.includes('detachBackground') && editorHtmlSrc.includes('把背景转成本页自己的'),
  '编辑器图面板有「把背景转成本页自己的」按钮与说明')
check(serverSrc.includes("row['bgSource'] = sources.get"), '/api/data 每页带 bgSource')

// 变体素材组解析 + 组合图片填充
check(serverSrc.includes('def load_groups_for') && serverSrc.includes('name_score'),
  '变体 groups：先按参考件名对齐，再按页数')
check(serverSrc.includes('groups, group_file = load_groups_for(folder, total, deck)'),
  '素材体检用变体解析（不再 declared=0）')
check(materialGroupsSrc.includes('grpSpPr') && materialGroupsSrc.includes("carrier': 'pic'") && materialGroupsSrc.includes('bgFill'),
  '素材分组生成器收 组合图片填充 与 幻灯片背景填充 形状')

// 母版背景：提醒 + 批量脱钩 + 全册替换 + 一键换图跳过提示
check(serverSrc.includes('def detach_backgrounds') && serverSrc.includes("'/api/page/background-master'"),
  '批量脱钩与母版背景替换的接口在')
check(serverSrc.includes("'bgInherited'") && serverSrc.includes("'inheritedBgPages'"),
  '/api/data 给 flags.bgInherited，/api/images 带 inheritedBgPages')
check(editorHtmlSrc.includes('detachAllBackgrounds') && editorHtmlSrc.includes('replaceMasterBackground')
  && editorHtmlSrc.includes('id="bgDetachAll"') && editorHtmlSrc.includes('id="bgMasterReplace"'),
  '图面板有 批量脱钩 / 替换母版背景 两个按钮')
check(editorHtmlSrc.includes('换背景要到「图片」页签') && editorHtmlSrc.includes('没换到'),
  '体质条提示母版背景，换图结果说明哪些页没换到')
check(materialGroupsSrc.includes('mergedPairs') && materialGroupsSrc.includes('suspiciousPairs')
  && materialGroupsSrc.includes('sourceEffect'),
  '素材分组生成器沿用效果侧的同照片合并/疑似判定')

// 提交前提醒还有待渲染页
check(editorHtmlSrc.includes('askRenderBeforeSubmit') && editorHtmlSrc.includes('取消，我先渲染')
  && editorHtmlSrc.includes('页没渲染'),
  '提交组合稿前若有待渲染页会先确认（取消 / 直接提交）')
check(editorHtmlSrc.includes('提交组合稿（') && editorHtmlSrc.includes('页待渲染）'),
  '提交按钮显示「N 页待渲染」')
check(editorHtmlSrc.includes('if (await savePending()) askRenderBeforeSubmit();'),
  '先保存再提交也会走待渲染确认')

// 新手引导（2026-12-15）：常驻入口、步骤联动工作台、目标都存在、首次检查先于引导
const tourBlock = source.slice(source.indexOf('const TOUR_BY_MODE = {'), source.indexOf('const loadLastRun'))
check(source.includes("'data-tour': 'tour-open'") && source.includes("'? 引导'"), '顶栏有常驻「? 引导」入口')
check(source.includes('onWorkbenchStep') && tourBlock.includes('workbenchStep: 2'), '引导翻步会同步切换工作台步骤（目标卡片才会显示）')
check(tourBlock.includes('[data-tour="settings-open"]') && !tourBlock.includes("target: '工作台设置'"), '引导最后一步指向顶栏设置按钮（真实存在，不再指向隐藏的卡片）')
const tourAnchors = [...new Set([...tourBlock.matchAll(/\[data-tour="([a-z0-9-]+)"\]/g)].map((m) => m[1]))]
const missingTourAnchors = tourAnchors.filter((name) => (
  name.startsWith('nav-')
    ? !source.includes("'data-tour': 'nav-' + key")
    : !source.includes("'" + name + "'")
))
check(missingTourAnchors.length === 0, '引导用到的 data-tour 目标都有锚点', missingTourAnchors.join(','))
check(source.includes("if (!localStorage.getItem('ppt-workbench-setup-v1')) return false")
  && source.includes('if (!localStorage.getItem(TOUR_KEY))')
  && source.includes('setTourOverview(true)'),
  '首次先完成「保存位置与环境」检查，检查完才自动开始引导（不再两个遮罩叠着）')
check(source.includes("event.key === 'ArrowRight'") && source.includes("event.key === 'ArrowLeft'") && source.includes('targetMissing'),
  '引导支持 ←/→ 翻步、Esc 退出，目标不在屏幕上会提示')
check(source.includes('TOUR_BY_MODE_LEGACY') && source.includes('[data-tour="editor-open"]'),
  '自由创作新版走编辑器卡（editor-open），旧版队列流程用单独的引导')
// 空态「一键体验示例」+ 侧栏主题跟随
check(source.includes("'一键体验示例'") && source.includes('const startDemo') && source.includes('setEffect(item.id)')
  && source.includes('不会直接发会话'), '空态有「一键体验示例」：只填参数，不发会话')
check(source.includes("row.id === '效果16'") && source.includes('const EFFECT_PREVIEWS'),
  '示例优先用效果16（单页、不用图片）')
check(!/background: '#102c52'/.test(source) && source.includes('var(--dsw-alias-bg-layer-2, #102c52)')
  && source.includes('var(--dsw-alias-label-secondary, #cfe0f6)') && source.includes('var(--dsw-alias-state-primary, #1d5fa7)'),
  '侧栏背景 / 文字 / 选中色都跟宿主主题 token（带 fallback）')
// 引导选择浮窗：点「? 引导」先选看哪种模式（2026-12-15）
check(source.includes("'想看哪种引导？'") && source.includes('const TOUR_CHOICES')
  && source.includes("'功能总览'") && source.includes('const openOverviewTour')
  && source.includes('const openTourMenu') && source.includes('const pickTour'),
  '点引导先弹小浮窗，可选功能总览或按模式引导')
check(source.includes("'overview'") && source.includes('功能总览') && source.includes('动效模式') && source.includes('学术模式')
  && source.includes('自由创作 · 修改') && source.includes('自由创作 · 创制')
  && source.includes('选效果 → 填素材 → 发起'),
  '浮窗列出 5 个入口：功能总览 / 动效 / 学术 / 自由创作修改 / 自由创作创制')
check(source.includes('setMode(choice.mode)') && source.includes('if (choice.freePath) setFreePath(choice.freePath)')
  && source.includes('openTour()'), '选完会切到对应模式/路径再开始引导')
check((source.match(/onClick: openTourMenu/g) || []).length >= 3,
  '顶栏「? 引导」和帮助页两处「重看新手导引」都先出选择浮窗')
// 开工前一次问完 + 全局提问浮层（2026-12-18）
check(source.includes('preflightAsk: false') && source.includes('开工前一次问完（自动模式）')
  && source.includes('PREFLIGHT_DEFAULT_MIGRATION_KEY') && source.includes('merged.preflightAsk = false')
  && source.includes('【开工前集中确认') && source.includes('生成类工具可以直接传 confirm:true')
  && source.includes('不再逐项确认'),
  '开工前一次问完：默认关闭 + 旧配置迁移 + 提示词授权')
check(source.includes('字体规则：库内参考件 / 主题默认 / 样式库的字体只作可商用默认建议')
  && source.includes('优先效果库 docs/USER-GUIDE.md 第 6 节的开源字体清单')
  && source.includes('我本次指定的字体优先')
  && source.includes('先确认本机已安装并有商用授权')
  && source.includes('华文宋体 → 思源宋体 / Noto Serif SC')
  && !source.includes('华文宋体 → 思源宋体 / 微软雅黑'),
  '提示词：字体默认只作可商用建议，用户自选字体优先；advisory 优先给开源替代')
check(source.includes("ctx.slots.inject('shell.overlay'")
  && source.includes("id: 'ppt-effects-workbench-question-overlay'")
  && source.includes('function GlobalQuestionOverlay')
  && source.includes('questionVisibleInPage'),
  '全局提问浮层注册在 shell.overlay，并与工作台页面可见性协调')
check(source.includes('ppt-workbench-open-new') && source.includes('ctx.layout.selectPanel'),
  '全局浮层可切回 PPT 工作台新建视图处理保存确认')
check(source.includes('var(--dsw-alias-interactive-bg-hover, var(--dsw-alias-bg-overlay))')
  && source.includes('var(--dsw-alias-label-tertiary, var(--dsw-alias-label-secondary))'),
  '全局浮层的主题 token 都有宿主主题 fallback')
const overlayStyleAt = source.indexOf('const styleOverlay = {')
const overlayStyleSrc = overlayStyleAt >= 0 ? source.slice(overlayStyleAt, overlayStyleAt + 500) : ''
check(overlayStyleSrc.includes("pointerEvents: 'auto'"),
  '全局浮层根开启 pointer-events（shell.overlay 层本身是点击穿透）')
check((source.match(/onClick: dismissQuestion/g) || []).length >= 4
  && source.includes("setDismissedKey('')") && source.includes("'待确认 · 打开'")
  && source.includes('可点「稍后处理」收起浮层'),
  '全局浮层可收起为待确认入口，导航失败时不把人锁死')
check(source.includes("自由创作还没建组合稿：先在「打开编辑器」里排页")
  && source.includes("组合稿还没提交：先在编辑器里点「提交组合稿」")
  && source.includes("组合稿还是 0 页：先在编辑器里排页并提交"),
  '自由创作未建/未提交组合稿时不空跑，开始制作会给可见提示')
check(source.includes('const activeSessionBusy = Boolean(')
  && source.includes('run && run.sessionId && (generating || waitingForUser || approvalAsk)')
  && source.includes('if (activeSessionBusy) return false')
  && source.includes('if (started === false)')
  && source.includes('当前会话还在运行或等你确认；同一时间只支持一个进行中的工作台会话')
  && source.includes('先停止，等它结束（或用「已结束？点这里清除运行状态」）后再清除记录'),
  '同一时间只支持一个活动工作台会话：开始/继续上次/草稿/清除记录都有可见拦截')
check(source.includes("inject: ['slots', 'remote', 'remote.session', 'remote.userQuestions', 'sessions', 'uiWorkspace', 'layout']"),
  '客户端插件注入 layout 服务，浮层才能切换主面板')
check(source.includes('pendingWorkbenchOpenNew') && source.includes('const openPendingQuestion = () => {')
  && source.includes('setStep(stepPlanFor(mode, freeLegacy).length)')
  && source.includes("window.dispatchEvent(new CustomEvent('ppt-workbench-open-new'))")
  && source.includes("logBridge('open-panel unavailable: layout.selectPanel')")
  && source.includes("setNote('打开工作台失败")
  && !source.includes('onClick: openWorkbenchPanel'),
  '打开工作台：挂载前事件不丢，失败不再静默')
check(source.includes('const refreshQuestions = () => {')
  && source.includes("setNote('已发起重新检查；如果提示还在，说明会话仍在等待回答，或读取会话状态失败后会自动重试。')"),
  '保存确认浮层「刷新」有可见反馈')
check(source.includes('let polling = false')
  && source.includes('if (polling || cancelled) return')
  && source.includes('setPending({ questions: merged, approvals })'),
  '全局浮层轮询不会重入叠加，慢请求时不越积越多')
check(source.includes('const [pollError, setPollError] = React.useState(\'\')')
  && source.includes('failedReads > 0 && readOk === 0')
  && source.includes('读取会话状态失败，稍后会自动重试；也可以点刷新。')
  && source.includes('const pollNote = pollError')
  && source.includes('setInterval(poll, 1500)'),
  '浮层多会话轮询失败会可见提示，轮询间隔降到 1.5s')
check(source.includes("const UI_STATE_KEY = 'ppt-workbench-ui-v1'")
  && source.includes('const [uiRestore] = React.useState(loadUiState)')
  && source.includes('window.localStorage.setItem(UI_STATE_KEY, JSON.stringify({')
  && source.includes('view, navActive, step, mode, freePath, freeLegacy, activeStage')
  && source.includes('setStep(stepPlanFor(mode, freeLegacy).length)'),
  '切回工作台保留模式/步骤/视图/当前阶段，并跳到等待确认的末步')
check(source.includes('const confirmStepVisible = view === \'new\' && stepIndex >= stepPlan.length')
  && source.includes('questionVisibleInPage = (Boolean(displayQuestion) && confirmStepVisible)')
  && source.includes('|| Boolean(approvalAsk)'),
  '确认弹窗只在确认步骤可见时才向全局浮层报告“页面可见”')
check(source.includes("id: 'stage-free-editor'") && source.includes("['stage-free-editor', '打开编辑器']")
  && source.includes("['stage-free-pages', '排页序']")
  && !source.includes("['stage-free-pages', '1 页序']")
  && !source.includes("['stage-run', '4 生成']"),
  '工作进度条目标与新/旧自由创作步骤一致，不再有死按钮')
check(source.includes("'stage-free-editor': 3") && source.includes("'stage-free-pages': 3")
  && source.includes("'stage-free-material': 4")
  && source.includes("if (id === 'stage-run') setStep(stepPlanFor(mode, freeLegacy).length)"),
  '工作进度条点步骤目标前先切到对应步骤，卡片不会被步骤门禁藏住')
check(source.includes('const stageContextRef = React.useRef(`${mode}|${freeLegacy}|${freePath}`)')
  && source.includes("setActiveStage('stage-run')"),
  '切换模式/路径/新运行后清掉旧阶段高亮，不把旧阶段标成当前阶段')
check(source.includes('const stillRunning = !turnedOver && saved.cleared !== true && (fresh || open.size > 0)')
  && source.includes('const waitingOnUserOrTool = Boolean(waitingForUser || (lastStep && lastStep.done === false))')
  && source.includes('if (waitingOnUserOrTool) return'),
  '长工具/等待回答跨会话不被误判为已结束，恢复后顶部运行态不闪掉')
check(source.includes('cleared: runCleared') && source.includes('cleared: saved.cleared === true')
  && source.includes('setRunCleared(true)') && source.includes("if (frame.kind === 'event') setRunCleared(false)"),
  '手动清除运行状态不会被跨会话恢复重新弹成运行中')
check(source.includes('const [runUiRestore] = React.useState(() => deriveRunUi(loadRunState()))')
  && source.includes('useState(() => runUiRestore.stillRunning)')
  && source.includes('useState(() => runUiRestore.runIssue)')
  && source.includes('if (!runUiRestore.sessionId) return'),
  '运行态从首帧恢复，切面板/会话时顶部进度不先空闲再跳成运行')
check(source.includes('const persistRunSnapshot = (overrides = {}) => {')
  && source.includes('persistRunSnapshot({ cleared: true })')
  && source.includes('persistRunSnapshot()'),
  '手动清除运行状态立刻落盘，不等 600ms 防抖')

// 运行态恢复是纯函数；抽出来做行为测试（不是只查字符串）
const deriveStartAt = source.indexOf('    const deriveRunUi = (saved) => {')
const deriveEndAt = source.indexOf('    const loadAnswerMemory = () => {', deriveStartAt)
const deriveSlice = deriveStartAt >= 0 && deriveEndAt > deriveStartAt ? source.slice(deriveStartAt, deriveEndAt) : ''
let runRestoreDerive = null
try {
  const deriveExpr = deriveSlice.slice(deriveSlice.indexOf('=') + 1).trim().replace(/;\s*$/, '')
  runRestoreDerive = new Function('return (' + deriveExpr + ')')()
} catch (_error) {
  runRestoreDerive = null
}
const runBase = {
  sessionId: 's1', events: [], savedAt: Date.now(), stopped: false,
  stats: { events: 0, turns: 0, tools: 0, results: 0, last: '' },
  lastAnswer: '', submitted: false, cleared: false, runId: 'r1',
}
const openToolCall = {
  kind: 'event',
  event: { type: 'tool/call', data: { callId: 'c1', name: 'pm_pptx_to_svg', arguments: '{}' } },
}
const oldOpen = runRestoreDerive
  ? runRestoreDerive({ ...runBase, events: [openToolCall], savedAt: Date.now() - 10 * 60 * 1000 })
  : null
const oldIdle = runRestoreDerive
  ? runRestoreDerive({
    ...runBase,
    events: [{ kind: 'event', event: { type: 'assistant/message', data: { message: { content: [] } } } }],
    savedAt: Date.now() - 10 * 60 * 1000,
  })
  : null
const clearedOpen = runRestoreDerive
  ? runRestoreDerive({ ...runBase, events: [openToolCall], savedAt: Date.now() - 10 * 60 * 1000, cleared: true })
  : null
check(Boolean(runRestoreDerive)
  && runRestoreDerive(null).sessionId === ''
  && runRestoreDerive(runBase).stillRunning === false
  && oldOpen && oldOpen.stillRunning === true && oldOpen.lastStep && oldOpen.lastStep.name === 'pm_pptx_to_svg'
  && oldIdle && oldIdle.stillRunning === false
  && clearedOpen && clearedOpen.stillRunning === false,
  '运行态恢复纯函数：取消/旧空闲会停下，未完成工具保持运行，手动清除优先')

// 保存确认识别也是纯函数：普通“保存设置”问题不能触发最终保存门禁
const saveMatcherStart = source.indexOf('    const looksLikeSaveQuestion = (questions) => {')
const saveMatcherEnd = source.indexOf('    const PALETTES = [', saveMatcherStart)
const saveMatcherSlice = saveMatcherStart >= 0 && saveMatcherEnd > saveMatcherStart
  ? source.slice(saveMatcherStart, saveMatcherEnd)
  : ''
let saveMatcher = null
try {
  const saveExpr = saveMatcherSlice.slice(saveMatcherSlice.indexOf('=') + 1).trim().replace(/;\s*$/, '')
  saveMatcher = new Function('return (' + saveExpr + ')')()
} catch (_error) {
  saveMatcher = null
}
check(Boolean(saveMatcher)
  && saveMatcher([{ header: '保存确认', question: '成品已生成，存 / 不存？' }]) === true
  && saveMatcher([{ header: '保存', question: '成品要保存到桌面还是草稿？' }]) === true
  && saveMatcher([{ header: '配色', question: '要把当前配色保存为默认吗？', options: [{ label: '是' }, { label: '否' }] }]) === false
  && saveMatcher([{ header: '保存设置', question: '是否保存当前配色？' }]) === false
  && saveMatcher([{ header: '导出', question: '要存盘吗？', options: [{ label: '存盘' }] }]) === false
  && source.includes('return looksLikeSaveQuestion(questions)')
  && source.includes('looksLikeSaveQuestion(headQuestion.questions)')
  && !source.includes('SAVE_QUESTION_RE'),
  '保存确认识别：只认明确存盘语义，普通保存设置问题不再误开最终保存弹窗')
check(source.includes('const markQuestionAnswered = (sessionId, callId) => {')
  && source.includes('sid + \'\\u0000\' + String(callId)')
  && source.includes('const wasQuestionAnsweredRecently = (sessionId, callId) => {')
  && source.includes('fresh(answeredQuestionAt.get(sid), 2 * 60 * 1000)')
  && source.includes('props.wasQuestionAnsweredRecently(run.sessionId, pending.callId)')
  && source.includes('props.markQuestionAnswered(run.sessionId, hostQuestion.callId)')
  && source.includes('markQuestionAnswered(headQuestion.sessionId, headQuestion.callId)'),
  '已回答记忆按 callId+短时兜底，24h 内同会话新问题不会被旧回答压掉')

// 效果目录消费：目录纯函数合并 + 开关/fallback 接线
const mergeStart = source.indexOf('    const mergeCatalogEffects = (staticList, catalog) => {')
const mergeEnd = source.indexOf('    // END EFFECT CATALOG MERGE (pure)', mergeStart)
const mergeSlice = mergeStart >= 0 && mergeEnd > mergeStart ? source.slice(mergeStart, mergeEnd) : ''
let mergeCatalog = null
try {
  mergeCatalog = mergeSlice ? new Function(mergeSlice + '\nreturn mergeCatalogEffects')() : null
} catch (_error) {
  mergeCatalog = null
}
const staticSample = [
  { id: '效果1', group: 'motion', kind: 'page', layout: null, palette: null, name: '旧名', summary: '旧说明', thumb: 'THUMB1', frames: 2, shotDir: 'previews/effects/001_旧', versions: [{ label: '旧', dir: 'previews/effects/001_旧/v1', frames: 2 }] },
  { id: '023', group: 'motion', kind: 'page', layout: null, palette: null, name: '形状', summary: '旧', thumb: 'THUMB23', frames: 19, shotDir: 'previews/effects/023_旧' },
  { id: '效果19', group: 'motion', kind: 'page', layout: null, palette: null, name: '双版本', summary: '', thumb: 'THUMB19', frames: 13, shotDir: 'previews/effects/019_旧', versions: [{ label: 'A', dir: 'previews/effects/019_旧/a', frames: 13 }] },
  { id: '学术导航0', group: 'academic', kind: 'page', layout: '学术导航0', palette: '学术蓝', name: '学术导航0', summary: '', thumb: 'THUMBA', frames: 1, shotDir: '' },
]
const sampleCatalog = {
  catalogVersion: 1,
  previewRoot: 'free/previews',
  effects: [
    { id: '效果1', name: '新名', group: 'motion', kind: 'page', summary: '新说明', frames: 2, shotDir: 'effects/001_新', status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
    { id: '效果23', libraryId: '023', name: '形状', group: 'motion', kind: 'page', summary: '新', frames: 19, shotDir: 'effects/023_新', status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
    { id: '效果19', name: '双版本', group: 'motion', kind: 'page', summary: '', frames: 13, shotDir: 'effects/019_新', versions: [
      { label: '免抠图版', dir: 'effects/019_新/免抠图版', frames: 13 },
      { label: '抠图版', dir: 'effects/019_新/抠图版', frames: 13 },
    ], status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
    { id: '学术导航0', name: '学术', group: 'academic', kind: 'page', layout: '学术导航0', palette: '学术蓝', summary: '', status: { library: 'ready', skill: 'ready', workbench: 'pending' } },
    { id: '效果24', name: '新增', group: 'motion', kind: 'page', summary: '新效果', frames: 2, shotDir: 'effects/024_新', status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
  ],
}
const staticBefore = JSON.stringify(staticSample)
const mergedCatalog = mergeCatalog ? mergeCatalog(staticSample, sampleCatalog) : null
const byId = (id) => (mergedCatalog && mergedCatalog.effects.find((item) => item.id === id)) || {}
check(Boolean(mergedCatalog)
  && mergedCatalog.effects.length === 5
  && mergedCatalog.ready === 4 && mergedCatalog.applied === 3 && mergedCatalog.added === 1 && mergedCatalog.skipped === 1
  && byId('效果1').name === '新名' && byId('效果1').summary === '新说明'
  && byId('效果1').shotDir === 'previews/effects/001_新' && byId('效果1').thumb === 'THUMB1'
  && byId('效果1').versions.length === 1
  && byId('023').id === '023' && byId('023').catalogId === '效果23'
  && byId('023').shotDir === 'previews/effects/023_新' && byId('023').thumb === 'THUMB23'
  && byId('效果19').versions.length === 2
  && byId('效果19').versions[0].label === '免抠图版'
  && byId('效果19').versions[0].dir === 'previews/effects/019_新/免抠图版'
  && byId('效果19').versions[1].dir === 'previews/effects/019_新/抠图版'
  && byId('学术导航0').thumb === 'THUMBA' && byId('学术导航0').catalogId === undefined
  && byId('效果24').thumb === undefined && byId('效果24').shotDir === 'previews/effects/024_新'
  && JSON.stringify(staticSample) === staticBefore,
  '效果目录纯函数：ready 条目接元数据/预览，023 按 libraryId 映射且保留旧 id，新条目追加，pending 条目与静态 fallback 保留，不改原数组')
const badRootCatalog = {
  catalogVersion: 1,
  previewRoot: 'D:/outside',
  effects: [
    { id: '效果1', name: '更新名', group: 'motion', kind: 'page', summary: '更新', frames: 2, shotDir: 'effects/001_新', status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
    { id: '效果25', name: '无法定位预览', group: 'motion', kind: 'page', summary: '', frames: 2, shotDir: 'effects/025_新', status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
  ],
}
const fallbackCatalog = mergeCatalog ? mergeCatalog(staticSample, badRootCatalog) : null
check(Boolean(fallbackCatalog)
  && fallbackCatalog.effects.length === staticSample.length
  && (fallbackCatalog.effects.find((item) => item.id === '效果1') || {}).name === '更新名'
  && (fallbackCatalog.effects.find((item) => item.id === '效果1') || {}).shotDir === 'previews/effects/001_旧'
  && !fallbackCatalog.effects.some((item) => item.id === '效果25'),
  '目录预览根不支持时：已有条目保留旧预览路径，新条目跳过，不产生坏路径')
const hiddenCatalogSample = mergeCatalog ? mergeCatalog(staticSample, {
  ...sampleCatalog,
  baseDeletions: ['效果23'],
  baseDeletionDisplayIds: ['023'],
  effects: sampleCatalog.effects.filter((effect) => effect.id !== '效果23'),
}) : null
check(Boolean(hiddenCatalogSample)
  && hiddenCatalogSample.effects.length === 4
  && !hiddenCatalogSample.effects.some((item) => item.id === '023' || item.catalogId === '效果23'),
  '基础效果隐藏时，同时按 catalog id 与旧显示 id 从工作台列表移除')
const overrideCatalogSample = mergeCatalog ? mergeCatalog(staticSample, {
  ...sampleCatalog,
  effects: sampleCatalog.effects.map((effect) => (
    effect.id === '效果1' ? { ...effect, layer: 'user', baseOverride: true } : effect
  )),
}) : null
check(Boolean(overrideCatalogSample)
  && overrideCatalogSample.effects.some((item) => item.id === '效果1'
    && item.layer === 'user' && item.baseOverride === true),
  '基础效果覆盖条目保留 layer 与 baseOverride 标记')
const invalidVersionCatalog = mergeCatalog ? mergeCatalog(staticSample, {
  catalogVersion: 1,
  previewRoot: 'free/previews',
  effects: [
    { id: '效果1', name: '坏版本', group: 'motion', kind: 'page', summary: '', frames: 2, shotDir: 'effects/001_新',
      versions: [{ label: '', dir: '', frames: 0 }],
      status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
  ],
}) : null
check(Boolean(invalidVersionCatalog)
  && (invalidVersionCatalog.effects.find((item) => item.id === '效果1') || {}).versions[0].label === '旧',
  '目录 versions 不完整时保留静态版本兜底')
const freeRootCatalog = mergeCatalog ? mergeCatalog(staticSample, {
  catalogVersion: 1,
  previewRoot: 'free',
  effects: [
    { id: '效果25', name: 'free 根', group: 'motion', kind: 'page', summary: '', frames: 2, shotDir: 'effects/025_free',
      versions: [{ label: '免抠图版', dir: 'effects/025_free/免抠图版', frames: 2 }],
      status: { library: 'ready', skill: 'ready', workbench: 'ready' } },
  ],
}) : null
check(Boolean(freeRootCatalog)
  && (freeRootCatalog.effects.find((item) => item.id === '效果25') || {}).shotDir === 'effects/025_free'
  && (freeRootCatalog.effects.find((item) => item.id === '效果25') || {}).versions[0].dir === 'effects/025_free/免抠图版',
  'previewRoot=free 时 shotDir 与 versions.dir 都直接按 free-shot 相对路径接入')
check(source.includes('catalogUi: true')
  && source.includes('if (settings.catalogUi !== true)')
  && source.includes("fetch('/ppt-workbench/effect-catalog', { cache: 'no-store' })")
  && source.includes('setEffectList(merged.effects)')
  && source.includes('const [effectList, setEffectList] = React.useState(() => EFFECT_PREVIEWS)')
  && source.includes('checked: settings.catalogUi === true')
  && source.includes('动态读取效果库目录（实验）')
  && !source.includes('return EFFECT_PREVIEWS.filter')
  && !source.includes('totalCount: EFFECT_PREVIEWS.length')
  && !source.includes('const list = EFFECT_PREVIEWS'),
  '效果目录消费默认开启、仍可关闭回退、/effect-catalog 读取与静态列表 fallback')
check(source.includes("'学习模板'")
  && source.includes('AUTHORING_START_PROMPT')
  && source.includes("使用 ppt-effects-author 技能")
  && source.includes('对象命名规则')
  && source.includes('未经我确认不要发布')
  && source.includes('(sessionId) => AUTHORING_START_PROMPT + refBlock + AUTHORING_SESSION_NOTE(sessionId)')
  && source.includes('开始学习（完全权限）')
  && source.includes("authoringAsk ? h('div'")
  && source.includes('后续修改：直接回到这次打开的作者会话'),
  '工作台模板学习与更新页提供作者学习入口：先完全权限确认，再创建 ppt-effects-author 会话')
check(source.includes("'参考文件 / 模板（可选）'")
  && source.includes("'插入模板目录'")
  && source.includes('onPickDirectory: typeof props.pickDirectory')
  && source.includes('用户已选定的参考文件 / 模板路径')
  && source.includes("setAuthoringRefs('')"),
  '学习模板弹窗可插入参考文件与模板目录，并把所选路径写入作者会话首条消息')
check(source.includes('const AUTHORING_EXAMPLE_PROMPT')
  && source.includes("'你可以提供这些'")
  && source.includes("'示例提示词")
  && source.includes("'复制示例提示词'")
  && source.includes('现在制作效果x')
  && source.includes('参考模板PPT第x到第x页')
  && source.includes('创赛风格等复杂形状与图片修饰')
  && source.includes('复刻边界')
  && source.includes('有多个版本时还要问版本名'),
  '学习模板弹窗提供模板参数复刻示例提示词、复刻边界和多版本收集说明')
check(source.includes('const authoringContinuePrompt')
  && source.includes("authoringSessionId")
  && source.includes('const sessionExists = (sessionId)')
  && source.includes("'继续修改'")
  && source.includes("'新开完全权限会话'")
  && source.includes('这份草稿没有记录原作者会话')
  && source.includes('(sessionId) => authoringContinuePrompt(draft, sessionId)'),
  '作者草稿可继续修改：优先打开原作者会话，找不到时确认新开完全权限会话')
check(source.includes("'更新工作台'")
  && source.includes("fetch('/ppt-workbench/library/update'")
  && source.includes('body: JSON.stringify({ suitePath, confirm })')
  && source.includes('onClick: () => runLibraryUpdate(false)')
  && source.includes('onClick: () => runLibraryUpdate(true)')
  && source.includes("'检查本地套件'")
  && source.includes("'确认更新基础库'")
  && source.includes("libraryUpdateOpen ? h('div'"),
  '工作台模板学习与更新页提供基础库更新入口：先检查、再确认写入，使用 Host 更新路由')
check(source.includes("'联网检查最新版'")
  && source.includes("'下载并更新基础库'")
  && source.includes("'下载并更新插件'")
  && source.includes("fetch('/ppt-workbench/library/latest'")
  && source.includes("fetch('/ppt-workbench/plugin/update'")
  && source.includes('body: JSON.stringify({ remote: true, confirm: true })')
  && source.includes('点按钮才联网')
  && source.includes('pluginUpdateSupported')
  && source.includes('重启 DSH')
  && source.includes('onClick: checkRemoteLibraryUpdate')
  && source.includes('onClick: applyRemoteLibraryUpdate')
  && source.includes('remoteRelease ? h('),
  '工作台提供 GitHub Release 在线检查/下载入口：基础库/预览与插件本体分别更新，插件更新后提示重启')
check(!source.includes('collapsibleSectionHeader(\'设置 GitHub 访问令牌\'')
  && !source.includes("fetch('/ppt-workbench/github-token'")
  && !source.includes("'GitHub 访问令牌'"),
  '公开仓库普通界面不显示 token 设置入口')
check(source.includes("const views = ['new', 'gallery', 'template', 'drafts', 'results', 'help']")
  && source.includes('React.useState(() => viewToNav[initialView]'),
  '工作台恢复状态时 views 包含 template，navActive 由 view 推导，避免高亮与内容不一致')
check(source.includes('PLUGIN_UPDATE_NOTICE_KEY')
  && source.includes('writePluginUpdateNotice')
  && source.includes('readPluginUpdateNotice')
  && source.includes("id: 'ppt-effects-workbench-plugin-update-notice'")
  && source.includes('openPluginUpdateNoticePanel')
  && source.includes("fetch('/ppt-workbench/library/status', { cache: 'no-store' })")
  && source.includes('pluginVersion'),
  '插件更新触发 HMR 重载后保留待确认通知：自动打开工作台、校验插件版本并显示持久提示')
check(source.includes("fetch('/ppt-workbench/library/source-sync'")
  && source.includes("'从原效果库同步'")
  && source.includes("'检查差异'")
  && source.includes("'确认同步'")
  && source.includes('sourceLibraryRoot'),
  '工作台更新弹窗提供原库→基础快照的检查/确认入口')
check(source.includes("'作者草稿'")
  && source.includes("fetch('/ppt-workbench/authoring/drafts'")
  && source.includes("fetch('/ppt-workbench/user-effect/publish'")
  && source.includes("'确认入库'")
  && source.includes("'确认更新'")
  && source.includes("authorDraftsOpen ? h('div'")
  && source.includes("fetch('/ppt-workbench/authoring/delete'")
  && source.includes('authorDraftDeleteConfirm')
  && source.includes('删除作者草稿')
  && source.includes('确认删除草稿')
  && source.includes('free/authoring'),
  '工作台提供作者草稿审核入口：展示预览，可入库/更新或移到 .trash 删除草稿')
check(source.includes("['template', '模板学习与更新'")
  && source.includes("{ new: 'new', gallery: 'gallery', template: 'template'")
  && source.includes("view === 'template' ? h(TemplateUpdatePage")
  && source.includes('function TemplateUpdatePage')
  && source.includes('data-view="template"')
  && source.includes('onAuthoring: openAuthoring')
  && source.includes('onUpdate: openLibraryUpdate')
  && !source.includes('onClick: openAuthorDrafts')
  && !source.includes('先预览确认，再以完全权限创建作者会话')
  && !source.includes('查看工作区作者草稿；预览后逐份确认入库或更新'),
  '左侧新增模板学习与更新页；顶部旧学习/更新/作者草稿按钮已移走')
check(source.includes('function AuthorDraftsPanel')
  && source.includes("['ppt', '演示稿草稿 ('")
  && source.includes("['author', '作者草稿 ('")
  && source.includes('onOpenAuthorDraft: openAuthorDraft')
  && source.includes("if (view === 'drafts') void loadAuthorDrafts()")
  && source.includes('[authorDraftFocus].map')
  && source.includes('查看并入库')
  && source.includes('查看并更新')
  && source.includes('确认入库'),
  '作者草稿并入我的草稿页：来源切换、点击详情、二次确认入库/更新')
check(source.includes("fetch('/ppt-workbench/library/status'")
  && source.includes("'当前库状态'")
  && source.includes('基础库路径：')
  && source.includes('用户库路径：')
  && source.includes('查看路径详情')
  && source.includes('从原效果库同步'),
  '更新弹窗显示基础/用户/有效库版本，路径/同步区不再铺满弹窗')
check(source.includes('const [libraryPathsOpen')
  && source.includes('const [localSuiteOpen')
  && source.includes('const [baseVisibilityOpen')
  && source.includes("collapsibleSectionHeader('用本地套件更新'")
  && source.includes("collapsibleSectionHeader('基础效果可见性（隐藏/恢复）'")
  && source.includes("collapsibleSectionHeader('查看路径详情'")
  && source.includes('const [libraryUpdateOpen'),
  '更新弹窗把路径、本地套件和基础效果可见性折叠，降低首屏密度')
check(source.includes("fetch('/ppt-workbench/base-effect/visibility'")
  && source.includes("'基础效果可见性（隐藏/恢复）'")
  && source.includes("'覆盖基础效果（可选）'")
  && source.includes('baseEffectId'),
  '工作台提供基础效果隐藏/恢复与作者草稿覆盖入口（调用 Host 路由和发布参数）')
check(source.includes('const TOUR_OVERVIEW = [')
  && source.includes("'/ppt-workbench/mascot/dsh'")
  && source.includes('function DshMascot')
  && source.includes('h(DshMascot, {')
  && source.includes('tourOverview')
  && source.includes("'看小鲸娘引导'")
  && !source.includes('WorkbenchGuide'),
  '现有新手引导扩展为小鲸娘功能总览，不再单列帮助页卡片')
check(source.includes('const questionIsMulti = (question) => Boolean(')
  && source.includes('question.multiSelect === true || question.multi_select === true')
  && source.includes("'可多选'")
  && source.includes("'aria-pressed': active"),
  '问答选项统一单选/多选识别，多选问题有明确标记')
console.log(failures === 0 ? '\n全部通过' : '\n失败 ' + failures + ' 项')
if (failures > 0) process.exitCode = 1
