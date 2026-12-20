/**
 * 运行时暴露 ppt-effects-author skill。
 *
 * 技能内容随插件分发，资源根指向插件根；工作区/基础库路径在读取时注入。
 * 与 ppt-effects skill 相同：不依赖 ~/.dsh/skills 目录或 Junction。
 */
import fs from 'node:fs'
import path from 'node:path'

export const AUTHORING_SKILL_PROVIDER = 'ppt-effects-workbench-author'
export const AUTHORING_SKILL_NAME = 'ppt-effects-author'
const AUTHORING_SKILL_RANK = 250
const AUTHORING_SKILL_DESCRIPTION = '把用户提供的模板或效果整理为可复用效果模块：在工作区生成 spec/recipe 与预览，用户确认后新增/更新/删除用户效果；不用于直接制作普通 PPT。'
const AUTHORING_SKILL_WHEN_TO_USE = '用户说“学习这个模板 / 把这个效果加入效果库 / 把这份 PPT 沉淀成可复用效果 / 作者入库”时使用。'

const BUNDLED_SKILL_FILE = path.join(import.meta.dirname, '..', 'docs', 'skills', 'ppt-effects-author.md')

function loadContent(options) {
  try {
    let text = fs.readFileSync(BUNDLED_SKILL_FILE, 'utf8').replace(/^\uFEFF/, '')
    const workspaceRoot = String((options && options.getWorkspaceRoot && options.getWorkspaceRoot()) || '').trim()
    const baseLibraryRoot = String((options && options.getBaseRoot && options.getBaseRoot()) || '').trim()
    const pluginRoot = path.resolve(import.meta.dirname, '..')
    text = text
      .replaceAll('{{workspaceRoot}}', workspaceRoot || '（当前工作台未配置工作区）')
      .replaceAll('{{baseLibraryRoot}}', baseLibraryRoot || '（当前未配置效果库）')
      .replaceAll('{{pluginRoot}}', pluginRoot)
    return { file: BUNDLED_SKILL_FILE, content: text }
  } catch (_error) {
    return null
  }
}

function summary(file, pluginRoot) {
  return {
    path: file,
    name: AUTHORING_SKILL_NAME,
    description: AUTHORING_SKILL_DESCRIPTION,
    whenToUse: AUTHORING_SKILL_WHEN_TO_USE,
    invocation: { modelInvocable: true, userInvocable: true },
    source: 'runtime',
    provider: AUTHORING_SKILL_PROVIDER,
    resourceBase: { kind: 'directory', path: pluginRoot },
  }
}

export function createAuthoringSkillProvider(options) {
  const pluginRoot = path.resolve(import.meta.dirname, '..')
  return {
    name: AUTHORING_SKILL_PROVIDER,
    async list() {
      const skill = loadContent(options)
      if (!skill) return []
      return [{
        ...summary(skill.file, pluginRoot),
        rank: AUTHORING_SKILL_RANK,
        locator: skill.file,
      }]
    },
    async get(candidate) {
      if (candidate && candidate.name && candidate.name !== AUTHORING_SKILL_NAME) return undefined
      const skill = loadContent(options)
      if (!skill) return undefined
      return {
        ...summary(skill.file, pluginRoot),
        content: skill.content,
      }
    },
  }
}

export function registerAuthoringSkillProvider(ctx, options) {
  const skills = ctx && ctx.skills
  if (!skills || typeof skills.registerProvider !== 'function') {
    return { dispose() {}, invalidate() {}, available: false }
  }
  let control = null
  const dispose = skills.registerProvider((providerControl) => {
    control = providerControl
    return createAuthoringSkillProvider(options)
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
