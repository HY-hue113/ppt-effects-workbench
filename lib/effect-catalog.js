import fs from 'node:fs'
import path from 'node:path'

export const EFFECT_CATALOG_VERSION = 1
export const EFFECT_CATALOG_FILENAME = 'effect-catalog.json'

const STATUS_VALUES = new Set(['ready', 'pending', 'blocked'])

/**
 * 校验效果库产出的对外目录。
 * 契约见 docs/EFFECT-CATALOG.md。只校验工作台接入所必需的字段，其余字段允许透传。
 */
export function validateEffectCatalog(value) {
  const errors = []
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return { ok: false, errors: ['效果目录必须是 JSON 对象'] }
  }
  if (value.catalogVersion !== EFFECT_CATALOG_VERSION) {
    errors.push('catalogVersion 必须为 ' + EFFECT_CATALOG_VERSION)
  }
  if (!Array.isArray(value.effects)) {
    errors.push('effects 必须是数组')
    return { ok: false, errors }
  }

  const ids = new Set()
  value.effects.forEach((effect, index) => {
    const label = 'effects[' + index + ']'
    if (!effect || typeof effect !== 'object' || Array.isArray(effect)) {
      errors.push(label + ' 必须是对象')
      return
    }
    for (const field of ['id', 'name', 'group', 'kind', 'summary']) {
      if (typeof effect[field] !== 'string' || !effect[field].trim()) {
        errors.push(label + '.' + field + ' 必须是非空字符串')
      }
    }
    if (typeof effect.id === 'string' && effect.id.trim()) {
      if (ids.has(effect.id)) errors.push(label + '.id 重复：' + effect.id)
      ids.add(effect.id)
    }

    const status = effect.status
    if (!status || typeof status !== 'object' || Array.isArray(status)) {
      errors.push(label + '.status 必须是对象')
    } else {
      for (const key of ['library', 'skill', 'workbench']) {
        if (!STATUS_VALUES.has(status[key])) {
          errors.push(label + '.status.' + key + ' 必须是 ready / pending / blocked')
        }
      }
    }

    if (status && status.workbench === 'ready') {
      if (!Number.isFinite(effect.frames) || effect.frames < 1) {
        errors.push(label + '.frames 在 workbench=ready 时必须 ≥ 1')
      }
      if (typeof effect.shotDir !== 'string' || !effect.shotDir.trim()) {
        errors.push(label + '.shotDir 在 workbench=ready 时必须是非空字符串')
      }
    }

    if (effect.versions !== undefined) {
      if (!Array.isArray(effect.versions)) {
        errors.push(label + '.versions 必须是数组')
      } else {
        effect.versions.forEach((version, versionIndex) => {
          const versionLabel = label + '.versions[' + versionIndex + ']'
          if (!version || typeof version !== 'object' || Array.isArray(version)) {
            errors.push(versionLabel + ' 必须是对象')
            return
          }
          if (typeof version.label !== 'string' || !version.label.trim()) {
            errors.push(versionLabel + '.label 必须是非空字符串')
          }
          if (typeof version.dir !== 'string' || !version.dir.trim()) {
            errors.push(versionLabel + '.dir 必须是非空字符串')
          }
          if (!Number.isFinite(version.frames) || version.frames < 1) {
            errors.push(versionLabel + '.frames 必须 ≥ 1')
          }
        })
      }
    }
  })

  return { ok: errors.length === 0, errors }
}

/** 从 libraryRoot/effect-catalog.json 读取并校验。 */
export async function readEffectCatalog(libraryRoot) {
  const root = path.resolve(String(libraryRoot || ''))
  const file = path.join(root, EFFECT_CATALOG_FILENAME)
  let text
  try {
    text = await fs.promises.readFile(file, 'utf8')
  } catch (_error) {
    return { ok: false, code: 'missing', file, error: '读不到效果目录：' + file }
  }
  let catalog
  try {
    catalog = JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch (error) {
    return {
      ok: false, code: 'invalid-json', file,
      error: '效果目录不是合法 JSON：' + (error && error.message ? error.message : String(error)),
    }
  }
  const validation = validateEffectCatalog(catalog)
  if (!validation.ok) return { ok: false, code: 'invalid', file, errors: validation.errors }
  return { ok: true, file, catalog }
}
