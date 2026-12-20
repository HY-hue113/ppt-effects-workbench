#!/usr/bin/env node
// Read-only comparison of the effect source repository and the base snapshot.
// It never writes files; use suite update/install to actually change the base snapshot.
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const SKIP_DIRS = new Set(['.git', '_backups', '__pycache__', 'node_modules', '.venv', 'venv'])
const DEFAULT_CONFIG = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench.json')

function listFiles(root) {
  if (!fs.existsSync(root) || !fs.statSync(root).isDirectory()) {
    throw new Error('目录不存在或不是目录：' + root)
  }
  const result = new Map()
  const stack = [{ abs: root, rel: '' }]
  while (stack.length) {
    const current = stack.pop()
    for (const entry of fs.readdirSync(current.abs, { withFileTypes: true })) {
      const relative = current.rel ? current.rel + '/' + entry.name : entry.name
      const absolute = path.join(current.abs, entry.name)
      if (entry.isSymbolicLink()) continue
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue
        stack.push({ abs: absolute, rel: relative })
        continue
      }
      if (entry.isFile()) result.set(relative, absolute)
    }
  }
  return result
}

function sha256(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}

function differs(left, right) {
  if (fs.statSync(left).size !== fs.statSync(right).size) return true
  return sha256(left) !== sha256(right)
}

export function compareSourceSnapshot({ sourceRoot, baseRoot }) {
  const source = listFiles(sourceRoot)
  const base = listFiles(baseRoot)
  const added = []
  const removed = []
  const changed = []
  for (const [relative, file] of source) {
    if (!base.has(relative)) added.push(relative)
    else if (differs(file, base.get(relative))) changed.push(relative)
  }
  for (const relative of base.keys()) {
    if (!source.has(relative)) removed.push(relative)
  }
  added.sort()
  removed.sort()
  changed.sort()
  return {
    sourceRoot: path.resolve(sourceRoot),
    baseRoot: path.resolve(baseRoot),
    sourceFiles: source.size,
    baseFiles: base.size,
    added,
    removed,
    changed,
    identical: added.length === 0 && removed.length === 0 && changed.length === 0,
  }
}

function readConfig(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (_error) {
    return {}
  }
}

function parseArgs(argv) {
  const args = {}
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    if (arg === '--json' || arg === '--fail-on-diff') {
      args[arg.slice(2)] = true
      continue
    }
    for (const key of ['--source', '--base', '--config', '--limit']) {
      if (arg === key) {
        args[key.slice(2)] = argv[index + 1] || ''
        index += 1
        break
      }
      if (arg.startsWith(key + '=')) {
        args[key.slice(2)] = arg.slice(key.length + 1)
        break
      }
    }
  }
  return args
}

function printSection(title, list, limit) {
  if (!list.length) return
  process.stdout.write(`\n${title}（${list.length}）\n`)
  for (const file of list.slice(0, limit)) process.stdout.write('  ' + file + '\n')
  if (list.length > limit) process.stdout.write('  … 还有 ' + (list.length - limit) + ' 项\n')
}

function main() {
  const args = parseArgs(process.argv.slice(2))
  const configPath = path.resolve(String(args.config || process.env.PPT_EFFECTS_WORKBENCH_CONFIG || DEFAULT_CONFIG))
  const config = readConfig(configPath)
  const sourceRoot = path.resolve(String(args.source || process.env.PPT_EFFECTS_SOURCE_LIB || ''))
  const baseRoot = path.resolve(String(args.base || config.baseLibraryRoot || ''))
  if (!args.source && !process.env.PPT_EFFECTS_SOURCE_LIB) {
    throw new Error('需要 --source <原效果库仓库>（或环境变量 PPT_EFFECTS_SOURCE_LIB）')
  }
  if (!baseRoot) throw new Error('需要 --base <基础库快照>（或配置 baseLibraryRoot）')
  const result = compareSourceSnapshot({ sourceRoot, baseRoot })
  if (args.json) {
    process.stdout.write(JSON.stringify(result, null, 2) + '\n')
  } else {
    const limit = Math.max(1, Number(args.limit) || 50)
    process.stdout.write('原库：' + result.sourceRoot + '\n')
    process.stdout.write('基础快照：' + result.baseRoot + '\n')
    process.stdout.write('文件数：原库 ' + result.sourceFiles + '，基础快照 ' + result.baseFiles + '；'
      + (result.identical ? '完全一致' : '存在差异') + '\n')
    printSection('原库新增', result.added, limit)
    printSection('基础快照多余', result.removed, limit)
    printSection('内容不同', result.changed, limit)
    process.stdout.write('\n这是只读检查；写回基础库请先重新打包套件，再走「更新效果库」或安装器。\n')
  }
  if (args['fail-on-diff'] && !result.identical) process.exitCode = 1
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main()
  } catch (error) {
    process.stderr.write('对比失败：' + (error && error.message ? error.message : String(error)) + '\n')
    process.exitCode = 1
  }
}
