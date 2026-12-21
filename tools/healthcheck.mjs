// ppt-effects 工作台健康检查（只读，不修改任何文件）
// 用法：
//   node tools\healthcheck.mjs           （在插件目录下；需要 DSH 的 node 运行时）
//   tools\workbench_healthcheck.cmd      （工作区包装器，推荐）
//   ... --offline                        跳过 DeepSeek 网络校验
//   ... --preinstall                     install.ps1 装完但还没在 DSH 注册插件时用（profile 两项只警告）
// 退出码：0 = 无 FAIL；1 = 有 FAIL。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath, pathToFileURL } from 'node:url'

const offline = process.argv.includes('--offline')
const preinstall = process.argv.includes('--preinstall')
const pluginDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const pluginPkg = JSON.parse(fs.readFileSync(path.join(pluginDir, 'package.json'), 'utf8'))
const pluginId = pluginPkg.name || '@local/ppt-effects-workbench'
const home = os.homedir()
const profileDir = path.join(home, '.dsh', 'profiles', process.env.DSH_PROFILE || 'desktop')
const profilePkgPath = path.join(profileDir, 'package.json')
const profilePatchPath = path.join(profileDir, 'cordis.patch.yml')
const skillsDir = path.join(home, '.dsh', 'skills')
const skillDir = path.join(skillsDir, 'ppt-master')
const effectsLink = path.join(skillsDir, 'ppt-effects')

const EXPECTED_TOOLS = [
  'pm_pptx_to_svg', 'pm_svg_to_pptx', 'pm_pptx_intake', 'pm_delivery_check',
  'pm_opc_validate', 'pm_svg_quality', 'pm_text_measure', 'pm_preset_shape',
  'pm_animations', 'pm_template_import', 'pm_apply_template', 'pm_template_preview',
  'pm_shape_boolean',
]
const EXPECTED_SCRIPTS = [
  'pptx_to_svg.py', 'svg_to_pptx.py', 'pptx_intake.py', 'pptx_delivery_check.py',
  'pptx_opc_validation.py', 'svg_quality_checker.py', 'text_measure.py', 'preset_shape_svg.py',
  'pptx_animations.py', 'pptx_template_import.py', 'apply_template.py', 'template_preview_pptx.py',
  'shape_boolean_svg.py',
]

const results = []
const pass = (name, detail = '') => results.push({ level: 'PASS', name, detail })
const warn = (name, detail = '') => results.push({ level: 'WARN', name, detail })
const fail = (name, detail = '') => results.push({ level: 'FAIL', name, detail })

async function check(name, fn) {
  try {
    await fn()
  } catch (error) {
    fail(name, error instanceof Error ? error.message : String(error))
  }
}

const userConfigPath = path.join(home, '.dsh', 'ppt-effects-workbench.json')
function cfgValue(key) {
  try {
    const config = JSON.parse(fs.readFileSync(userConfigPath, 'utf8').replace(/^\uFEFF/, ''))
    return config[key] || ''
  } catch {
    return ''
  }
}
const libraryRoot = process.env.PPT_EFFECTS_LIB || cfgValue('libraryRoot') || (fs.existsSync(effectsLink) ? fs.realpathSync(effectsLink) : '')
const workspaceRoot = process.env.DSH_WORKSPACE || cfgValue('workspaceRoot') || path.join(pluginDir, '..')

function cfgPython() {
  const fromConfig = cfgValue('pythonPath')
  if (fromConfig) return fromConfig
  try {
    const yml = fs.readFileSync(path.join(pluginDir, 'cordis.patch.yml'), 'utf8')
    const match = yml.match(/pythonPath:\s*'([^']+)'/) || yml.match(/pythonPath:\s*"([^"]+)"/) || yml.match(/pythonPath:\s*(\S+)/)
    return match ? match[1] : ''
  } catch {
    return ''
  }
}

await check('插件文件完整', () => {
  const files = ['package.json', 'cordis.patch.yml', 'lib/index.js', 'client.js', 'locale/en.json', 'locale/zh.json', 'docs/DETAIL.md', 'docs/WORKFLOW.md', 'icon.svg']
  const missing = files.filter((file) => !fs.existsSync(path.join(pluginDir, file)))
  if (missing.length > 0) throw new Error(`缺少 ${missing.join(', ')}`)
  for (const file of ['locale/en.json', 'locale/zh.json']) JSON.parse(fs.readFileSync(path.join(pluginDir, file), 'utf8'))
  pass('插件文件完整', `${files.length} 个文件，locale 可解析`)
})

