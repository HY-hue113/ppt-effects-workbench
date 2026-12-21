// Host 接线测试：临时 HOME 下用基础/用户库配置启动，验证启动构建和保存配置重建。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { isEffectiveLibrary } from '../lib/library-overlay.js'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PACKAGE_VERSION = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8')).version
const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

function writeFile(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text, 'utf8')
}

function writeJson(file, value) {
  writeFile(file, JSON.stringify(value, null, 2) + '\n')
}

function markReadOnly(root) {
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const absolute = path.join(root, entry.name)
    if (entry.isDirectory()) markReadOnly(absolute)
    else fs.chmodSync(absolute, 0o444)
  }
}

function removeTree(root) {
  if (!fs.existsSync(root)) return
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const absolute = path.join(root, entry.name)
    if (entry.isDirectory()) removeTree(absolute)
    else {
      try { fs.chmodSync(absolute, 0o666) } catch (_error) { /* ignore */ }
    }
  }
  fs.rmSync(root, { recursive: true, force: true })
}

function callHandler(route, body) {
  return new Promise((resolve, reject) => {
    const payload = JSON.stringify(body)
    const request = {
      method: 'POST',
      async *[Symbol.asyncIterator]() {
        yield Buffer.from(payload, 'utf8')
      },
    }
    let settled = false
    const response = {
      status: 0,
      text: '',
      writeHead(status) { this.status = status },
      end(value) {
        this.text = String(value || '')
        if (settled) return
        settled = true
        resolve({ status: this.status, text: this.text })
      },
    }
    try {
      const result = route.handler(request, response)
      if (result && typeof result.then === 'function') {
        result.catch((error) => {
          if (!settled) {
            settled = true
            reject(error)
          }
        })
      }
    } catch (error) {
      if (!settled) {
        settled = true
        reject(error)
      }
    }
  })
}

function baseCatalog() {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    previewRoot: 'free/previews',
    library: { version: '1.0.0', gitHead: 'base-host-test' },
    effects: [{
      id: '效果1', name: '基础效果', group: 'motion', kind: 'page', summary: '基础说明',
      frames: 1, shotDir: 'effects/001_base',
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      skill: { spec: 'effects/001_base/spec.json', recipe: 'effects/001_base/recipe.md' },
    }],
  }
}

function userCatalog() {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: [{
      id: '效果U-HOST', name: 'Host 用户效果', group: 'motion', kind: 'page', summary: '启动构建用户层',
      frames: 1, shotDir: 'effects/U_host',
      status: { library: 'ready', skill: 'ready', workbench: 'pending' },
      skill: { spec: 'effects/U_host/spec.json', recipe: 'effects/U_host/recipe.md' },
    }],
  }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-effects-host-overlay-'))
const tempHome = path.join(tmp, 'home')
const baseRoot = path.join(tmp, 'base')
const userRoot = path.join(tmp, 'user')
const effectiveRoot = path.join(tmp, 'effective')
const effective2 = path.join(tmp, 'effective-2')
const workspace = path.join(tmp, 'workspace')
const previousUserProfile = process.env.USERPROFILE
const previousHome = process.env.HOME
const disposers = []

