// 原库/基础快照只读对比与显式同步测试：只在临时夹具里写入。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { compareSourceSnapshot } from './source-snapshot-diff.mjs'
import { buildEffectiveLibrary } from '../lib/library-overlay.js'
import { applySourceSync, planSourceSync } from '../lib/source-sync.js'

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}
function write(root, relative, text) {
  const file = path.join(root, ...relative.split('/'))
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text, 'utf8')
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

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-source-diff-'))
try {
  const source = path.join(tmp, 'source')
  const base = path.join(tmp, 'base')
  write(source, 'SKILL.md', 'same\n')
  write(base, 'SKILL.md', 'same\n')
  write(source, 'effects/a/spec.json', 'changed\n')
  write(base, 'effects/a/spec.json', 'old\n')
  write(source, 'effects/b/new.txt', 'new\n')
  write(base, 'effects/c/old.txt', 'old base\n')
  write(source, '.git/HEAD', 'ignored\n')
  write(source, '_backups/old.txt', 'ignored\n')
  write(source, 'tools/tool.py', 'same tool\n')
  write(base, 'tools/tool.py', 'same tool\n')

  const result = compareSourceSnapshot({ sourceRoot: source, baseRoot: base })
  check('对比返回新增/移除/变更',
    result.added.includes('effects/b/new.txt')
      && result.removed.includes('effects/c/old.txt')
      && result.changed.includes('effects/a/spec.json')
      && !result.identical)
  check('对比忽略 .git 与 _backups',
    !result.added.includes('.git/HEAD') && !result.added.includes('_backups/old.txt')
      && result.sourceFiles === 4 && result.baseFiles === 4)

  write(source, 'effects/c/old.txt', 'old base\n')
  fs.rmSync(path.join(source, 'effects', 'b', 'new.txt'))
  write(source, 'effects/a/spec.json', 'old\n')
  const identical = compareSourceSnapshot({ sourceRoot: source, baseRoot: base })
  check('内容一致时报告 identical',
    identical.identical === true && identical.added.length === 0
      && identical.removed.length === 0 && identical.changed.length === 0)

  const syncRoot = path.join(tmp, 'source-sync')
  const sourceRoot = path.join(syncRoot, 'source')
  const baseRoot = path.join(syncRoot, 'base')
  const userRoot = path.join(syncRoot, 'user')
  const effectiveRoot = path.join(syncRoot, 'effective')
  const workspaceRoot = path.join(syncRoot, 'workspace')
  const catalog = (version, gitHead, effect) => JSON.stringify({
    catalogVersion: 1,
    generatedAt: '2026-12-21T00:00:00+08:00',
    previewRoot: 'free/previews',
    library: { version, gitHead },
    effects: [effect],
  }, null, 2) + '\n'
  const effect = (name, folder, frames = 1, versions = null) => ({
    id: '效果1', name, group: 'motion', kind: 'page', summary: name, frames,
    shotDir: 'effects/' + folder,
    status: { library: 'ready', skill: 'ready', workbench: 'ready' },
    skill: { spec: 'effects/' + folder + '/spec.json', recipe: 'effects/' + folder + '/recipe.md' },
    ...(versions ? { versions } : {}),
  })
  write(sourceRoot, 'effect-catalog.json', catalog('1.1.0', 'source-new', effect('源库新版', '001_source', 1, [
    { label: '第二版', dir: 'effects/001_source/v2', frames: 1 },
  ])))
  write(sourceRoot, 'SKILL.md', '# source skill\n')
  write(sourceRoot, 'index.md', '# source index\n')
  write(sourceRoot, 'effects/001_source/spec.json', '{"name":"源库新版"}\n')
  write(sourceRoot, 'effects/001_source/recipe.md', '# source recipe\n')
  write(baseRoot, 'effect-catalog.json', catalog('1.0.0', 'base-old', effect('基础旧版', '001_base')))
  write(baseRoot, 'SKILL.md', '# base skill old\n')
  write(baseRoot, 'index.md', '# base index old\n')
  write(baseRoot, 'effects/001_base/spec.json', '{"name":"基础旧版"}\n')
  write(baseRoot, 'effects/001_base/recipe.md', '# base recipe\n')
  write(userRoot, 'effect-catalog.json', JSON.stringify({ catalogVersion: 1, effects: [] }, null, 2) + '\n')
  write(workspaceRoot, 'free/previews/effects/001_source/p01.jpg', 'SOURCE-MAIN\n')
  write(workspaceRoot, 'free/previews/effects/001_source/v2/p01.jpg', 'SOURCE-V2\n')
  write(workspaceRoot, 'free/previews/effects/001_base/p01.jpg', 'BASE-OLD\n')
  buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot })
  const syncOptions = { sourceRoot, baseRoot, userRoot, effectiveRoot, workspaceRoot }
  const plan = await planSourceSync(syncOptions)
  check('原库同步计划识别文件/预览/版本',
    plan.diff.changed >= 1 && plan.readyEffects === 1 && plan.versionedPreviews === 1
      && plan.previewFiles === 3 && plan.canApply === true)
  fs.renameSync(path.join(workspaceRoot, 'free/previews/effects/001_source/v2/p01.jpg'),
    path.join(workspaceRoot, 'free/previews/effects/001_source/v2/p01.jpg.missing'))
  let missingError = ''
  try {
    await planSourceSync(syncOptions)
  } catch (error) {
    missingError = error && error.message ? error.message : String(error)
  }
  fs.renameSync(path.join(workspaceRoot, 'free/previews/effects/001_source/v2/p01.jpg.missing'),
    path.join(workspaceRoot, 'free/previews/effects/001_source/v2/p01.jpg'))
  check('原库同步计划拒绝缺失预览帧', missingError.includes('原库预览缺少'))
  const applied = await applySourceSync(syncOptions)
  const nextCatalog = JSON.parse(fs.readFileSync(path.join(baseRoot, 'effect-catalog.json'), 'utf8'))
  check('原库同步通过套件引擎写回基础库',
    applied.applied === true && applied.sourceSync === true
      && nextCatalog.library.version === '1.1.0'
      && fs.readFileSync(path.join(baseRoot, 'SKILL.md'), 'utf8').includes('source skill')
      && fs.readFileSync(path.join(workspaceRoot, 'free/previews/effects/001_source/p01.jpg'), 'utf8').trim() === 'SOURCE-MAIN'
      && fs.existsSync(applied.backupBase || ''),
    JSON.stringify({
      applied: applied.applied, sourceSync: applied.sourceSync, version: nextCatalog.library.version,
      skill: fs.readFileSync(path.join(baseRoot, 'SKILL.md'), 'utf8'),
      preview: fs.readFileSync(path.join(workspaceRoot, 'free/previews/effects/001_source/p01.jpg'), 'utf8'),
      backup: applied.backupBase || '',
    }))
} finally {
  removeTree(tmp)
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
