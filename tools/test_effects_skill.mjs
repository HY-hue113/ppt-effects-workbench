// 验证工作台 Host 注册的 ppt-effects 运行时 skill 读取与失效行为。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {
  EFFECTS_SKILL_NAME,
  EFFECTS_SKILL_PROVIDER,
  createEffectsSkillProvider,
  registerEffectsSkillProvider,
} from '../lib/effects-skill.js'

const HOME = os.homedir()
let libraryRoot = process.env.PPT_EFFECTS_LIB || ''
if (!libraryRoot) {
  try {
    const cfg = JSON.parse(fs.readFileSync(path.join(HOME, '.dsh', 'ppt-effects-workbench.json'), 'utf8'))
    libraryRoot = cfg.libraryRoot || ''
  } catch (_error) { /* first run */ }
}
libraryRoot = libraryRoot || path.join(HOME, 'DSH效果库', 'ppt-effects')
const skillFile = path.join(libraryRoot, 'SKILL.md')
if (!fs.existsSync(skillFile)) {
  throw new Error('找不到效果库 SKILL.md：' + skillFile)
}
const expectedContent = fs.readFileSync(skillFile, 'utf8').replace(/^\uFEFF/, '')

const provider = createEffectsSkillProvider(() => libraryRoot)
const candidates = await provider.list({})
assert.equal(candidates.length, 1, '应恰好暴露一个 ppt-effects skill')
const candidate = candidates[0]
assert.equal(candidate.name, EFFECTS_SKILL_NAME)
assert.equal(candidate.source, 'runtime')
assert.equal(candidate.provider, EFFECTS_SKILL_PROVIDER)
assert.equal(candidate.invocation.modelInvocable, true)
assert.equal(candidate.invocation.userInvocable, true)
assert.equal(candidate.rank, 250)
assert.equal(candidate.resourceBase.kind, 'directory')
assert.equal(path.resolve(candidate.resourceBase.path), path.resolve(libraryRoot))
assert.equal(candidate.path, skillFile)

const definition = await provider.get(candidate)
assert.equal(definition.name, EFFECTS_SKILL_NAME)
assert.equal(definition.content, expectedContent)
assert.equal(await provider.get({ name: 'another-skill' }), undefined)

let currentRoot = libraryRoot
const dynamicProvider = createEffectsSkillProvider(() => currentRoot)
assert.equal((await dynamicProvider.list({})).length, 1)
currentRoot = path.join(libraryRoot, '__missing_skill_for_test__')
assert.deepEqual(await dynamicProvider.list({}), [])
assert.equal(await dynamicProvider.get({ name: EFFECTS_SKILL_NAME }), undefined)

let providerFactory = null
let effectDisposer = null
let invalidated = 0
const fakeCtx = {
  skills: {
    registerProvider(factory) {
      providerFactory = factory
      return () => {}
    },
  },
  effect(callback) {
    effectDisposer = callback()
  },
}
const registration = registerEffectsSkillProvider(fakeCtx, () => libraryRoot)
assert.equal(typeof providerFactory, 'function', '必须向 DSH 注册 provider')
assert.equal(registration.available, true)
const registeredProvider = providerFactory({ invalidate() { invalidated += 1 } })
assert.equal(registeredProvider.name, EFFECTS_SKILL_PROVIDER)
registration.invalidate()
assert.equal(invalidated, 1, '库路径保存后必须触发 skill 缓存失效')
assert.equal(typeof effectDisposer, 'function', 'provider 必须随插件 fiber 回收')

const unavailable = registerEffectsSkillProvider({}, () => libraryRoot)
assert.equal(unavailable.available, false, 'DSH 无 skills 服务时插件必须可安全降级')
unavailable.invalidate()
unavailable.dispose()

console.log('PASS ppt-effects 运行时 skill：读取、资源根、缓存失效、回收')
