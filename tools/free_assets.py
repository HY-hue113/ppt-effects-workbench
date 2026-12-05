# -*- coding: utf-8 -*-
"""给界面用的素材/配色清单：分类、页数、首帧预览、可重复单元。

输出 JSON（stdout 或 --out）：
{
  "categories": {"开场": [...], "目录": [...], "内容": [...], "结尾": [...], "整套": [...]},
  "palettes": [{"id","name","primary","light","ink"}],
  "materials": {name: {"kind","pages","previewDir","pageRule","units"}}
}

--inline client.js：把同一份清单压成界面要用的紧凑索引，写进 client.js 的一对标记之间
（素材弹窗的分类标签 / 名称 / 类型 / 页数都读它）。界面是单文件客户端半，不能 fetch
本地 JSON，所以只能内联；素材变动后重跑一次即可。--check 只比对不写。
"""
import argparse
import json
import sys
from pathlib import Path

BEGIN_MARK = '// ==== FREE_ASSET_INDEX BEGIN ===='
END_MARK = '// ==== FREE_ASSET_INDEX END ===='
CATEGORY_ORDER = ('开场', '目录', '内容', '结尾', '整套')

MATERIALS = Path(r'D:/DSH效果库/ppt-effects/effects/_materials')
EFFECTS = Path(r'D:/DSH效果库/ppt-effects/effects')

# 已确认的「图数 → 页数」规则（其余素材页数固定，只能换图/改字）
DYNAMIC_BUILDERS = {
    '开场-love字动': 'build_effect3_dynamic.py',
    '内容-图片轮播': 'build_effect14_dynamic.py',
    '内容-中式滑块': 'build_effect11_dynamic.py',
}

DYNAMIC_RULES = {
    '内容-中式滑块': ('n+1', 2, 9),
    '内容-图片轮播': ('n+1', 3, 10),
    '开场-love字动': ('2n+2', 1, 5),
}


def dynamic_info(name, folder, pages):
    """从源效果的 spec.json 推出可调参数：规则、图数范围、页数序列、来源效果。"""
    manifest = folder / 'manifest.json'
    source_effect = ""
    if manifest.exists():
        source_effect = json.loads(manifest.read_text(encoding='utf-8')).get('sourceEffect') or ''
    spec = EFFECTS / source_effect / 'spec.json' if source_effect else None
    materials = {}
    if spec and spec.exists():
        materials = (json.loads(spec.read_text(encoding='utf-8')).get('materials') or {})
    rule, image_min, image_max = DYNAMIC_RULES.get(name, ("fixed", materials.get("min"), materials.get("max")))
    note = (materials.get("requirement") or materials.get("recommended_note") or "").replace("\n", " ")[:140]
    if rule == 'fixed':
        page_list = [int(pages)] if pages else []
    elif rule == "n+1":
        page_list = [n + 1 for n in range(int(image_min), int(image_max) + 1)]
    else:
        page_list = [2 * n + 2 for n in range(int(image_min), int(image_max) + 1)]
    return {
        "rule": rule,
        "sourceEffect": source_effect,
        "images": [image_min, image_max],
        "pageList": page_list,
        "recommended": (materials.get("recommended") if isinstance(materials.get("recommended"), list)
                        else ([materials.get("recommended")] if materials.get("recommended") else [])),
        "note": note,
        "builder": DYNAMIC_BUILDERS.get(name, ""),
        "imageBuilder": "refill_images.py" if (rule == "fixed" and image_max and int(image_max) > 0) else "",
    }
PALETTES = Path(r'D:/DSH效果库/ppt-effects/palette-tools/palettes.json')
CATEGORY = {'OPEN': '开场', 'TOC': '目录', 'PAGE': '内容', 'END': '结尾', 'SET': '整套',
            'SMALL_SET': '整套'}

# 素材预览图缓存：tools/build_material_previews.py 把每个素材的每页渲染到这里
SHOT_ROOT = Path(__file__).resolve().parent.parent.parent / 'free' / 'previews'


def scan_shots(name):
    """返回 (目录, 文件名列表, 扩展名)。渲染器先出 pNN.png，构建脚本会转成 pNN.jpg 省体积。"""
    folder = SHOT_ROOT / name
    if not folder.exists():
        return folder, [], 'png'
    files = sorted(p.name for p in folder.glob('p*.jpg'))
    ext = 'jpg'
    if not files:
        files = sorted(p.name for p in folder.glob('p*.png'))
        ext = 'png'
    return folder, files, ext


def shots_to_js(shots, ext='jpg'):
    """连续 p01..pNN 只存张数，省体积；不连续才存文件名。"""
    if not shots:
        return ''
    expected = ['p%02d.%s' % (index, ext) for index in range(1, len(shots) + 1)]
    if shots == expected:
        return ', frames: %d' % len(shots)
    return ', shots: [' + ', '.join(js_string(item) for item in shots) + ']'


