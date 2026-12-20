/**
 * 运行时暴露 ppt-effects skill。
 *
 * 不依赖 ~/.dsh/skills/ppt-effects 或目录 Junction：Host 直接从当前
 * libraryRoot 的 SKILL.md 读取指令，并把库目录作为 skill 的资源根。
 */
import fs from 'node:fs'
import path from 'node:path'

export const EFFECTS_SKILL_PROVIDER = 'ppt-effects-workbench'
export const EFFECTS_SKILL_NAME = 'ppt-effects'
const EFFECTS_SKILL_RANK = 250
const EFFECTS_SKILL_DESCRIPTION = '使用 PPT 效果库制作 PPT：选择动效或学术模板、读取配方和提示词，并配合 ppt-master 生成、预览和保存 PPTX。'
const EFFECTS_SKILL_WHEN_TO_USE = '用户说「PPT启动」「开始做 PPT」「做个 PPT」，或要求使用效果库、选择动效/学术模板、查询或检查效果库时使用。'

function skillFilePath(libraryRoot) {
  const root = String(libraryRoot || '').trim()
  return root ? path.join(root, 'SKILL.md') : ''
}

function readSkill(libraryRoot) {
  const file = skillFilePath(libraryRoot)
  if (!file) return null
  try {
    const stat = fs.statSync(file)
    if (!stat.isFile()) return null
    const content = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')
    if (!content.trim()) return null
    return { file, content }
  } catch (_error) {
    return null
  }
}

function skillSummary(libraryRoot, file) {
  return {
    path: file,
    name: EFFECTS_SKILL_NAME,
    description: EFFECTS_SKILL_DESCRIPTION,
    whenToUse: EFFECTS_SKILL_WHEN_TO_USE,
    invocation: { modelInvocable: true, userInvocable: true },
    source: 'runtime',
    provider: EFFECTS_SKILL_PROVIDER,
    resourceBase: { kind: 'directory', path: path.resolve(libraryRoot) },
  }
}

/**
 * 建立只读 skill provider。每次 list/get 都重新读取 SKILL.md，库换路径后
 * 由注册方调用 invalidate 刷新 skill 目录缓存。
 */
export function createEffectsSkillProvider(getLibraryRoot) {
  return {
    name: EFFECTS_SKILL_PROVIDER,
    async list() {
      const libraryRoot = String(getLibraryRoot() || '').trim()
      const skill = readSkill(libraryRoot)
      if (!skill) return []
      return [{
        ...skillSummary(libraryRoot, skill.file),
        rank: EFFECTS_SKILL_RANK,
        locator: skill.file,
      }]
    },
    async get(candidate) {
      if (candidate && candidate.name && candidate.name !== EFFECTS_SKILL_NAME) return undefined
      const libraryRoot = String(getLibraryRoot() || '').trim()
      const skill = readSkill(libraryRoot)
      if (!skill) return undefined
      return {
        ...skillSummary(libraryRoot, skill.file),
        content: skill.content,
      }
    },
  }
}

/**
 * 把 provider 注册到 DSH Host 的 skills 服务，并返回配置变更时可调用的
 * invalidate。provider 注册和效果随当前插件 fiber 一起回收。
 */
export function registerEffectsSkillProvider(ctx, getLibraryRoot) {
  const skills = ctx && ctx.skills
  if (!skills || typeof skills.registerProvider !== 'function') {
    return { dispose() {}, invalidate() {}, available: false }
  }
  let control = null
  const dispose = skills.registerProvider((providerControl) => {
    control = providerControl
    return createEffectsSkillProvider(getLibraryRoot)
  })
  if (typeof ctx.effect === 'function') ctx.effect(() => dispose)
  return {
    dispose,
    invalidate() {
      if (control && typeof control.invalidate === 'function') control.invalidate()
    },
    available: true,
  }
}