await check('效果预览数据', () => {
  const text = fs.readFileSync(path.join(pluginDir, 'client.js'), 'utf8')
  const count = (text.match(/data:image\/jpeg;base64,/g) ?? []).length
  if (count < 1) throw new Error('client.js 没有预览数据；运行 tools/build_effect_previews.py')
  pass('效果预览数据', `${count} 张缩略图`)
})

await check('profile 登记', () => {
  const pkg = JSON.parse(fs.readFileSync(profilePkgPath, 'utf8').replace(/^\uFEFF/, ''))
  const bundles = pkg?.dsh?.profile?.bundles ?? []
  const dep = pkg?.dependencies?.[pluginId]
  const bundleRegistered = bundles.includes(pluginId) && Boolean(dep)
  let patchRegistered = false
  if (fs.existsSync(profilePatchPath)) {
    patchRegistered = fs.readFileSync(profilePatchPath, 'utf8').includes(pluginId)
  }
  if (!bundleRegistered && !patchRegistered) {
    const message = '还没有登记 ' + pluginId + '：请在 DSH 插件管理里安装/启用这个 bundle（或按 README 手动链接）'
    if (preinstall) { warn('profile 登记', message + '（装好后再复查）'); return }
    throw new Error(message)
  }
  pass('profile 登记', bundleRegistered ? ('bundle 已启用（' + pluginId + '）') : ('profile cordis.patch.yml 已登记（' + pluginId + '）'))
})

await check('profile 链接', () => {
  const link = path.join(profileDir, 'node_modules', ...pluginId.split('/'))
  if (!fs.existsSync(link)) {
    if (preinstall) { warn('profile 链接', '还没装进 profile（装好后再复查）'); return }
    throw new Error('找不到 profile 里的 ' + pluginId + '（装好后应存在 ' + link + '）')
  }
  if (!fs.existsSync(path.join(link, 'lib', 'index.js'))) throw new Error('profile 安装目录缺少 lib/index.js')
  const real = fs.realpathSync(link)
  pass('profile 链接', real)
})

await check('无重复 insert', () => {
  if (!fs.existsSync(profilePatchPath)) return pass('无重复 insert', '无 cordis.patch.yml')
  const pkg = JSON.parse(fs.readFileSync(profilePkgPath, 'utf8').replace(/^\uFEFF/, ''))
  const bundleRegistered = (pkg?.dsh?.profile?.bundles ?? []).includes(pluginId)
  const patchRegistered = fs.readFileSync(profilePatchPath, 'utf8').includes(pluginId)
  if (bundleRegistered && patchRegistered) {
    throw new Error('bundle 已启用，profile cordis.patch.yml 又 insert 了 ' + pluginId + '，会重复加载')
  }
  pass('无重复 insert')
})

await check('ppt-master 脚本', () => {
  if (!fs.existsSync(path.join(skillDir, 'SKILL.md'))) return warn('ppt-master 脚本', '未安装 ppt-master：只能浏览/改版，13 个 pm_* 工具与生成路线不可用（core 版才可忽略）')
  const scriptsDir = path.join(skillDir, 'scripts')
  const missing = EXPECTED_SCRIPTS.filter((file) => !fs.existsSync(path.join(scriptsDir, file)))
  if (missing.length > 0) throw new Error(`缺少脚本 ${missing.join(', ')}`)
  pass('ppt-master 脚本', `${EXPECTED_SCRIPTS.length}/${EXPECTED_SCRIPTS.length}`)
})

await check('ppt-effects 联接', () => {
  if (!libraryRoot) return warn('ppt-effects 联接', '未配置效果库（可忽略）')
  if (!fs.existsSync(path.join(libraryRoot, 'SKILL.md'))) return warn('ppt-effects 联接', libraryRoot + ' 下没有 SKILL.md')
  pass('ppt-effects 联接', libraryRoot)
})

