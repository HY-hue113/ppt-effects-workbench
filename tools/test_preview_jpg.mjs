// 预览帧转换测试：用临时 PNG 验证 PNG→JPG、连续编号校验；不调用 PowerPoint 渲染。
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const SCRIPT = path.join(ROOT, 'tools', 'render_preview_jpg.py')
const PYTHON_ENV = { ...process.env, PYTHONIOENCODING: 'utf-8' }
const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`)
}

function configuredPython() {
  try {
    const file = path.join(os.homedir(), '.dsh', 'ppt-effects-workbench.json')
    if (fs.existsSync(file)) {
      const value = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
      if (value && value.pythonPath) return String(value.pythonPath)
    }
  } catch (_error) { /* ignore */ }
  return ''
}

function findPython() {
  const candidates = [
    process.env.DSH_PYTHON,
    process.env.PPT_EFFECTS_PYTHON,
    configuredPython(),
    path.resolve(path.dirname(process.execPath), '..', '..', 'python', 'python.exe'),
    'python',
  ].filter(Boolean)
  for (const candidate of candidates) {
    if (path.isAbsolute(candidate) && !fs.existsSync(candidate)) continue
    const probe = spawnSync(candidate, ['-c', 'import PIL; print(getattr(PIL, "__version__", "ok"))'], {
      encoding: 'utf8',
      windowsHide: true,
      timeout: 20000,
    })
    if (probe.status === 0) return candidate
  }
  return ''
}

const python = findPython()
if (!python) {
  console.error('FAIL 找不到带 Pillow 的 Python，无法运行预览帧转换测试')
  process.exitCode = 1
} else {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ppt-preview-jpg-test-'))
  try {
    const makePngs = (directory, pages) => {
      fs.mkdirSync(directory, { recursive: true })
      const script = [
        'from PIL import Image',
        'import pathlib, sys',
        'target = pathlib.Path(sys.argv[1])',
        'for page in sys.argv[2:]:',
        '    n = int(page)',
        '    color = ((n * 53) % 256, (n * 97) % 256, (n * 31) % 256)',
        '    Image.new("RGB", (64, 36), color).save(target / ("p%02d.png" % n))',
      ].join('\n')
      const made = spawnSync(python, ['-c', script, directory, ...pages.map(String)], {
        encoding: 'utf8',
        env: PYTHON_ENV,
        windowsHide: true,
        timeout: 20000,
      })
      if (made.status !== 0) throw new Error('生成测试 PNG 失败：' + (made.stderr || made.stdout))
    }

    const input = path.join(tmp, 'pngs')
    makePngs(input, [1, 2, 3])
    const output = path.join(tmp, 'jpg')
    const converted = spawnSync(python, [SCRIPT, 'convert', input, output], {
      encoding: 'utf8',
      env: PYTHON_ENV,
      windowsHide: true,
      timeout: 60000,
    })
    const jpgs = [1, 2, 3].map((page) => path.join(output, `p${String(page).padStart(2, '0')}.jpg`))
    check('PNG 连续帧转换为 pNN.jpg', converted.status === 0
      && jpgs.every((file) => fs.existsSync(file))
      && jpgs.every((file) => fs.readFileSync(file).subarray(0, 2).toString('hex') === 'ffd8'),
      converted.stderr || converted.stdout)
    check('转换模式不删除源 PNG', fs.existsSync(path.join(input, 'p01.png')))

    const broken = path.join(tmp, 'broken-pngs')
    makePngs(broken, [1, 3])
    const rejected = spawnSync(python, [SCRIPT, 'convert', broken, path.join(tmp, 'broken-out')], {
      encoding: 'utf8',
      env: PYTHON_ENV,
      windowsHide: true,
      timeout: 60000,
    })
    check('默认拒绝不连续帧', rejected.status !== 0 && String(rejected.stderr).includes('连续'))
    const partial = spawnSync(python, [SCRIPT, 'convert', broken, path.join(tmp, 'partial-out'), '--partial'], {
      encoding: 'utf8',
      env: PYTHON_ENV,
      windowsHide: true,
      timeout: 60000,
    })
    check('--partial 允许不连续帧并警告', partial.status === 0
      && fs.existsSync(path.join(tmp, 'partial-out', 'p01.jpg'))
      && fs.existsSync(path.join(tmp, 'partial-out', 'p03.jpg'))
      && String(partial.stdout).includes('WARN'))
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true })
  }
}

const failed = results.filter((item) => !item.ok)
console.log(failed.length ? `\n失败 ${failed.length} 项` : '\n全部通过')
process.exitCode = failed.length ? 1 : 0