try {
  writeFile(path.join(baseRoot, 'SKILL.md'), '# 基础技能\n\n基础说明\n')
  writeFile(path.join(baseRoot, 'index.md'), '# 基础目录\n\n- 效果1\n')
  writeJson(path.join(baseRoot, 'effect-catalog.json'), baseCatalog())
  writeFile(path.join(baseRoot, 'tools', 'check.py'), 'BASE_TOOL = True\n')
  writeFile(path.join(baseRoot, 'effects', '001_base', 'spec.json'), '{"name":"base"}\n')
  writeFile(path.join(baseRoot, 'effects', '001_base', 'recipe.md'), '# base recipe\n')
  writeFile(path.join(baseRoot, 'template-tools', 'tools', 'fill_template.py'), '# base template tool\n')
  markReadOnly(baseRoot)

  writeJson(path.join(userRoot, 'effect-catalog.json'), userCatalog())
  writeFile(path.join(userRoot, 'effects', 'U_host', 'spec.json'), '{"name":"user"}\n')
  writeFile(path.join(userRoot, 'effects', 'U_host', 'recipe.md'), '# host user recipe\n')
  fs.mkdirSync(workspace, { recursive: true })
  fs.mkdirSync(path.join(tempHome, '.dsh'), { recursive: true })
  writeFile(
    path.join(tempHome, '.dsh', 'profiles', 'desktop', 'node_modules', 'dsh-whale-widget', 'assets', 'DSniang1.png'),
    'fake-dsh-mascot',
  )
  const tempConfigPath = path.join(tempHome, '.dsh', 'ppt-effects-workbench.json')
  writeJson(tempConfigPath, {
    workspaceRoot: workspace,
    desktopDir: path.join(tmp, 'desktop'),
    libraryRoot: effectiveRoot,
    baseLibraryRoot: baseRoot,
    userLibraryRoot: userRoot,
    pythonPath: 'python',
    powerPointExe: '',
    skillDir: path.join(tempHome, '.dsh', 'skills', 'ppt-master'),
    updateRepo: 'test/repo',
  })
  // Windows PowerShell 5.1 的 Set-Content -Encoding UTF8 会写 BOM；Host 必须能读。
  fs.writeFileSync(tempConfigPath, '\uFEFF' + fs.readFileSync(tempConfigPath, 'utf8'), 'utf8')

  process.env.USERPROFILE = tempHome
  process.env.HOME = tempHome
  const mod = await import(pathToFileURL(path.join(ROOT, 'lib', 'index.js')).href)
  const routes = []
  const providers = []
  const tools = []
  const invalidations = []
  const credentialValues = new Map()
  const credentials = {
    async resolve(ref) {
      if (credentialValues.has(ref)) return { value: credentialValues.get(ref), source: 'file' }
      const env = process.env[ref]
      return env && String(env).trim() ? { value: String(env).trim(), source: 'env' } : undefined
    },
    async describe(ref) {
      if (credentialValues.has(ref)) return { configured: true, source: 'file', writable: true }
      const env = process.env[ref]
      return env && String(env).trim()
        ? { configured: true, source: 'env', writable: true }
        : { configured: false, writable: true }
    },
    async set(ref, value) {
      if (!String(value || '').trim()) throw new Error('empty credential')
      credentialValues.set(ref, String(value))
    },
    async unset(ref) {
      credentialValues.delete(ref)
    },
  }
  const ctx = {
    tools: { register(definition) { tools.push(definition) } },
    commands: { register() {} },
    webServer: { register(def) { routes.push(def); return () => {} } },
    agents: { list: () => [] },
    get(name) {
      return name === 'credentials' ? credentials : undefined
    },
    skills: {
      registerProvider(factory) {
        const control = { invalidate() { invalidations.push(Date.now()) } }
        providers.push(factory(control))
        return () => {}
      },
    },
    effect(fn) {
      if (typeof fn !== 'function') return
      try {
        const disposer = fn()
        if (typeof disposer === 'function') disposers.push(disposer)
      } catch (_error) { /* ignore */ }
    },
  }
  mod.apply(ctx, {})

  check('启动时构建有效库', isEffectiveLibrary(effectiveRoot)
    && fs.existsSync(path.join(effectiveRoot, 'effect-catalog.json')))
  check('BOM 开头的配置文件仍能读取', isEffectiveLibrary(effectiveRoot)
    && fs.existsSync(path.join(effectiveRoot, 'effect-catalog.json')))
  const provider = providers.find((item) => item.name === 'ppt-effects-workbench')
  check('注册作者学习 skill provider', providers.some((item) => item.name === 'ppt-effects-workbench-author'))
  check('注册用户效果发布工具', tools.some((definition) => definition.name === 'publish_user_effect'))
  check('注册用户效果删除工具', tools.some((definition) => definition.name === 'delete_user_effect'))
  check('注册基础库更新工具', tools.some((definition) => definition.name === 'update_effect_library'))
check('注册基础库更新路由', routes.some((item) => item.path === '/ppt-workbench/library/update'))
check('注册 Release 在线检查路由', routes.some((item) => item.path === '/ppt-workbench/library/latest'))
check('注册库状态路由', routes.some((item) => item.path === '/ppt-workbench/library/status'))
check('注册原库同步路由', routes.some((item) => item.path === '/ppt-workbench/library/source-sync'))
check('注册 GitHub token 路由', routes.some((item) => item.path === '/ppt-workbench/github-token'))
check('注册基础效果可见性路由', routes.some((item) => item.path === '/ppt-workbench/base-effect/visibility'))
check('注册基础效果可见性工具', tools.some((item) => item.name === 'set_base_effect_visibility'))
check('注册小鲸娘形象路由', routes.some((item) => item.path === '/ppt-workbench/mascot/dsh'))
{
  const indexSource = fs.readFileSync(path.join(ROOT, 'lib', 'index.js'), 'utf8')
  check('Release 路由优先通过凭据存储读取 GitHub token',
    indexSource.includes("const GITHUB_TOKEN_REFS = ['PPT_EFFECTS_GITHUB_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN']")
      && indexSource.includes('githubToken: await resolveGithubToken()'))
}
  check('注册作者草稿审核路由', routes.some((item) => item.path === '/ppt-workbench/authoring/drafts'))
  check('注册作者草稿删除路由', routes.some((item) => item.path === '/ppt-workbench/authoring/delete'))
  const listed = provider ? await provider.list() : []
  const skill = provider ? await provider.get({ name: 'ppt-effects' }) : null
  check('启动后的 skill provider 读取有效库',
    listed.length === 1
    && listed[0].resourceBase.path === path.resolve(effectiveRoot)
    && skill
    && skill.content.includes('效果U-HOST'))

  writeJson(path.join(userRoot, 'effect-catalog.json'), {
    ...userCatalog(),
    effects: [
      ...userCatalog().effects,
      {
        ...userCatalog().effects[0],
        id: '效果U-HOST-2',
        name: 'Host 第二个用户效果',
        shotDir: 'effects/U_host2',
        skill: { spec: 'effects/U_host2/spec.json', recipe: 'effects/U_host2/recipe.md' },
      },
    ],
  })
  writeFile(path.join(userRoot, 'effects', 'U_host2', 'spec.json'), '{"name":"user2"}\n')
  writeFile(path.join(userRoot, 'effects', 'U_host2', 'recipe.md'), '# host user recipe 2\n')

  const route = routes.find((item) => item.path === '/ppt-workbench/config')
  const payload = {
    workspaceRoot: workspace,
    desktopDir: path.join(tmp, 'desktop'),
    libraryRoot: effective2,
    baseLibraryRoot: baseRoot,
    userLibraryRoot: userRoot,
    pythonPath: 'python',
    powerPointExe: '',
    skillDir: path.join(tempHome, '.dsh', 'skills', 'ppt-master'),
  }
  const encoded = Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url')
  const response = await route.resource({ url: 'http://127.0.0.1/ppt-workbench/config?payload=' + encoded })
  const body = await response.json()
  check('保存配置时按需构建新有效库', response.status === 200 && body.ok === true
    && isEffectiveLibrary(effective2), JSON.stringify(body.error || {
    status: response.status,
    effective: effective2,
  }))
  check('配置响应保留基础/用户库', body.config && body.config.baseLibraryRoot === baseRoot
    && body.config.userLibraryRoot === userRoot && body.config.updateRepo === 'test/repo')
  const listed2 = provider ? await provider.list() : []
  const skill2 = provider ? await provider.get({ name: 'ppt-effects' }) : null
  check('保存后 skill provider 跟随新有效库',
    listed2.length === 1
    && listed2[0].resourceBase.path === path.resolve(effective2)
    && skill2
    && skill2.content.includes('效果U-HOST-2'))
  check('配置保存触发 skill 缓存失效', invalidations.length > 0)
  const saved = JSON.parse(fs.readFileSync(path.join(tempHome, '.dsh', 'ppt-effects-workbench.json'), 'utf8'))
  check('配置已持久化基础/用户库', saved.baseLibraryRoot === baseRoot && saved.userLibraryRoot === userRoot
    && saved.libraryRoot === effective2 && saved.updateRepo === 'test/repo')

  const statusRoute = routes.find((item) => item.path === '/ppt-workbench/library/status')
  const statusResponse = statusRoute
    ? await statusRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/library/status' })
    : null
  const statusBody = statusResponse ? await statusResponse.json() : null
  const status = statusBody && statusBody.status
  check('库状态路由返回基础/用户/有效库版本详情',
    statusResponse && statusResponse.status === 200
      && status && status.base.version === '1.0.0'
      && status.base.gitHead === 'base-host-test'
      && status.base.effectCount === 1
      && status.user.effectCount === 2
      && status.effective.baseEffects === 1
      && status.effective.userEffects === 2
      && status.githubTokenStoreAvailable === true
      && status.pluginVersion === PACKAGE_VERSION)

  const mascotRoute = routes.find((item) => item.path === '/ppt-workbench/mascot/dsh')
  const mascotResponse = mascotRoute
    ? await mascotRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/mascot/dsh' })
    : null
  check('小鲸娘形象可从已安装 widget 读取',
    Boolean(mascotResponse && mascotResponse.status === 200
      && mascotResponse.headers.get('content-type') === 'image/png'
      && (await mascotResponse.text()) === 'fake-dsh-mascot'))

  const tokenRoute = routes.find((item) => item.path === '/ppt-workbench/github-token')
  const tokenSave = await callHandler(tokenRoute, { token: 'ghp_TestHostToken_1234567890' })
  const tokenSaveBody = JSON.parse(tokenSave.text || '{}')
  check('GitHub token 可写入 DSH 凭据存储且不回显',
    tokenSave.status === 200 && tokenSaveBody.ok === true
      && tokenSaveBody.token && tokenSaveBody.token.stored === true
      && tokenSaveBody.token.source === 'store'
      && tokenSaveBody.token.configured === true
      && !tokenSave.text.includes('ghp_TestHostToken_1234567890'))
  const tokenClear = await callHandler(tokenRoute, { clear: true })
  const tokenClearBody = JSON.parse(tokenClear.text || '{}')
  check('GitHub token 可从凭据存储清除',
    tokenClear.status === 200 && tokenClearBody.ok === true
      && tokenClearBody.token && tokenClearBody.token.stored === false)

  const stagedSource = path.join(workspace, 'staged-host-effect')
  writeJson(path.join(stagedSource, 'spec.json'), {
    id: 'staged-host-old',
    slug: 'staged-host-old',
    name: '旧名称',
    pages: 1,
  })
  writeFile(path.join(stagedSource, 'recipe.md'), '# staged host recipe\n')
  writeFile(path.join(stagedSource, 'preview', 'p01.jpg'), 'host-preview-1')
  writeFile(path.join(stagedSource, 'preview', 'p02.jpg'), 'host-preview-2')
  const publishRoute = routes.find((item) => item.path === '/ppt-workbench/user-effect/publish')
  check('存在用户效果发布路由', Boolean(publishRoute))
  const invalidationsBeforePublish = invalidations.length
  const publishResponse = await callHandler(publishRoute, {
    sourceDir: stagedSource,
    name: 'Host 发布效果',
    summary: '通过 Host 发布路由加入',
  })
  const publishBody = JSON.parse(publishResponse.text || '{}')
  check('Host 路由发布成功', publishResponse.status === 200 && publishBody.ok === true
    && /^效果U-[0-9A-F]{8}$/.test(publishBody.result && publishBody.result.effectId),
  String(publishBody.error || publishResponse.status))
  const publishEffect = publishBody.result && publishBody.result.effect
  const userCatalogAfterPublish = JSON.parse(fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8'))
  check('用户库记录 Host 发布的效果',
    Boolean(publishEffect)
    && userCatalogAfterPublish.effects.some((effect) => effect.id === publishEffect.id)
    && fs.existsSync(path.join(userRoot, publishBody.result.effectDir, 'spec.json')))
  const skill3 = provider ? await provider.get({ name: 'ppt-effects' }) : null
  check('发布后 skill 可见新用户效果', Boolean(skill3 && publishEffect && skill3.content.includes(publishEffect.id)))
  check('发布触发 skill 缓存失效', invalidations.length > invalidationsBeforePublish)
  const publishedPreviewDir = publishEffect
    ? path.join(workspace, 'free', 'previews', publishBody.result.effectDir)
    : ''
  check('Host 路由发布把预览同步到工作台',
    Boolean(publishEffect && publishEffect.status.workbench === 'ready')
    && fs.existsSync(path.join(publishedPreviewDir, 'p01.jpg'))
    && fs.existsSync(path.join(publishedPreviewDir, 'p02.jpg')))
  const publishTool = tools.find((definition) => definition.name === 'publish_user_effect')
  check('publish_user_effect 工具支持 baseEffectId',
    Boolean(publishTool && publishTool.parameters && publishTool.parameters.properties
      && publishTool.parameters.properties.baseEffectId))
  const toolResult = publishTool
    ? await publishTool.execute({
      sourceDir: stagedSource,
      name: '工具发布效果',
      summary: '通过 publish_user_effect 工具加入',
    })
    : null
  check('publish_user_effect 工具可发布',
    Boolean(toolResult && toolResult.ok === true && toolResult.workbenchReady === true
      && /^效果U-[0-9A-F]{8}$/.test(toolResult.effectId || '')))
  const updateToolResult = publishTool && toolResult
    ? await publishTool.execute({
      sourceDir: stagedSource,
      name: '工具更新效果',
      summary: '通过 publish_user_effect 更新',
      effectId: toolResult.effectId,
    })
    : null
  check('publish_user_effect 工具可更新用户效果',
    Boolean(updateToolResult && updateToolResult.ok === true
      && updateToolResult.effectId === toolResult.effectId))
  const deleteTool = tools.find((definition) => definition.name === 'delete_user_effect')
  const deleteToolResult = deleteTool && updateToolResult
    ? await deleteTool.execute({ effectId: toolResult.effectId })
    : null
  check('delete_user_effect 工具可删除用户效果',
    Boolean(deleteToolResult && deleteToolResult.ok === true))
  const skillAfterDelete = provider ? await provider.get({ name: 'ppt-effects' }) : null
  check('删除后 skill 不再列出该效果',
    Boolean(skillAfterDelete && toolResult && !skillAfterDelete.content.includes(toolResult.effectId)))
  const draftDir = path.join(workspace, 'free', 'authoring', 'host-draft')
  writeJson(path.join(draftDir, 'spec.json'), {
    name: 'Host 草稿',
    summary: 'Host 草稿列表',
    group: 'motion',
    kind: 'page',
  })
  writeFile(path.join(draftDir, 'recipe.md'), '# host draft\n')
  writeFile(path.join(draftDir, 'preview', 'p01.jpg'), 'host draft preview\n')
  const draftsRoute = routes.find((item) => item.path === '/ppt-workbench/authoring/drafts')
  const draftsResponse = draftsRoute
    ? await draftsRoute.resource({ url: 'http://127.0.0.1/ppt-workbench/authoring/drafts' })
    : null
  const draftsBody = draftsResponse ? await draftsResponse.json() : null
  const hostDraft = draftsBody && Array.isArray(draftsBody.drafts)
    ? draftsBody.drafts.find((draft) => draft.folder === 'host-draft')
    : null
  check('Host 草稿路由可列出工作区作者草稿',
    Boolean(hostDraft && hostDraft.name === 'Host 草稿'
      && hostDraft.previewCount === 1
      && hostDraft.publishable === true))

  const visibilityRoute = routes.find((item) => item.path === '/ppt-workbench/base-effect/visibility')
  const hiddenResponse = await callHandler(visibilityRoute, { effectId: '效果1', hidden: true })
  const hiddenBody = JSON.parse(hiddenResponse.text || '{}')
  const userCatalogAfterHide = JSON.parse(fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8'))
  check('Host 路由可隐藏基础效果', hiddenResponse.status === 200
    && hiddenBody.ok === true && hiddenBody.result && hiddenBody.result.hidden === true
    && userCatalogAfterHide.baseDeletions.includes('效果1')
    && fs.existsSync(path.join(baseRoot, 'effects', '001_base', 'recipe.md')))
  const restoreResponse = await callHandler(visibilityRoute, { effectId: '效果1', hidden: false })
  const restoreBody = JSON.parse(restoreResponse.text || '{}')
  check('Host 路由可恢复基础效果', restoreResponse.status === 200
    && restoreBody.ok === true && restoreBody.result && restoreBody.result.hidden === false)
} finally {
  for (const disposer of disposers.reverse()) {
    try { disposer() } catch (_error) { /* ignore */ }
  }
  if (previousUserProfile === undefined) delete process.env.USERPROFILE
  else process.env.USERPROFILE = previousUserProfile
  if (previousHome === undefined) delete process.env.HOME
  else process.env.HOME = previousHome
  removeTree(tmp)
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
