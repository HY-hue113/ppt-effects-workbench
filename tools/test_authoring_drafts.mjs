// 作者草稿审核列表测试：扫描 free/authoring、预览帧校验、已入库映射。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { listAuthoringDrafts } from '../lib/authoring-drafts.js'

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

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-authoring-drafts-'))
try {
  const workspaceRoot = path.join(tmp, 'workspace')
  const userRoot = path.join(tmp, 'user')
  const draftA = path.join(workspaceRoot, 'free', 'authoring', 'draft-a')
  writeJson(path.join(draftA, 'spec.json'), {
    id: 'staged',
    name: '审核草稿 A',
    summary: '可入库',
    group: 'motion',
    kind: 'page',
    versions: [
      { label: 'A', previewDir: 'preview' },
      { label: 'B', previewDir: 'preview/versions/b' },
    ],
  })
  writeFile(path.join(draftA, 'recipe.md'), '# recipe a\n')
  writeFile(path.join(draftA, 'preview', 'p01.jpg'), 'jpg-1')
  writeFile(path.join(draftA, 'preview', 'p02.jpg'), 'jpg-2')
  writeJson(path.join(userRoot, 'effect-catalog.json'), {
    catalogVersion: 1,
    effects: [{
      id: '效果U-ABCDEF01',
      name: '审核草稿 A',
      group: 'motion',
      kind: 'page',
      summary: '可入库',
      status: { library: 'ready', skill: 'ready', workbench: 'ready' },
      frames: 2,
      shotDir: 'effects/U-ABCDEF01',
      sourceDraft: 'free\\authoring\\draft-a',
    }],
  })

  const draftB = path.join(workspaceRoot, 'free', 'authoring', 'draft-b')
  writeJson(path.join(draftB, 'spec.json'), {
    name: '审核草稿 B',
    summary: '缺预览',
    group: 'motion',
    kind: 'page',
  })
  writeFile(path.join(draftB, 'recipe.md'), '# recipe b\n')

  const draftC = path.join(workspaceRoot, 'free', 'authoring', 'draft-c')
  fs.mkdirSync(draftC, { recursive: true })

  const drafts = listAuthoringDrafts({ workspaceRoot, userRoot })
  const a = drafts.find((item) => item.folder === 'draft-a')
  const b = drafts.find((item) => item.folder === 'draft-b')
  const c = drafts.find((item) => item.folder === 'draft-c')
  check('扫描到作者草稿并按字段汇总', Boolean(a && b && c)
    && a.name === '审核草稿 A' && a.summary === '可入库'
    && a.group === 'motion' && a.kind === 'page'
    && a.versionCount === 2
    && a.sourceDir === 'free/authoring/draft-a')
  check('预览帧数量与 free-shot 相对路径正确', Boolean(a)
    && a.previewCount === 2
    && a.previewRels[0] === 'authoring/draft-a/preview/p01.jpg'
    && a.previewRels[1] === 'authoring/draft-a/preview/p02.jpg'
    && a.publishable === true)
  check('按 sourceDraft 映射已入库效果（兼容反斜杠）',
    Boolean(a) && a.publishedEffectId === '效果U-ABCDEF01')
  check('缺预览的草稿不可直接入库', Boolean(b)
    && b.publishable === false
    && b.previewCount === 0
    && b.previewError.includes('preview'))
  check('缺 spec/recipe 的草稿给出错误', Boolean(c)
    && c.specOk === false
    && c.recipeOk === false
    && c.publishable === false
    && c.error.includes('spec.json'))
  const empty = listAuthoringDrafts({ workspaceRoot: path.join(tmp, 'no-workspace'), userRoot: '' })
  check('工作区不存在时返回空列表', Array.isArray(empty) && empty.length === 0)
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
