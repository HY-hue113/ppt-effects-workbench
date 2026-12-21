// 发布包一致性自检：把 tools/prepare_release.mjs 跑到临时目录再检查（不写仓库）。
// 2026-12-15 正式版前加：0.1.1 的 zip 里 package.json 与 cordis.patch.yml 包名对不上，装不上。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
let failures = 0
const check = (ok, label, detail) => {
  console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok || !detail ? '' : '：' + detail))
  if (!ok) failures += 1
}
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-effects-release-'))
try {
  execFileSync(process.execPath, [path.join(root, 'tools', 'prepare_release.mjs'), '--out', tmp], { stdio: 'pipe' })
  const read = (rel) => fs.readFileSync(path.join(tmp, rel), 'utf8')
  const pkg = JSON.parse(read('package.json'))
  const rootPkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'))
  check(pkg.name === 'dsh-ppt-workbench' && pkg.private === false, 'dist 包名改成 dsh-ppt-workbench、private=false')
  check(pkg.version === rootPkg.version, 'dist 版本与源码一致', pkg.version)
  check(read('client.js').includes("id: 'dsh-ppt-workbench'"), 'client.js 模块 id 改成 dsh-ppt-workbench')
  check(read('cordis.patch.example.yml').includes("name: 'dsh-ppt-workbench'"), 'cordis.patch.example.yml 的 name 与包名一致')
  const walk = (dir, rel = '') => {
    let out = []
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const child = rel ? rel + '/' + entry.name : entry.name
      if (entry.isDirectory()) out = out.concat(walk(path.join(dir, entry.name), child))
      else out.push(child)
    }
    return out
  }
  const files = walk(tmp)
  check(!files.some((f) => /(^|\/)(release|dist|\.github)\//.test(f) || f.startsWith('tools/baseline')),
    'dist 不带 release / dist / .github / 视觉基线')
  const needed = ['tools/workbench_healthcheck.cmd', 'tools/healthcheck.mjs', 'install.ps1', 'verify.ps1', '安装工作台.cmd', '验收工作台.cmd', 'AI_INSTALL.md', 'docs/skills/ppt-effects-author.md']
  check(needed.every((f) => files.includes(f)), '安装/自检文件齐全', needed.filter((f) => !files.includes(f)).join(','))
  check(read('安装工作台.cmd').includes('install.ps1')
    && read('安装工作台.cmd').includes('-UseLayers')
    && read('验收工作台.cmd').includes('verify.ps1'),
  '双击入口调用安装脚本并默认启用三层库')
  check(!files.includes('cordis.patch.yml'), 'dist 不带本机 cordis.patch.yml')
  check(!read('tools/healthcheck.mjs').includes("bundles.includes('@local/ppt-effects-workbench')"),
    'healthcheck 不再硬编码 @local 包名')
  const texts = files.filter((f) => /\.(js|mjs|py|json|md|yml|yaml|cmd|txt|html|ps1)$/i.test(f)
    && f !== 'tools/make_release.py' && f !== 'tools/test_release.mjs')
  const badPath = texts.filter((f) => /C:[\\/]+Users[\\/]+Administrator|HuaweiMoveData/.test(read(f)))
  check(badPath.length === 0, 'dist 文本里没有本机绝对路径/用户名', badPath.slice(0, 4).join(','))
  const oldIdHits = texts.filter((f) => read(f).includes('@local/ppt-effects-workbench'))
  check(oldIdHits.length === 0, 'dist 里没有旧包名残留', oldIdHits.slice(0, 4).join(','))
  const makeRelease = fs.readFileSync(path.join(root, 'tools', 'make_release.py'), 'utf8')
  check(makeRelease.includes("DIST = PLUGIN / 'dist' / 'dsh-ppt-workbench'")
    && makeRelease.includes('cordis.patch.yml'), 'make_release 从 dist 打包并生成 cordis.patch.yml')
  check(makeRelease.includes('安装工作台.cmd') && makeRelease.includes('验收工作台.cmd'),
    'suite 总包包含双击安装/验收入口')
  check(makeRelease.includes('public_names = {plugin_zip.name, suite_zip.name}')
    && makeRelease.includes('assets = [asset for asset in assets if asset.get(\'name\') in public_names]'),
  'suite 发布时 release.json 只列 suite 与独立插件包，组件 zip 作为内部中间产物')
  const installScript = fs.readFileSync(path.join(root, 'install.ps1'), 'utf8')
  check(installScript.includes('UTF8Encoding($false)')
    && !/\$config\s*\|\s*ConvertTo-Json\s*\|\s*Set-Content/.test(installScript),
  '安装配置写入不带 BOM')
  check(installScript.includes('$userCatalog')
    && installScript.includes('emptyUserCatalog')
    && installScript.includes('"effect-catalog.json"'),
  '安装器初始化空用户库目录')
  const pipLine = (installScript.match(/[^\r\n]*pip install[^\r\n]*/) || [''])[0]
  const pipTokens = pipLine.replace(/"/g, ' ').split(/\s+/)
  check(pipTokens.includes('skia-pathops') && !pipTokens.includes('pathops'),
    '安装器 pip 使用 skia-pathops 分发名（pathops 只是导入名）')
  const hasUtf8Bom = (file) => {
    const text = fs.readFileSync(file)
    return text.length >= 3 && text[0] === 0xef && text[1] === 0xbb && text[2] === 0xbf
  }
  check(hasUtf8Bom(path.join(root, 'install.ps1'))
    && hasUtf8Bom(path.join(root, 'verify.ps1'))
    && hasUtf8Bom(path.join(tmp, 'install.ps1')),
  'Windows PowerShell 5.1 脚本带 UTF-8 BOM')
  check(rootPkg.name === '@local/ppt-effects-workbench', '源码暂保留 @local 包名（发布时由 prepare_release 改名）')
  check(fs.readFileSync(path.join(root, 'cordis.patch.example.yml'), 'utf8').includes("name: '@local/ppt-effects-workbench'"),
    '源码 cordis.patch.example.yml 与源码包名一致')
} finally {
  fs.rmSync(tmp, { recursive: true, force: true })
}
console.log(failures === 0 ? '\n全部通过' : '\n失败 ' + failures + ' 项')
process.exitCode = failures === 0 ? 0 : 1
