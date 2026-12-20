#!/usr/bin/env node
// 原效果库 → 基础库快照同步：默认只出计划，--apply 才通过临时 suite 交给更新引擎写入。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { applySourceSync, planSourceSync } from '../lib/source-sync.js'

const DEFAULT_CONFIG = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench.json')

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
    if (arg === '--apply' || arg === '--force' || arg === '--json') {
      args[arg.slice(2)] = true
      continue
    }
    for (const key of ['--source', '--base', '--user', '--effective', '--workspace', '--config']) {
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

function defaultSource(baseRoot) {
  if (!baseRoot) return ''
  if (/-base$/i.test(baseRoot)) {
    const candidate = baseRoot.replace(/-base$/i, '')
    if (fs.existsSync(candidate) && fs.statSync(candidate).isDirectory()) return candidate
  }
  return ''
}

function printPlan(plan) {
  process.stdout.write('原效果库：' + plan.sourceRoot + '\n')
  process.stdout.write('基础库：' + plan.baseRoot + '\n')
  process.stdout.write('版本：' + (plan.baseVersion || '?') + ' → ' + (plan.sourceVersion || '?')
    + '（gitHead ' + (plan.sourceGitHead || '—') + '）\n')
  process.stdout.write('原库文件 ' + plan.diff.sourceFiles + '，基础库文件 ' + plan.diff.baseFiles
    + '；新增 ' + plan.diff.added + ' / 移除 ' + plan.diff.removed + ' / 变更 ' + plan.diff.changed + '\n')
  process.stdout.write('预览：' + plan.previewFiles + ' 个文件；已检查 ' + plan.readyEffects
    + ' 个 ready 效果和 ' + plan.versionedPreviews + ' 个版本目录\n')
  for (const [label, list] of [['新增样例', plan.diff.samples.added],
    ['移除样例', plan.diff.samples.removed], ['变更样例', plan.diff.samples.changed]]) {
    if (list.length) process.stdout.write(label + '：' + list.join('、') + '\n')
  }
  for (const warning of plan.warnings || []) process.stdout.write('提示：' + warning + '\n')
  process.stdout.write('\n默认只检查；确认后用 --apply 写入。\n')
}

async function main() {
  const args = parseArgs(process.argv.slice(2))
  const config = readConfig(path.resolve(String(args.config || process.env.PPT_EFFECTS_WORKBENCH_CONFIG || DEFAULT_CONFIG)))
  const baseRoot = path.resolve(String(args.base || config.baseLibraryRoot || ''))
  const userRoot = path.resolve(String(args.user || config.userLibraryRoot || ''))
  const effectiveRoot = path.resolve(String(args.effective || config.libraryRoot || ''))
  const workspaceRoot = path.resolve(String(args.workspace || config.workspaceRoot
    || path.join(os.homedir(), 'Documents', 'deepseek-harness', 'default-workspace')))
  const sourceRoot = path.resolve(String(args.source || process.env.PPT_EFFECTS_SOURCE_LIB
    || config.sourceLibraryRoot || defaultSource(baseRoot) || ''))
  if (!sourceRoot) throw new Error('需要 --source <原效果库>，或配置 sourceLibraryRoot')
  const options = { sourceRoot, baseRoot, userRoot, effectiveRoot, workspaceRoot, force: args.force === true }
  if (args.apply) {
    const applied = await applySourceSync(options)
    if (args.json) process.stdout.write(JSON.stringify(applied, null, 2) + '\n')
    else {
      process.stdout.write('已同步原库 → 基础库：' + (applied.fromVersion || '?') + ' → '
        + (applied.toVersion || '?') + '\n')
      process.stdout.write('基础库备份：' + (applied.backupBase || '—') + '\n')
      process.stdout.write('预览旧文件备份：' + (applied.previewBackupRoot || '无覆盖文件') + '\n')
    }
  } else {
    const plan = await planSourceSync(options)
    if (args.json) process.stdout.write(JSON.stringify(plan, null, 2) + '\n')
    else printPlan(plan)
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main().catch((error) => {
      process.stderr.write('同步失败：' + (error && error.message ? error.message : String(error)) + '\n')
      process.exitCode = 1
    })
  } catch (error) {
    process.stderr.write('同步失败：' + (error && error.message ? error.message : String(error)) + '\n')
    process.exitCode = 1
  }
}
