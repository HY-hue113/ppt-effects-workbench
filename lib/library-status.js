import fs from 'node:fs'
import path from 'node:path'
import { EFFECT_CATALOG_FILENAME } from './effect-catalog.js'

function readJson(file, label) {
  if (!fs.existsSync(file)) throw new Error(label + '不存在：' + file)
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''))
  } catch (_error) {
    throw new Error(label + '不是有效 JSON：' + file)
  }
}

function catalogSummary(root, label) {
  const catalog = readJson(path.join(root, EFFECT_CATALOG_FILENAME), label + '目录')
  return {
    root: path.resolve(root),
    catalogVersion: catalog.catalogVersion,
    generatedAt: String(catalog.generatedAt || ''),
    previewRoot: String(catalog.previewRoot || ''),
    effectCount: Array.isArray(catalog.effects) ? catalog.effects.length : 0,
    version: String(catalog.library && catalog.library.version || ''),
    gitHead: String(catalog.library && catalog.library.gitHead || ''),
    baseDeletions: Array.isArray(catalog.baseDeletions) ? catalog.baseDeletions.slice() : [],
    effects: (Array.isArray(catalog.effects) ? catalog.effects : []).map((effect) => ({
      id: effect.id,
      name: effect.name,
      group: effect.group,
      kind: effect.kind,
      layer: effect.layer || 'base',
      baseOverride: effect.baseOverride === true,
    })),
  }
}

/**
 * Read the current layered library without touching any files.
 * This is deliberately local-only; it never checks the network.
 */
export function readLibraryStatus({ baseRoot, userRoot, effectiveRoot }) {
  if (!baseRoot || !userRoot || !effectiveRoot) {
    throw new Error('需要基础库、用户库和有效库路径')
  }
  const base = catalogSummary(baseRoot, '基础库')
  const user = catalogSummary(userRoot, '用户库')
  const marker = readJson(path.join(effectiveRoot, 'effective-library.json'), '有效库标记')
  return {
    checkedAt: new Date().toISOString(),
    base,
    user,
    effective: {
      root: path.resolve(effectiveRoot),
      kind: String(marker.kind || ''),
      schemaVersion: marker.schemaVersion,
      generatedAt: String(marker.generatedAt || ''),
      baseVersion: String(marker.baseVersion || ''),
      baseGitHead: String(marker.baseGitHead || ''),
      baseEffects: Number(marker.baseEffects || 0),
      userEffects: Number(marker.userEffects || 0),
      baseDeletions: Number(marker.baseDeletions || 0),
      baseOverrides: Number(marker.baseOverrides || 0),
      effectiveEffects: Number.isFinite(Number(marker.effectiveEffects))
        ? Number(marker.effectiveEffects)
        : Number(marker.baseEffects || 0) + Number(marker.userEffects || 0),
    },
  }
}