def js_string(value):
    """JS 单/双引号都安全：直接用 JSON 的双引号字符串。"""
    return json.dumps(value, ensure_ascii=False)


def count_pictures(pptx_path):
    """每页真正引用的图片数（按 r:embed 去重，刨掉幻灯片背景图）。

    只数 `MSO_SHAPE_TYPE.PICTURE` 会漏掉大量「图片填充的形状」（效果库里很常见，
    实测 内容-中式滑块 这种全用 blipFill），所以这里按 XML 里的 a:blip 引用数。
    """
    try:
        from pptx import Presentation
        from pptx.oxml.ns import qn
    except Exception:
        return None

    def embeds(element):
        found = set()
        for blip in element.findall('.//' + qn('a:blip')):
            for attr, value in blip.attrib.items():
                if attr.endswith('}embed'):
                    found.add(value)
        return found

    try:
        prs = Presentation(str(pptx_path))
        counts = []
        for slide in prs.slides:
            ids = embeds(slide._element)
            background = slide._element.find(qn('p:bg'))
            if background is not None:
                ids -= embeds(background)
            counts.append(len(ids))
        return counts
    except Exception:
        return None


def load_cached_images(out_path):
    """没加 --images 时复用上一次统计结果，避免每次都开 35 个 pptx。"""
    try:
        data = json.loads(Path(out_path).read_text(encoding='utf-8'))
    except Exception:
        return {}
    return {name: entry.get('images') for name, entry in (data.get('materials') or {}).items()}


def render_index_js(payload):
    """紧凑索引：界面只认 分类 / 名称 / 类型 / 页数 / 每页图片数。"""
    counts = payload['counts']
    present = [cat for cat in CATEGORY_ORDER if counts.get(cat)]
    rows = []
    for cat in present:
        for item in payload['categories'][cat]:
            images = item.get('images')
            img_part = ''
            if isinstance(images, list) and images:
                img_part = ', img: [' + ', '.join(str(int(n)) for n in images) + ']'
            shot_part = shots_to_js(item.get('shots') or [], item.get('shotExt') or 'jpg')
            dyn = item.get('dynamic') or {}
            dyn_part = ''
            if dyn.get('rule') and dyn['rule'] != 'fixed':
                dyn_part = (', dyn: { rule: ' + js_string(dyn['rule'])
                            + ', images: ' + json.dumps(dyn.get('images'))
                            + ', pages: ' + json.dumps(dyn.get('pageList'))
                            + ', recommended: ' + json.dumps(dyn.get('recommended') or [])
                            + ', source: ' + js_string(dyn.get('sourceEffect') or '')
                            + ', builder: ' + js_string(dyn.get('builder') or '')
                            + ', imageBuilder: ' + js_string(dyn.get('imageBuilder') or '') + ' }')
            elif dyn.get('rule') == 'fixed' and item.get('pages'):
                dyn_part = (", dyn: { rule: 'fixed', pages: [" + str(int(item['pages'])) + ']'
                            + (', imageBuilder: ' + js_string(dyn.get('imageBuilder') or '') if dyn.get('imageBuilder') else '') + ' }')
            rows.append('        { cat: %s, name: %s, kind: %s, pages: %d%s%s%s },'
                        % (js_string(cat), js_string(item['name']), js_string(item['kind']),
                           int(item['pages']), img_part, shot_part, dyn_part))
    counts_text = json.dumps({cat: counts.get(cat, 0) for cat in present}, ensure_ascii=False)
    shot_ext = 'jpg'
    for cat in present:
        for item in payload['categories'][cat]:
            if item.get('shots'):
                shot_ext = item.get('shotExt') or shot_ext
                break
    lines = [
        '    const FREE_SHOT_ROOT = %s' % js_string(str(SHOT_ROOT)),
        '    const FREE_SHOT_EXT = %s' % js_string(shot_ext),
        '    const FREE_ASSET_INDEX = {',
        "      source: 'free/assets.json',",
        '      categories: [%s],' % ', '.join(js_string(cat) for cat in present),
        '      counts: %s,' % json.dumps({cat: counts.get(cat, 0) for cat in present}, ensure_ascii=False),
        '      items: [',
    ]
    lines.extend(rows)
    lines.extend(['      ],', '    }'])
    return '\n'.join(lines)


