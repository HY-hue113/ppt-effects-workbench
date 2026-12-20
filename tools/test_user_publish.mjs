// 用户效果发布服务测试：稳定 ID、独立用户库、有效库重建、失败回滚。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { isEffectiveLibrary } from '../lib/library-overlay.js'
import {
  deleteUserEffect,
  hideBaseEffect,
  publishUserEffect,
  restoreBaseEffect,
  updateUserEffect,
  USER_EFFECT_ID_PREFIX,
} from '../lib/user-publish.js'
import { createEffectsSkillProvider } from '../lib/effects-skill.js'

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

function baseCatalog() {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    previewRoot: 'free/previews',
    library: { version: '1.0.0', gitHead: 'publish-test' },
    effects: [{
      id: '效果1', name: '基础效果', group: 'motion', kind: 'page', summary: '基础说明',
      frames: 1, shotDir: 'effects/001_base',
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      skill: { spec: 'effects/001_base/spec.json', recipe: 'effects/001_base/recipe.md' },
    }],
  }
}

function stagedEffect() {
  return {
    id: 'staged-old',
    slug: 'staged-old',
    name: '旧名称',
    pages: 1,
  }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-user-publish-'))
try {
  const baseRoot = path.join(tmp, 'base')
  const userRoot = path.join(tmp, 'user')
  const effectiveRoot = path.join(tmp, 'effective')
  const workspaceRoot = path.join(tmp, 'workspace')
  const sourceDir = path.join(workspaceRoot, 'staged-new-effect')
  writeFile(path.join(baseRoot, 'SKILL.md'), '# 基础技能\n')
  writeFile(path.join(baseRoot, 'index.md'), '# 基础目录\n')
  writeJson(path.join(baseRoot, 'effect-catalog.json'), baseCatalog())
  writeFile(path.join(baseRoot, 'effects', '001_base', 'spec.json'), '{"name":"base"}\n')
  writeFile(path.join(baseRoot, 'effects', '001_base', 'recipe.md'), '# base recipe\n')
  const baseCore = fs.readFileSync(path.join(baseRoot, 'effects', '001_base', 'spec.json'), 'utf8')

  writeJson(path.join(sourceDir, 'spec.json'), stagedEffect())
  writeFile(path.join(sourceDir, 'recipe.md'), '# staged recipe\n')
  writeFile(path.join(sourceDir, 'reference', 'demo.pptx'), 'not a real pptx\n')

  const first = publishUserEffect({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    sourceDir,
    name: '用户发布测试',
    summary: '通过发布服务加入的效果',
  })
  check('生成稳定用户 ID', new RegExp('^' + USER_EFFECT_ID_PREFIX + '[0-9A-F]{8}$').test(first.effectId), first.effectId)
  const folderName = 'U-' + first.effectId.slice(USER_EFFECT_ID_PREFIX.length)
  const effectDir = 'effects/' + folderName
  const publishedSpec = JSON.parse(fs.readFileSync(path.join(userRoot, effectDir, 'spec.json'), 'utf8'))
  check('用户库写入效果文件并回写 spec', first.effectDir === effectDir
    && publishedSpec.id === first.effectId
    && publishedSpec.slug === folderName
    && publishedSpec.name === '用户发布测试'
    && fs.existsSync(path.join(userRoot, effectDir, 'recipe.md')))
  const userCatalog = JSON.parse(fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8'))
  const userEntry = userCatalog.effects.find((effect) => effect.id === first.effectId)
  check('用户目录记录新效果', Boolean(userEntry) && userEntry.skill.spec === effectDir + '/spec.json'
    && userEntry.status.workbench === 'pending' && userEntry.effectDir === effectDir
    && userEntry.sourceDraft === 'staged-new-effect')
  check('基础库未被修改', first.backupCatalog === null
    && fs.readFileSync(path.join(baseRoot, 'effects', '001_base', 'spec.json'), 'utf8') === baseCore)
  check('有效库包含基础 + 用户效果', isEffectiveLibrary(effectiveRoot)
    && JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8')).effects.length === 2)
  const provider = createEffectsSkillProvider(() => effectiveRoot)
  const skill = await provider.get({ name: 'ppt-effects' })
  check('skill 可读取新用户效果', skill && skill.content.includes(first.effectId) && skill.content.includes('用户发布测试'))

  const second = publishUserEffect({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    sourceDir,
    name: '用户发布测试二',
    summary: '第二个发布',
  })
  const backupText = fs.readFileSync(second.backupCatalog, 'utf8')
  check('第二次发布备份旧用户目录', Boolean(second.backupCatalog) && backupText.includes(first.effectId))
  check('两次发布的 ID 不同', second.effectId !== first.effectId)
  const skill2 = await provider.get({ name: 'ppt-effects' })
  check('skill 同时可见两个用户效果', skill2.content.includes(first.effectId) && skill2.content.includes(second.effectId))

  const previewSource = path.join(workspaceRoot, 'staged-preview-effect')
  writeJson(path.join(previewSource, 'spec.json'), { ...stagedEffect(), name: '带预览效果' })
  writeFile(path.join(previewSource, 'recipe.md'), '# preview recipe\n')
  writeFile(path.join(previewSource, 'preview', 'p01.jpg'), 'jpeg-1')
  writeFile(path.join(previewSource, 'preview', 'p02.jpg'), 'jpeg-2')
  const withPreview = publishUserEffect({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    sourceDir: previewSource,
    name: '带预览效果',
    summary: '包含预览帧的用户效果',
  })
  const previewEntry = withPreview.effect
  check('有预览帧时 workbench=ready', previewEntry.status.workbench === 'ready'
    && previewEntry.frames === 2
    && previewEntry.shotDir === withPreview.effectDir)
  check('预览帧进入用户库', fs.existsSync(path.join(userRoot, withPreview.effectDir, 'preview', 'p01.jpg'))
    && fs.existsSync(path.join(userRoot, withPreview.effectDir, 'preview', 'p02.jpg')))
  const workspacePreviewDir = path.join(workspaceRoot, 'free', 'previews', withPreview.effectDir)
  check('预览帧进入工作台预览包', fs.existsSync(path.join(workspacePreviewDir, 'p01.jpg'))
    && fs.existsSync(path.join(workspacePreviewDir, 'p02.jpg')))
  check('发布结果返回预览信息', Boolean(withPreview.preview)
    && withPreview.preview.frames === 2
    && withPreview.preview.previewTarget === workspacePreviewDir)

  const updateSource = path.join(workspaceRoot, 'staged-preview-update')
  writeJson(path.join(updateSource, 'spec.json'), { ...stagedEffect(), name: '更新前名称' })
  writeFile(path.join(updateSource, 'recipe.md'), '# updated recipe\n')
  writeFile(path.join(updateSource, 'preview', 'p01.jpg'), 'updated-jpeg-1')
  const updated = updateUserEffect({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    sourceDir: updateSource,
    effectId: withPreview.effectId,
    name: '更新后的带预览效果',
    summary: '更新后的说明',
  })
  check('更新保留用户效果 ID', updated.effectId === withPreview.effectId
    && updated.effect.name === '更新后的带预览效果'
    && updated.effect.sourceDraft === 'staged-preview-update'
    && JSON.parse(fs.readFileSync(path.join(userRoot, updated.effectDir, 'spec.json'), 'utf8')).name === '更新后的带预览效果')
  check('更新替换预览帧并备份旧内容', updated.effect.frames === 1
    && fs.existsSync(path.join(workspacePreviewDir, 'p01.jpg'))
    && !fs.existsSync(path.join(workspacePreviewDir, 'p02.jpg'))
    && fs.existsSync(path.join(updated.backupPreviewDir, 'p01.jpg'))
    && fs.existsSync(path.join(updated.backupPreviewDir, 'p02.jpg'))
    && fs.existsSync(path.join(updated.backupEffectDir, 'spec.json')))
  check('更新后 skill 读取新名称', (await provider.get({ name: 'ppt-effects' })).content.includes('更新后的带预览效果'))
  const deleted = deleteUserEffect({
    baseRoot,
    userRoot,
    effectiveRoot,
    workspaceRoot,
    effectId: withPreview.effectId,
  })
  const catalogAfterDelete = JSON.parse(fs.readFileSync(path.join(userRoot, 'effect-catalog.json'), 'utf8'))
  check('删除用户效果并保留备份', deleted.deleted === true
    && !catalogAfterDelete.effects.some((effect) => effect.id === withPreview.effectId)
    && !fs.existsSync(path.join(userRoot, updated.effectDir))
    && !fs.existsSync(workspacePreviewDir)
    && fs.existsSync(path.join(deleted.backupEffectDir, 'spec.json')))
  check('删除后 skill 不再列出该效果', !(await provider.get({ name: 'ppt-effects' })).content.includes(withPreview.effectId))

  const overrideUserRoot = path.join(tmp, 'override-user')
  const overrideEffectiveRoot = path.join(tmp, 'override-effective')
  const override = publishUserEffect({
    baseRoot,
    userRoot: overrideUserRoot,
    effectiveRoot: overrideEffectiveRoot,
    workspaceRoot,
    sourceDir,
    name: '覆盖基础效果',
    summary: '用用户库覆盖基础效果',
    baseEffectId: '效果1',
  })
  const overrideEffective = JSON.parse(fs.readFileSync(
    path.join(overrideEffectiveRoot, 'effect-catalog.json'), 'utf8'))
  check('发布基础覆盖：保留基础 ID 并标记覆盖',
    override.effectId === '效果1'
      && override.effect.baseOverride === true
      && overrideEffective.effects.length === 1
      && overrideEffective.effects[0].id === '效果1'
      && overrideEffective.effects[0].name === '覆盖基础效果'
      && overrideEffective.effects[0].layer === 'user'
      && overrideEffective.effects[0].baseOverride === true)
  check('发布基础覆盖：spec 记录覆盖来源', JSON.parse(fs.readFileSync(
    path.join(overrideUserRoot, override.effectDir, 'spec.json'), 'utf8')).baseOverrideOf === '效果1')
  let duplicateOverrideError = ''
  try {
    publishUserEffect({
      baseRoot,
      userRoot: overrideUserRoot,
      effectiveRoot: overrideEffectiveRoot,
      workspaceRoot,
      sourceDir,
      name: '再次覆盖',
      summary: '应拒绝',
      baseEffectId: '效果1',
    })
  } catch (error) {
    duplicateOverrideError = String(error.message || error)
  }
  check('重复覆盖基础效果被拒绝', duplicateOverrideError.includes('已有用户覆盖'), duplicateOverrideError)

  const overrideUpdated = updateUserEffect({
    baseRoot,
    userRoot: overrideUserRoot,
    effectiveRoot: overrideEffectiveRoot,
    workspaceRoot,
    sourceDir: updateSource,
    effectId: '效果1',
    name: '更新后的基础覆盖',
    summary: '更新覆盖条目',
  })
  check('更新基础覆盖保留覆盖标记与 ID',
    overrideUpdated.effectId === '效果1'
      && overrideUpdated.effect.baseOverride === true
      && overrideUpdated.effect.name === '更新后的基础覆盖'
      && JSON.parse(fs.readFileSync(
        path.join(overrideUserRoot, overrideUpdated.effectDir, 'spec.json'), 'utf8'
      )).baseOverrideOf === '效果1')

  const overrideDeleted = deleteUserEffect({
    baseRoot,
    userRoot: overrideUserRoot,
    effectiveRoot: overrideEffectiveRoot,
    workspaceRoot,
    effectId: '效果1',
  })
  const effectiveAfterOverrideDelete = JSON.parse(fs.readFileSync(
    path.join(overrideEffectiveRoot, 'effect-catalog.json'), 'utf8'))
  check('删除覆盖后基础效果重新出现',
    overrideDeleted.deleted === true
      && effectiveAfterOverrideDelete.effects.length === 1
      && effectiveAfterOverrideDelete.effects[0].id === '效果1'
      && effectiveAfterOverrideDelete.effects[0].baseOverride !== true)

  const hidden = hideBaseEffect({
    baseRoot,
    userRoot: overrideUserRoot,
    effectiveRoot: overrideEffectiveRoot,
    workspaceRoot,
    effectId: '效果1',
  })
  const effectiveAfterHide = JSON.parse(fs.readFileSync(
    path.join(overrideEffectiveRoot, 'effect-catalog.json'), 'utf8'))
  check('隐藏基础效果不删除基础文件', hidden.hidden === true
    && effectiveAfterHide.effects.length === 0
    && fs.existsSync(path.join(baseRoot, 'effects', '001_base', 'recipe.md')))
  const restored = restoreBaseEffect({
    baseRoot,
    userRoot: overrideUserRoot,
    effectiveRoot: overrideEffectiveRoot,
    workspaceRoot,
    effectId: '效果1',
  })
  const effectiveAfterRestore = JSON.parse(fs.readFileSync(
    path.join(overrideEffectiveRoot, 'effect-catalog.json'), 'utf8'))
  check('恢复隐藏的基础效果', restored.hidden === false
    && effectiveAfterRestore.effects.length === 1
    && effectiveAfterRestore.effects[0].id === '效果1')

  const duplicateUserRoot = path.join(tmp, 'duplicate-user')
  const duplicateEffective = path.join(tmp, 'duplicate-effective')
  writeJson(path.join(duplicateUserRoot, 'effect-catalog.json'), {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: baseCatalog().effects,
  })
  const beforeDuplicate = fs.readFileSync(path.join(duplicateUserRoot, 'effect-catalog.json'), 'utf8')
  let duplicateError = ''
  try {
    publishUserEffect({
      baseRoot,
      userRoot: duplicateUserRoot,
      effectiveRoot: duplicateEffective,
      workspaceRoot,
      sourceDir,
      name: '应回滚',
      summary: '应回滚',
    })
  } catch (error) {
    duplicateError = String(error.message || error)
  }
  const afterDuplicate = fs.readFileSync(path.join(duplicateUserRoot, 'effect-catalog.json'), 'utf8')
  check('发布失败时回滚用户目录', duplicateError.includes('重复') && beforeDuplicate === afterDuplicate, duplicateError)
  const duplicateEffectsDir = path.join(duplicateUserRoot, 'effects')
  const leftoverEffects = fs.existsSync(duplicateEffectsDir) ? fs.readdirSync(duplicateEffectsDir) : []
  check('发布失败时不留新效果目录', leftoverEffects.length === 0, leftoverEffects.join(','))

  let missingRecipe = ''
  const missingSource = path.join(tmp, 'workspace', 'missing-recipe')
  writeJson(path.join(missingSource, 'spec.json'), stagedEffect())
  try {
    publishUserEffect({
      baseRoot,
      userRoot,
      effectiveRoot,
      sourceDir: missingSource,
      name: '缺 recipe',
      summary: '缺 recipe',
    })
  } catch (error) {
    missingRecipe = String(error.message || error)
  }
  check('缺少 recipe.md 时拒绝', missingRecipe.includes('recipe.md'), missingRecipe)
} finally {
  removeTree(tmp)
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