await check('python 依赖', () => {
  const configured = cfgPython()
  if (configured && !fs.existsSync(configured)) throw new Error(`配置的 python 不存在：${configured}`)
  const python = configured || 'python'
  const code = 'import importlib.util as u, json, sys; mods=["pptx","lxml","PIL","pathops","uharfbuzz","xlsxwriter","yaml","numpy","pymupdf"]; print(json.dumps({"version":sys.version.split()[0],"mods":{m: bool(u.find_spec(m)) for m in mods}}))'
  const raw = execFileSync(python, ['-c', code], { encoding: 'utf8', windowsHide: true, timeout: 30000 })
  const info = JSON.parse(raw.trim().split(/\r?\n/).pop())
  const missing = Object.entries(info.mods).filter(([, ok]) => !ok).map(([name]) => name)
  if (missing.length > 0) throw new Error(`python ${info.version} 缺少模块 ${missing.join(', ')}`)
  pass('python 依赖', `${info.version}；${Object.keys(info.mods).length} 个模块齐全`)
})

await check('安全导出自测', () => {
  const python = cfgPython() || 'python'
  const script = path.join(pluginDir, 'tools', 'safe_export.py')
  if (!fs.existsSync(script)) return warn('安全导出自测', '缺少 safe_export.py')
  const output = execFileSync(python, [script, '--self-test'], { encoding: 'utf8', windowsHide: true, timeout: 120000 })
  if (!/PASS/.test(output)) throw new Error(output.slice(-200))
  pass('安全导出自测', '版本化 / 备份 / receipt')
})

await check('页操作自测', () => {
  const python = cfgPython() || 'python'
  const script = path.join(pluginDir, 'tools', 'deck_ops.py')
  if (!fs.existsSync(script)) return warn('页操作自测', '缺少 deck_ops.py')
  const output = execFileSync(python, [script, 'self-test'], { encoding: 'utf8', windowsHide: true, timeout: 120000 })
  if (!/PASS/.test(output)) throw new Error(output.slice(-200))
  pass('页操作自测', 'move / delete 页序正确')
})

await check('可选 HEIC 支持', () => {
  const python = cfgPython() || 'python'
  const code = 'import importlib.util as u; print(bool(u.find_spec("pillow_heif")))'
  const raw = execFileSync(python, ['-c', code], { encoding: 'utf8', windowsHide: true, timeout: 30000 }).trim()
  if (raw.endsWith('True')) pass('可选 HEIC 支持', 'pillow-heif 已安装')
  else warn('可选 HEIC 支持', '未装 pillow-heif：HEIC 需先转 JPG/PNG')
})

await check('字体', () => {
  const fontsDir = path.join(process.env.WINDIR || 'C:\\Windows', 'Fonts')
  const files = fs.existsSync(fontsDir) ? fs.readdirSync(fontsDir) : []
  const hasSans = files.some((file) => /^NotoSansSC/i.test(file))
  const hasSerif = files.some((file) => /^NotoSerifSC/i.test(file))
  const missing = []
  if (!hasSans) missing.push('Noto Sans SC')
  if (!hasSerif) missing.push('Noto Serif SC')
  if (missing.length === 0) pass('字体', 'Noto Sans SC / Noto Serif SC 已安装')
  else warn('字体', '缺 ' + missing.join('、') + '，成品可能被替换字体')
})

let defs = []
await check('工具注册', async () => {
  const mod = await import(pathToFileURL(path.join(pluginDir, 'lib', 'index.js')).href)
  const captured = []
  mod.apply({ tools: { register: (definition) => captured.push(definition) } }, {})
  defs = captured
  const names = new Set(defs.map((definition) => definition.name))
  const missing = EXPECTED_TOOLS.filter((name) => !names.has(name))
  if (missing.length > 0) throw new Error(`缺少工具 ${missing.join(', ')}`)
  for (const definition of defs) {
    const parameters = definition.parameters
    if (!parameters || parameters.type !== 'object' || !parameters.properties) {
      throw new Error(`${definition.name} 的 parameters 不是 object 根`)
    }
    if (!Array.isArray(parameters.required)) throw new Error(`${definition.name} 缺少 required 数组`)
    for (const name of parameters.required) {
      if (!(name in parameters.properties)) throw new Error(`${definition.name} required 含不存在参数 ${name}`)
    }
    for (const [name, property] of Object.entries(parameters.properties)) {
      if (!property || typeof property.type !== 'string') throw new Error(`${definition.name}.${name} 缺少 type`)
      if ('required' in property) throw new Error(`${definition.name}.${name} 属性里残留 required`)
    }
  }
  pass('工具注册', `${defs.length} 个，schema 结构合法`)
})

