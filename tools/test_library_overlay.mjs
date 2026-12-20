// 库叠加层测试：基础库只读 + 用户库新增 → 有效库；不改当前效果库。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { buildEffectiveLibrary, isEffectiveLibrary } from '../lib/library-overlay.js'
import { readEffectCatalog, validateEffectCatalog } from '../lib/effect-catalog.js'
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

function baseCatalog() {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    previewRoot: 'free/previews',
    library: { version: '1.0.0', gitHead: 'base-test' },
    effects: [
      {
        id: '效果1',
        libraryId: '001',
        name: '基础效果',
        group: 'motion',
        kind: 'page',
        summary: '基础说明',
        frames: 2,
        shotDir: 'effects/001_base',
        status: { library: 'ready', skill: 'ready', workbench: 'ready' },
        skill: { spec: 'effects/001_base/spec.json', recipe: 'effects/001_base/recipe.md' },
      },
    ],
  }
}

function userCatalog() {
  return {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: [
      {
        id: '效果U-TEST',
        name: '用户测试效果',
        group: 'motion',
        kind: 'page',
        summary: '由用户库新增',
        frames: 1,
        shotDir: 'effects/U_test',
        status: { library: 'ready', skill: 'ready', workbench: 'pending' },
        skill: { spec: 'effects/U_test/spec.json', recipe: 'effects/U_test/recipe.md' },
      },
    ],
  }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-effects-overlay-'))
try {
  const baseRoot = path.join(tmp, 'base')
  const userRoot = path.join(tmp, 'user')
  const effectiveRoot = path.join(tmp, 'effective')

  const baseCatalogFile = path.join(baseRoot, 'effect-catalog.json')
  writeJson(baseCatalogFile, baseCatalog())
  fs.writeFileSync(baseCatalogFile, '\uFEFF' + fs.readFileSync(baseCatalogFile, 'utf8'), 'utf8')
  writeFile(path.join(baseRoot, 'SKILL.md'), '# 基础技能\n\n基础说明\n')
  writeFile(path.join(baseRoot, 'index.md'), '# 基础目录\n\n- 效果1\n')
  writeFile(path.join(baseRoot, 'tools', 'check.py'), 'BASE_TOOL = True\n')
  writeFile(path.join(baseRoot, 'effects', '001_base', 'spec.json'), '{"name":"base"}\n')
  writeFile(path.join(baseRoot, 'effects', '001_base', 'recipe.md'), '# base recipe\n')
  writeFile(path.join(baseRoot, '_backups', 'old.txt'), 'excluded\n')
  writeFile(path.join(baseRoot, '.git', 'HEAD'), 'ref: refs/heads/main\n')
  markReadOnly(baseRoot)

  writeJson(path.join(userRoot, 'effect-catalog.json'), userCatalog())
  writeFile(path.join(userRoot, 'effects', 'U_test', 'spec.json'), '{"name":"user"}\n')
  writeFile(path.join(userRoot, 'effects', 'U_test', 'recipe.md'), '# user recipe\n')
  writeFile(path.join(userRoot, 'SKILL.md'), '# 用户技能（不应采用）\n')
  writeFile(path.join(userRoot, 'index.md'), '# 用户目录（不应采用）\n')

  const summary = buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot })
  const effectiveCatalog = JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8'))
  check('有效库带构建标记', isEffectiveLibrary(effectiveRoot))
  check('合并效果数量正确', summary.totalEffects === 2 && effectiveCatalog.effects.length === 2,
    `base=${summary.baseEffects} user=${summary.userEffects} total=${summary.totalEffects}`)
  check('用户条目带 layer 标记', effectiveCatalog.effects.some((effect) => effect.id === '效果U-TEST' && effect.layer === 'user'))
  check('用户效果文件进入有效库', fs.existsSync(path.join(effectiveRoot, 'effects', 'U_test', 'recipe.md')))
  check('基础库文件进入有效库', fs.existsSync(path.join(effectiveRoot, 'tools', 'check.py')))
  check('备份目录未进入有效库', !fs.existsSync(path.join(effectiveRoot, '_backups')))
  check('git 元数据未进入有效库', !fs.existsSync(path.join(effectiveRoot, '.git')))
  check('用户 SKILL/index 未覆盖基础说明',
    fs.readFileSync(path.join(effectiveRoot, 'SKILL.md'), 'utf8').includes('# 基础技能')
    && fs.readFileSync(path.join(effectiveRoot, 'index.md'), 'utf8').includes('# 基础目录')
    && summary.warnings.some((warning) => warning.includes('SKILL.md')))
  check('用户效果已写入生成说明',
    fs.readFileSync(path.join(effectiveRoot, 'SKILL.md'), 'utf8').includes('效果U-TEST')
    && fs.readFileSync(path.join(effectiveRoot, 'index.md'), 'utf8').includes('用户测试效果'))
  const validation = validateEffectCatalog(effectiveCatalog)
  check('有效目录通过现有契约校验', validation.ok, validation.errors.join(';'))
  const read = await readEffectCatalog(effectiveRoot)
  check('工作台读取器可读有效目录', read.ok && read.catalog.effects.length === 2)
  const skillProvider = createEffectsSkillProvider(() => effectiveRoot)
  const skillList = await skillProvider.list()
  const skill = await skillProvider.get({ name: 'ppt-effects' })
  check('skill provider 可读有效库',
    skillList.length === 1
    && skillList[0].resourceBase.path === path.resolve(effectiveRoot)
    && skill
    && skill.content.includes('# 基础技能')
    && skill.content.includes('效果U-TEST'))
  check('有效库文件只读',
    (fs.statSync(path.join(effectiveRoot, 'SKILL.md')).mode & 0o222) === 0
    && (fs.statSync(path.join(effectiveRoot, 'effects', 'U_test', 'recipe.md')).mode & 0o222) === 0)
  check('基础库源文件未被修改', fs.readFileSync(path.join(baseRoot, 'tools', 'check.py'), 'utf8') === 'BASE_TOOL = True\n')

  const duplicateUser = path.join(tmp, 'duplicate-user')
  writeJson(path.join(duplicateUser, 'effect-catalog.json'), {
    ...userCatalog(),
    effects: [{ ...userCatalog().effects[0], id: '效果1' }],
  })
  let duplicateError = ''
  try {
    buildEffectiveLibrary({ baseRoot, userRoot: duplicateUser, effectiveRoot: path.join(tmp, 'effective-duplicate') })
  } catch (error) {
    duplicateError = String(error.message || error)
  }
  check('拒绝重复 ID', duplicateError.includes('ID 重复') || duplicateError.includes('ID'), duplicateError)

  const collisionUser = path.join(tmp, 'collision-user')
  writeJson(path.join(collisionUser, 'effect-catalog.json'), userCatalog())
  writeFile(path.join(collisionUser, 'tools', 'check.py'), 'USER_OVERRIDE = True\n')
  writeFile(path.join(collisionUser, 'effects', 'U_test', 'spec.json'), '{"name":"user"}\n')
  writeFile(path.join(collisionUser, 'effects', 'U_test', 'recipe.md'), '# user recipe\n')
  let collisionError = ''
  try {
    buildEffectiveLibrary({ baseRoot, userRoot: collisionUser, effectiveRoot: path.join(tmp, 'effective-collision') })
  } catch (error) {
    collisionError = String(error.message || error)
  }
  check('拒绝覆盖基础库文件', collisionError.includes('同名'), collisionError)

  const overrideUser = path.join(tmp, 'override-user')
  const overrideEffective = path.join(tmp, 'override-effective')
  writeJson(path.join(overrideUser, 'effect-catalog.json'), {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: [{
      id: '效果1',
      name: '覆盖后的基础效果',
      group: 'motion',
      kind: 'page',
      summary: '用户覆盖',
      frames: 1,
      shotDir: 'effects/U_override',
      baseOverride: true,
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      skill: { spec: 'effects/U_override/spec.json', recipe: 'effects/U_override/recipe.md' },
    }],
  })
  writeFile(path.join(overrideUser, 'effects', 'U_override', 'spec.json'), '{"name":"override"}\n')
  writeFile(path.join(overrideUser, 'effects', 'U_override', 'recipe.md'), '# override recipe\n')
  const overrideSummary = buildEffectiveLibrary({ baseRoot, userRoot: overrideUser, effectiveRoot: overrideEffective })
  const overrideCatalog = JSON.parse(fs.readFileSync(path.join(overrideEffective, 'effect-catalog.json'), 'utf8'))
  const overrideMarker = JSON.parse(fs.readFileSync(path.join(overrideEffective, 'effective-library.json'), 'utf8'))
  check('用户覆盖基础效果：目录只保留替换条目',
    overrideSummary.totalEffects === 1
      && overrideCatalog.effects.length === 1
      && overrideCatalog.effects[0].id === '效果1'
      && overrideCatalog.effects[0].name === '覆盖后的基础效果'
      && overrideCatalog.effects[0].layer === 'user'
      && overrideCatalog.effects[0].baseOverride === true
      && overrideCatalog.effects[0].libraryId === '001'
      && overrideMarker.baseOverrides === 1
      && overrideMarker.effectiveEffects === 1)
  check('用户覆盖基础效果：文件走用户目录且基础源文件未改',
    fs.existsSync(path.join(overrideEffective, 'effects', 'U_override', 'recipe.md'))
    && fs.existsSync(path.join(baseRoot, 'effects', '001_base', 'recipe.md')))

  const hiddenUser = path.join(tmp, 'hidden-user')
  const hiddenEffective = path.join(tmp, 'hidden-effective')
  writeJson(path.join(hiddenUser, 'effect-catalog.json'), {
    catalogVersion: 1,
    generatedAt: '2026-12-20T13:00:00+08:00',
    effects: [],
    baseDeletions: ['效果1'],
  })
  const hiddenSummary = buildEffectiveLibrary({ baseRoot, userRoot: hiddenUser, effectiveRoot: hiddenEffective })
  const hiddenCatalog = JSON.parse(fs.readFileSync(path.join(hiddenEffective, 'effect-catalog.json'), 'utf8'))
  const hiddenMarker = JSON.parse(fs.readFileSync(path.join(hiddenEffective, 'effective-library.json'), 'utf8'))
  check('用户隐藏基础效果：有效目录移除条目但基础文件未删',
    hiddenSummary.totalEffects === 0
      && hiddenCatalog.effects.length === 0
      && hiddenMarker.baseDeletions === 1
      && hiddenMarker.effectiveEffects === 0
      && hiddenCatalog.baseDeletionDisplayIds.includes('001')
      && fs.existsSync(path.join(baseRoot, 'effects', '001_base', 'recipe.md'))
      && fs.readFileSync(path.join(hiddenEffective, 'SKILL.md'), 'utf8').includes('用户隐藏的基础效果'))

  let unknownHiddenError = ''
  const unknownHiddenUser = path.join(tmp, 'unknown-hidden-user')
  writeJson(path.join(unknownHiddenUser, 'effect-catalog.json'), {
    catalogVersion: 1,
    effects: [],
    baseDeletions: ['不存在的基础效果'],
  })
  try {
    buildEffectiveLibrary({ baseRoot, userRoot: unknownHiddenUser, effectiveRoot: path.join(tmp, 'unknown-hidden-effective') })
  } catch (error) {
    unknownHiddenError = String(error.message || error)
  }
  check('隐藏不存在的基础效果会被拒绝', unknownHiddenError.includes('不存在的基础效果'), unknownHiddenError)

  let existsError = ''
  try {
    buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot })
  } catch (error) {
    existsError = String(error.message || error)
  }
  check('效果库已存在时需显式 replace', existsError.includes('replace'), existsError)

  const unmarked = path.join(tmp, 'unmarked-effective')
  fs.mkdirSync(unmarked, { recursive: true })
  writeFile(path.join(unmarked, 'keep.txt'), 'not generated by overlay\n')
  let unmarkedError = ''
  try {
    buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot: unmarked, replace: true })
  } catch (error) {
    unmarkedError = String(error.message || error)
  }
  check('replace 不覆盖普通目录', unmarkedError.includes('不是本构建器生成'), unmarkedError)

  writeJson(path.join(userRoot, 'effect-catalog.json'), {
    ...userCatalog(),
    effects: [
      ...userCatalog().effects,
      {
        ...userCatalog().effects[0],
        id: '效果U-TEST-2',
        name: '用户第二个效果',
        shotDir: 'effects/U_test2',
        skill: { spec: 'effects/U_test2/spec.json', recipe: 'effects/U_test2/recipe.md' },
      },
    ],
  })
  writeFile(path.join(userRoot, 'effects', 'U_test2', 'spec.json'), '{"name":"user2"}\n')
  writeFile(path.join(userRoot, 'effects', 'U_test2', 'recipe.md'), '# user recipe 2\n')
  const replaced = buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot, replace: true })
  check('replace 保留旧有效库备份', Boolean(replaced.backup && fs.existsSync(replaced.backup)))
  check('replace 后新内容生效',
    JSON.parse(fs.readFileSync(path.join(effectiveRoot, 'effect-catalog.json'), 'utf8')).effects.length === 3
    && fs.existsSync(path.join(effectiveRoot, 'effects', 'U_test2', 'recipe.md')))
} finally {
  removeTree(tmp)
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
