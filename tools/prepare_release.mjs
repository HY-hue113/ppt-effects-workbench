import fs from 'node:fs'
import path from 'node:path'

const root = path.resolve(import.meta.dirname, '..')
const out = path.join(root, 'dist', 'dsh-ppt-workbench')
const oldId = '@local/ppt-effects-workbench'
const newId = 'dsh-ppt-workbench'
const skip = new Set(['.git', 'dist', 'node_modules', 'cordis.patch.yml'])
const skipSuffix = ['.bak']

const copy = (from, to) => {
  fs.mkdirSync(to, { recursive: true })
  for (const entry of fs.readdirSync(from, { withFileTypes: true })) {
    if (skip.has(entry.name) || skipSuffix.some((suffix) => entry.name.endsWith(suffix))) continue
    const source = path.join(from, entry.name)
    const target = path.join(to, entry.name)
    if (entry.isDirectory()) copy(source, target)
    else fs.copyFileSync(source, target)
  }
}

fs.rmSync(path.join(root, 'dist'), { recursive: true, force: true })
copy(root, out)

for (const relative of ['client.js', 'cordis.patch.example.yml', 'README.md', 'docs/PUBLISHING.md']) {
  const file = path.join(out, relative)
  if (!fs.existsSync(file)) continue
  const text = fs.readFileSync(file, 'utf8')
  const replaced = text.split(oldId).join(newId)
  if (replaced !== text) fs.writeFileSync(file, replaced, 'utf8')
}

const pkgFile = path.join(out, 'package.json')
const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'))
pkg.name = newId
pkg.private = false
pkg.license = 'PolyForm-Noncommercial-1.0.0'
fs.writeFileSync(pkgFile, JSON.stringify(pkg, null, 2) + '\n', 'utf8')

console.log('release:', out)
console.log('next: update profile dependencies + dsh.profile.bundles to ' + newId)
