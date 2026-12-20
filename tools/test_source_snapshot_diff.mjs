// 原库/基础快照只读对比测试：不写任何真实库。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { compareSourceSnapshot } from './source-snapshot-diff.mjs'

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
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
