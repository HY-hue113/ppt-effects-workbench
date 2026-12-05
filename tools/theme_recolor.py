# -*- coding: utf-8 -*-
"""按配色重设主题色（accent1-6 / dk2 / lt2 / hlink），并同步替换幻灯片里写死的旧强调色。

用法：python theme_recolor.py <deck.pptx> --primary 183A6A --secondary 8B9CB4 --out out.pptx
"""
import argparse
import re
import zipfile
from pathlib import Path

OLD_ACCENTS = ['4472C4', 'ED7D31', 'A5A5A5', 'FFC000', '5B9BD5', '70AD47', '44546A', 'E7E6E6', '0563C1']


def mix(hex_color, other, ratio):
    a = [int(hex_color[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(other[i:i + 2], 16) for i in (0, 2, 4)]
    return ''.join('%02X' % round(a[i] * (1 - ratio) + b[i] * ratio) for i in range(3))


def scheme(primary, secondary):
    return {
        'accent1': primary.upper(),
        'accent2': secondary.upper(),
        'accent3': mix(primary, 'FFFFFF', 0.62),
        'accent4': mix(secondary, 'FFFFFF', 0.55),
        'accent5': mix(primary, '000000', 0.32),
        'accent6': mix(secondary, '000000', 0.25),
        'dk2': mix(primary, '000000', 0.15),
        'lt2': mix(primary, 'FFFFFF', 0.88),
        'hlink': primary.upper(),
    }


def patch_theme(xml, colors):
    for name, value in colors.items():
        xml = re.sub(r'(<a:%s>\s*<a:srgbClr val=")[0-9A-Fa-f]{6}(")' % name,
                     lambda m: m.group(1) + value + m.group(2), xml)
    return xml


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('deck')
    parser.add_argument('--primary', required=True)
    parser.add_argument('--secondary', required=True)
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    colors = scheme(args.primary, args.secondary)
    old_new = {}
    mapping = [('4472C4', colors['accent1']), ('ED7D31', colors['accent2']),
               ('FFC000', colors['accent4']), ('5B9BD5', colors['accent3']),
               ('70AD47', colors['accent6']), ('A5A5A5', colors['accent3'])]
    for old, new in mapping:
        old_new[old.upper()] = new

    src = Path(args.deck)
    out = Path(args.out) if args.out else src.with_name(src.stem + '-recolored.pptx')
    replaced_slide_colors = 0
    themed = 0

    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            name = item.filename
            if name.startswith('ppt/theme/') and name.endswith('.xml'):
                text = data.decode('utf-8', 'ignore')
                text = patch_theme(text, colors)
                data = text.encode('utf-8')
                themed += 1
            elif name.startswith('ppt/slides/slide') and name.endswith('.xml'):
                text = data.decode('utf-8', 'ignore')
                for old, new in old_new.items():
                    if old in text.upper():
                        before = text
                        text = re.sub(r'(?i)' + old, new, text)
                        if text != before:
                            replaced_slide_colors += text.count(new)
                data = text.encode('utf-8')
            zout.writestr(item, data)

    print('已重设主题：', out)
    print('主题文件 %d 个 ｜ 写死颜色替换 %d 处' % (themed, replaced_slide_colors))
    print('配色：', colors)


if __name__ == '__main__':
    main()