def inline_into_client(client_path, block, check=False):
    """把块写进 client.js 的标记之间；全文件 CRLF，按行拼接避免改动其他行。"""
    target = Path(client_path)
    raw = target.read_bytes().decode('utf-8')
    if '\r\n' not in raw:
        raise SystemExit('client.js 不是 CRLF，先确认换行再内联')
    lines = raw.split('\r\n')
    begin = next((i for i, line in enumerate(lines) if BEGIN_MARK in line), -1)
    end = next((i for i, line in enumerate(lines) if END_MARK in line), -1)
    if begin < 0 or end < 0 or end <= begin:
        raise SystemExit('client.js 里找不到 FREE_ASSET_INDEX 的一对标记，先在常量为它留位置')
    current = lines[begin + 1:end]
    wanted = block.split('\n')
    if check:
        if current != wanted:
            print('不一致：client.js 的 FREE_ASSET_INDEX 与 free/assets.json 不同步', file=sys.stderr)
            return 1
        print('一致：FREE_ASSET_INDEX 已和 free/assets.json 同步')
        return 0
    if current == wanted:
        print('无需改动：FREE_ASSET_INDEX 已是最新')
        return 0
    original = target.read_bytes()
    lines[begin + 1:end] = wanted
    target.write_bytes('\r\n'.join(lines).encode('utf-8'))
    print('已内联：%s（%d 行）' % (target, len(wanted)))
    # 守卫：内联后跑图片需求测试，失败就回滚，避免把“每页几张图”写成 0
    import shutil as _shutil
    import subprocess as _subprocess
    node = _shutil.which('node')
    test = Path(__file__).resolve().parent / 'test_image_need.mjs'
    if node and test.exists():
        result = _subprocess.run([node, str(test)], capture_output=True, text=True, encoding='utf-8')
        if result.returncode != 0:
            target.write_bytes(original)
            tail = (result.stdout or result.stderr or '').strip().splitlines()[-3:]
            raise SystemExit('内联校验失败，已回滚 client.js：' + ' / '.join(tail))
        print('内联校验：test_image_need 通过')
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='')
    parser.add_argument('--inline', default='', help='把紧凑索引写进这个 client.js 的标记之间')
    parser.add_argument('--check', action='store_true', help='只比对 client.js 是否与素材清单同步')
    parser.add_argument('--images', action='store_true', help='重新统计每个素材每页的图片形状数（慢，开 35 个 pptx）')
    args = parser.parse_args()

    cached_images = load_cached_images(args.out or 'free/assets.json') if not args.images else {}
    if args.images:
        print('统计每页图片数（35 个素材，可能 1–3 分钟）…')
    catalog = json.loads((MATERIALS / '_catalog.json').read_text(encoding='utf-8'))
    categories = {name: [] for name in ('开场', '目录', '内容', '结尾', '整套')}
    materials = {}

    for item in catalog:
        name = item['effect']
        folder = MATERIALS / name
        if not folder.exists():
            continue
        info = {}
        data_file = folder / 'materials.json'
        if data_file.exists():
            info = json.loads(data_file.read_text(encoding='utf-8'))
        category = CATEGORY.get(item['kind'], '内容')
        source = folder / 'source.pptx'
        if args.images:
            images = count_pictures(source)
            print('  %-24s %s' % (name, images if images is not None else '读不到源文件'))
        else:
            images = cached_images.get(name)
        shot_dir, shots, shot_ext = scan_shots(name)
        entry = {
            'name': name,
            'kind': item['kind'],
            'pages': item['pages'],
            'previewDir': '_materials/%s/preview' % name,
            'images': images,
            'shotDir': 'previews/%s' % name,
            'shots': shots,
            'shotExt': shot_ext,
            'units': [{'type': u['type'], 'pages': u['pagesText']} for u in item['units']],
            'pageRule': info.get('pageRule'),
            'dynamic': dynamic_info(name, folder, item['pages']),
            'needsBridge': (info.get('units') or [{}])[0].get('needsBridge'),
            'spliceHint': (info.get('units') or [{}])[0].get('spliceHint'),
        }
        if entry['dynamic']['rule'] == 'fixed' and isinstance(images, list) and any((n or 0) > 0 for n in images):
            entry['dynamic']['imageBuilder'] = 'refill_images.py'
        categories[category].append(entry)
        materials[name] = entry

    palettes = []
    if PALETTES.exists():
        data = json.loads(PALETTES.read_text(encoding='utf-8'))
        for key, value in data.get('palettes', {}).items():
            palettes.append({
                'id': key,
                'name': value.get('name'),
                'primary': value.get('primary'),
                'light': value.get('light'),
                'ink': value.get('ink'),
            })

    payload = {'categories': categories, 'palettes': palettes, 'materials': materials,
               'counts': {k: len(v) for k, v in categories.items()}}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
        print('写入:', args.out)
        print('分类数量:', payload['counts'])
    if args.inline:
        return inline_into_client(args.inline, render_index_js(payload), check=args.check)
    if not args.out:
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
