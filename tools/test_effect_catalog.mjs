import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const PLUGIN = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const mod = await import(pathToFileURL(path.join(PLUGIN, 'lib', 'effect-catalog.js')).href)

let failures = 0
const check = (label, ok, detail = '') => {
  console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok || !detail ? '' : ' — ' + detail))
  if (!ok) failures += 1
}
const effect = (overrides = {}) => ({
  id: '效果24', name: '示例效果', group: 'motion', kind: 'page',
  summary: '说明', status: { library: 'ready', skill: 'ready', workbench: 'pending' },
  ...overrides,
})
const catalog = (effects) => ({ catalogVersion: 1, effects })

const valid = mod.validateEffectCatalog(catalog([effect()]))
check('有效目录（仅 skill-ready）', valid.ok, valid.errors.join('; '))

const workbenchReady = mod.validateEffectCatalog(catalog([effect({
  status: { library: 'ready', skill: 'ready', workbench: 'ready' },
})]))
check('workbench=ready 缺 frames/shotDir 应拒绝',
  !workbenchReady.ok && workbenchReady.errors.some((line) => line.includes('frames')) && workbenchReady.errors.some((line) => line.includes('shotDir')),
  workbenchReady.errors.join('; '))

const readyWithPreview = mod.validateEffectCatalog(catalog([effect({
  frames: 3, shotDir: 'previews/effects/024_示例',
  status: { library: 'ready', skill: 'ready', workbench: 'ready' },
})]))
check('workbench=ready 带 frames/shotDir 通过', readyWithPreview.ok, readyWithPreview.errors.join('; '))

const readyWithVersions = mod.validateEffectCatalog(catalog([effect({
  frames: 13, shotDir: 'effects/019_双版本',
  versions: [
    { label: '免抠图版', dir: 'effects/019_双版本/免抠图版', frames: 13 },
    { label: '抠图版', dir: 'effects/019_双版本/抠图版', frames: 13 },
  ],
  status: { library: 'ready', skill: 'ready', workbench: 'ready' },
})]))
check('workbench=ready + versions 合法通过', readyWithVersions.ok, readyWithVersions.errors.join('; '))

const badVersions = mod.validateEffectCatalog(catalog([effect({
  frames: 2, shotDir: 'effects/024_示例',
  versions: [
    { label: '', dir: '', frames: 0 },
    { label: '缺少 dir', frames: 2 },
  ],
  status: { library: 'ready', skill: 'ready', workbench: 'ready' },
})]))
check('versions 缺字段/非法 frames 应拒绝',
  !badVersions.ok
  && badVersions.errors.some((line) => line.includes('versions[0].label'))
  && badVersions.errors.some((line) => line.includes('versions[0].dir'))
  && badVersions.errors.some((line) => line.includes('versions[0].frames'))
  && badVersions.errors.some((line) => line.includes('versions[1].dir')),
  badVersions.errors.join('; '))

const duplicate = mod.validateEffectCatalog(catalog([effect(), effect({ name: '重复' })]))
check('重复 id 应拒绝', !duplicate.ok && duplicate.errors.some((line) => line.includes('重复')), duplicate.errors.join('; '))

const wrongVersion = mod.validateEffectCatalog({ catalogVersion: 2, effects: [] })
check('catalogVersion 不符应拒绝', !wrongVersion.ok && wrongVersion.errors.some((line) => line.includes('catalogVersion')),
  wrongVersion.errors.join('; '))

const badStatus = mod.validateEffectCatalog(catalog([effect({ status: { library: 'ok', skill: 'ready', workbench: 'pending' } })]))
check('状态值非法应拒绝', !badStatus.ok, badStatus.errors.join('; '))

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-effect-catalog-'))
try {
  const missing = await mod.readEffectCatalog(tmp)
  check('目录文件不存在返回 missing', missing.ok === false && missing.code === 'missing', missing.code || 'ok')

  fs.writeFileSync(path.join(tmp, 'effect-catalog.json'), JSON.stringify(catalog([effect()])), 'utf8')
  const read = await mod.readEffectCatalog(tmp)
  check('读取有效目录', read.ok === true && read.catalog.effects.length === 1, read.code || 'ok')

  fs.writeFileSync(path.join(tmp, 'effect-catalog.json'), '\uFEFF' + JSON.stringify(catalog([effect()])), 'utf8')
  const bomRead = await mod.readEffectCatalog(tmp)
  check('读取带 UTF-8 BOM 的目录', bomRead.ok === true && bomRead.catalog.effects.length === 1, bomRead.code || 'ok')

  fs.writeFileSync(path.join(tmp, 'effect-catalog.json'), '{not-json', 'utf8')
  const invalidJson = await mod.readEffectCatalog(tmp)
  check('非法 JSON 返回 invalid-json', invalidJson.ok === false && invalidJson.code === 'invalid-json', invalidJson.code || 'ok')
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

console.log(failures === 0 ? '\n全部通过' : '\n失败 ' + failures + ' 项')
if (failures > 0) process.exitCode = 1
