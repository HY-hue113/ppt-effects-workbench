import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const outAt = args.indexOf('--out')
const out = outAt >= 0 && args[outAt + 1]
  ? path.resolve(args[outAt + 1])
  : path.join(root, 'dist', 'dsh-ppt-workbench')
const oldId = '@local/ppt-effects-workbench'
const newId = 'dsh-ppt-workbench'
const skipDirs = new Set(['.git', 'node_modules', 'dist', 'release', 'preview-src', 'packages', '.github'])
const isText = (name) => /\.(js|mjs|cjs|py|json|md|yml|yaml|cmd|txt|html|ps1)$/i.test(name)

const copy = (from, to, rel = '') => {
  fs.mkdirSync(to, { recursive: true })
  for (const entry of fs.readdirSync(from, { withFileTypes: true })) {
    const name = entry.name
    const childRel = rel ? rel + '/' + name : name
    if (entry.isDirectory()) {
      if (skipDirs.has(name)) continue
      if (childRel === 'tools/baseline' || childRel.startsWith('tools/baseline-')) continue
      if (childRel === 'free') {
        fs.mkdirSync(path.join(to, name), { recursive: true })
        const assets = path.join(from, name, 'assets.json')
        if (fs.existsSync(assets)) fs.copyFileSync(assets, path.join(to, name, 'assets.json'))
        continue
      }
      copy(path.join(from, name), path.join(to, name), childRel)
    } else {
      if (name === 'cordis.patch.yml' || name === '.git' || name.endsWith('.bak') || name.includes('.bak-')) continue
      if (childRel.startsWith('free/') && childRel !== 'free/assets.json') continue
      fs.copyFileSync(path.join(from, name), path.join(to, name))
    }
  }
}

const rewrite = (text) => text
  .split(oldId).join(newId)
  .replace(/C:[\\/]+Users[\\/]+Administrator/gi, '%USERPROFILE%')

const walk = (dir) => {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) { walk(full); continue }
    if (!isText(entry.name)) continue
    const text = fs.readFileSync(full, 'utf8')
    const next = rewrite(text)
    if (next !== text) fs.writeFileSync(full, next, 'utf8')
  }
}

if (fs.existsSync(out)) fs.rmSync(out, { recursive: true, force: true })
copy(root, out)
walk(out)

const pkgFile = path.join(out, 'package.json')
const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'))
pkg.name = newId
pkg.private = false
pkg.license = 'PolyForm-Noncommercial-1.0.0'
fs.writeFileSync(pkgFile, JSON.stringify(pkg, null, 2) + '\n', 'utf8')

const leftovers = []
const scan = (dir) => {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) { scan(full); continue }
    if (isText(entry.name) && fs.readFileSync(full, 'utf8').includes(oldId)) leftovers.push(path.relative(out, full))
  }
}
scan(out)
if (leftovers.length) throw new Error('还有旧包名没替换：' + leftovers.join(', '))
console.log('release:', out)
console.log('version:', pkg.version, '| name:', pkg.name)
console.log('next: python tools/make_release.py --with-full --with-previews')