await check('DeepSeek 接受 schema', async () => {
  if (offline) return warn('DeepSeek 接受 schema', '已跳过（--offline）')
  if (defs.length === 0) throw new Error('工具注册失败，跳过')
  const cred = fs.readFileSync(path.join(home, '.dsh', '.credentials.yaml'), 'utf8')
  const match = cred.match(/deepseek-account-platform\/default:\s*\r?\n\s*kind:\s*grant\s*\r?\n\s*payload:\s*\r?\n\s*version:\s*\d+\s*\r?\n\s*token:\s*(\S+)/)
  if (!match) throw new Error('未找到 deepseek-account token')
  let response
  try {
    response = await fetch('https://api.deepseek.com/anthropic/v1/messages', {
      method: 'POST',
      headers: { 'x-dsh-auth-token': match[1].trim(), 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
      body: JSON.stringify({
        model: 'deepseek-flash',
        max_tokens: 16,
        messages: [{ role: 'user', content: 'ping' }],
        tools: defs.map((definition) => ({ name: definition.name, description: definition.description, input_schema: definition.parameters })),
      }),
      signal: AbortSignal.timeout(30000),
    })
  } catch (error) {
    return warn('DeepSeek 接受 schema', `网络不可达（${error instanceof Error ? error.message : error}）`)
  }
  if (response.status !== 200) {
    const body = (await response.text()).slice(0, 300)
    throw new Error(`HTTP ${response.status}: ${body}`)
  }
  pass('DeepSeek 接受 schema', 'HTTP 200')
})

await check('git 状态', () => {
  if (!fs.existsSync(path.join(pluginDir, '.git'))) return pass('git 状态', '发布包/非 git 安装（跳过）')
  const status = execFileSync('git', ['-C', pluginDir, 'status', '--porcelain'], { encoding: 'utf8', windowsHide: true }).trim()
  const log = execFileSync('git', ['-C', pluginDir, 'log', '-1', '--oneline'], { encoding: 'utf8', windowsHide: true }).trim()
  if (status) warn('git 状态', `有未提交改动：${status.split(/\r?\n/).length} 个文件；最近提交 ${log}`)
  else pass('git 状态', `干净；最近提交 ${log}`)
})

await check('预览与参考件同步', () => {
  const effectsRoot = libraryRoot ? path.join(libraryRoot, 'effects') : ''
  const previewsRoot = path.join(workspaceRoot, 'free', 'previews', 'effects')
  if (!effectsRoot || !fs.existsSync(effectsRoot) || !fs.existsSync(previewsRoot)) return warn('预览与参考件同步', '缺少效果库或预览目录（core 版可忽略）')
  const stale = []
  for (const name of fs.readdirSync(effectsRoot)) {
    const refDir = path.join(effectsRoot, name, 'reference')
    if (!fs.existsSync(refDir)) continue
    const refs = fs.readdirSync(refDir).filter((file) => file.endsWith('.pptx'))
    if (refs.length === 0) continue
    const newestRef = Math.max(...refs.map((file) => fs.statSync(path.join(refDir, file)).mtimeMs))
    const preview = path.join(previewsRoot, name, 'p01.jpg')
    if (!fs.existsSync(preview)) {
      stale.push(name + '（缺预览）')
      continue
    }
    if (fs.statSync(preview).mtimeMs < newestRef) stale.push(name)
  }
  if (stale.length > 0) throw new Error('预览比参考件旧：' + stale.join('、'))
  pass('预览与参考件同步', '逐页预览均不早于参考件')
})

await check('动效预览资源', () => {
  // 卡片缩略图是内嵌在 client.js 的；这里查的是点开大图/播放动效要用的 free/previews
  const previews = path.join(workspaceRoot, 'free', 'previews')
  const effects = path.join(previews, 'effects')
  const videos = path.join(previews, 'effect-videos')
  if (!fs.existsSync(previews)) {
    return warn('动效预览资源', '未安装 previews 包：卡片能看，点开大图/播放动效会空白（解压 ppt-effects-previews-*.zip 到 ' + workspaceRoot + '）')
  }
  const dirs = fs.existsSync(effects) ? fs.readdirSync(effects).filter((name) => fs.statSync(path.join(effects, name)).isDirectory()) : []
  const withP01 = dirs.filter((name) => fs.existsSync(path.join(effects, name, 'p01.jpg')))
  const videoCount = fs.existsSync(videos) ? fs.readdirSync(videos).filter((file) => file.endsWith('.mp4')).length : 0
  if (withP01.length === 0) {
    return warn('动效预览资源', 'previews 目录存在但没有 p01.jpg：点开大图会空白，检查解压位置是否为 ' + effects)
  }
  if (videoCount === 0) {
    return warn('动效预览资源', withP01.length + ' 个效果有静态帧，但没有动效视频（播放会失败）')
  }
  pass('动效预览资源', withP01.length + '/' + dirs.length + ' 个效果有 p01，' + videoCount + ' 个动效视频')
})

await check('视觉基线覆盖', () => {
  const effectsRoot = libraryRoot ? path.join(libraryRoot, 'effects') : ''
  const baselineRoot = path.join(pluginDir, 'tools', 'baseline-matrix')
  if (!effectsRoot || !fs.existsSync(effectsRoot)) return warn('视觉基线覆盖', '缺少效果库（core 版可忽略）')
  if (!fs.existsSync(baselineRoot)) return warn('视觉基线覆盖', '还没有基线目录（先跑 visual_matrix --update）')
  const motion = fs.readdirSync(effectsRoot).filter((name) => /^\d{3}_/.test(name))
  const files = new Set(fs.readdirSync(baselineRoot))
  const missing = motion.filter((name) => !files.has(name + '-p01.png'))
  if (missing.length > 0) throw new Error('缺少基线：' + missing.join('、'))
  const previewsRoot = path.join(workspaceRoot, 'free', 'previews', 'effects')
  const missingTail = motion.filter((name) => {
    const dir = path.join(previewsRoot, name)
    const pages = fs.existsSync(dir) ? fs.readdirSync(dir).filter((file) => /^p\d+\.jpg$/.test(file)).length : 0
    if (pages < 3) return false
    return !files.has(name + '-p' + String(pages).padStart(2, '0') + '.png')
  })
  if (missingTail.length > 0) throw new Error('缺少尾页基线：' + missingTail.join('、'))
  pass('视觉基线覆盖', motion.length + ' 个效果均有 p01 基线（多页效果含尾页）')
})

await check('素材与分组一致性', () => {
  const python = cfgPython() || 'python'
  const script = path.join(pluginDir, 'tools', 'check_material_sync.py')
  let output = ''
  try {
    output = execFileSync(python, [script], {
      encoding: 'utf8', windowsHide: true, timeout: 180000,
      env: { ...process.env, PPT_EFFECTS_LIB: libraryRoot || process.env.PPT_EFFECTS_LIB || '', DSH_WORKSPACE: workspaceRoot },
    })
  } catch (error) {
    output = String((error && (error.stdout || error.message)) || error)
    const lines = output.trim().split(/\r?\n/).filter(Boolean)
    throw new Error(lines.slice(-3).join(' / '))
  }
  const last = output.trim().split(/\r?\n/).pop() || ''
  pass('素材与分组一致性', last)
})

await check('界面与自由创作自检', () => {
  const suite = ['test_ui_smoke.mjs', 'test_pages.mjs', 'test_free_state.mjs', 'test_image_need.mjs', 'test_routes.mjs', 'test_effect_catalog.mjs']
  let pagesCount = 0
  for (const file of suite) {
    let out = ''
    try {
      out = execFileSync(process.execPath, [path.join(pluginDir, 'tools', file)], { encoding: 'utf8', stdio: 'pipe', windowsHide: true, env: { ...process.env, DSH_WORKSPACE: workspaceRoot, PPT_EFFECTS_LIB: libraryRoot || process.env.PPT_EFFECTS_LIB || '' } })
    } catch (error) {
      const output = String((error && (error.stdout || error.message)) || error).slice(-300)
      throw new Error(file + ' 失败：' + output)
    }
    if (file === 'test_pages.mjs') pagesCount = (String(out).match(/^PASS /gm) || []).length
  }
  pass('界面与自由创作自检', '冒烟 15 项 / 整页视图 ' + (pagesCount || '?') + ' 项 / 持久化 10 项 / 图片累计 11 场景 / 路由契约 4 项')
})

const fails = results.filter((result) => result.level === 'FAIL')
const warns = results.filter((result) => result.level === 'WARN')
for (const result of results) {
  console.log(`[${result.level}] ${result.name}${result.detail ? ` — ${result.detail}` : ''}`)
}
console.log('')
console.log(`结果：${results.length - fails.length - warns.length} 通过 / ${warns.length} 警告 / ${fails.length} 失败`)
if (fails.length > 0) {
  console.log('失败项需要处理；警告项通常不阻塞使用。')
  process.exitCode = 1
}
