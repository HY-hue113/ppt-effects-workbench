import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const PLUGIN_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const text = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')

const fields = ['freePath', 'pageQueue', 'backupTray', 'origPath', 'imagePaths', 'textFile', 'extra', 'freePalette', 'freeColorMode', 'freeCustomColor']
const saveEffectIdx = text.indexOf('window.localStorage.setItem(FREE_SAVE_KEY')
if (saveEffectIdx < 0) { console.error('FAIL 找不到保存 effect'); process.exit(1) }
const saveBlock = text.slice(saveEffectIdx - 200, saveEffectIdx + 600)
const missingSave = fields.filter((field) => !saveBlock.includes(field))
console.log('保存字段:', fields.length - missingSave.length, '/', fields.length, missingSave.length ? '缺 ' + missingSave.join(',') : 'PASS')

const missingRestore = fields.filter((field) => !text.includes('freeRestore.' + field))
console.log('恢复字段:', fields.length - missingRestore.length, '/', fields.length, missingRestore.length ? '缺 ' + missingRestore.join(',') : 'PASS')

const hasLoad = text.includes('const loadFreeSave = () => {') && text.includes("JSON.parse(raw)") && text.includes('catch (_error)')
console.log('loadFreeSave 存在且容错:', hasLoad ? 'PASS' : 'FAIL')

const deps = text.slice(text.indexOf('}, [freePath, pageQueue'), text.indexOf(']', text.indexOf('}, [freePath, pageQueue')) + 1)
const missingDeps = fields.filter((field) => !deps.includes(field))
console.log('依赖数组:', fields.length - missingDeps.length, '/', fields.length, missingDeps.length ? '缺 ' + missingDeps.join(',') : 'PASS')

if (missingSave.length || missingRestore.length || !hasLoad || missingDeps.length) process.exitCode = 1
