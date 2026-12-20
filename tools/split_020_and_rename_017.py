# -*- coding: utf-8 -*-
"""按用户指示处理 010 / 017 / 020：

- 010 暗红塔影：不拆素材，仅登记「整套专用」
- 017 纵横导航栏 → 内容-纵横导航
- 020 照片接力转场：P1-3 → 开场-开门动画；P17-18 → 结尾-开门动画；其余丢弃
"""
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

MATERIALS = resolve_lib('effects/_materials')


def keep_pages(src_pptx, dst_pptx, pages):
    deck = Presentation(str(src_pptx))
    xml = deck.slides._sldIdLst
    ids = list(xml)
    keep = [ids[p - 1] for p in pages if 1 <= p <= len(ids)]
    for element in list(xml):
        if element in keep:
            continue
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        deck.part.drop_rel(rid)
        xml.remove(element)
    for element in keep:
        xml.remove(element)
    for element in keep:
        xml.append(element)
    deck.save(str(dst_pptx))
    return len(keep)


def write_manifest(folder, name, source_effect, extra=None):
    manifest = {
        'effect': name,
        'name': name,
        'sourceEffect': source_effect,
        'source': str(folder / 'source.pptx'),
        'copy': str(folder / 'source.pptx'),
        'pages': len(Presentation(str(folder / 'source.pptx')).slides),
    }
    if extra:
        manifest.update(extra)
    (folder / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                          encoding='utf-8')


def main():
    # 017 改名
    src = MATERIALS / '017_纵横导航栏'
    dst = MATERIALS / '内容-纵横导航'
    if src.exists():
        if dst.exists():
            shutil.rmtree(dst)
        src.rename(dst)
        write_manifest(dst, '内容-纵横导航', '017_纵横导航栏')
        print('017_纵横导航栏 → 内容-纵横导航')

    # 020 拆两段
    src020 = MATERIALS / '020_照片接力转场'
    if src020.exists():
        opener = MATERIALS / '开场-开门动画'
        ending = MATERIALS / '结尾-开门动画'
        for folder in (opener, ending):
            folder.mkdir(parents=True, exist_ok=True)

        count_open = keep_pages(src020 / 'source.pptx', opener / 'source.pptx', [1, 2, 3])
        write_manifest(opener, '开场-开门动画', '020_照片接力转场',
                       {'slice': 'p1-3', 'note': '照片接力的开门段'})

        count_end = keep_pages(src020 / 'source.pptx', ending / 'source.pptx', [17, 18])
        write_manifest(ending, '结尾-开门动画', '020_照片接力转场',
                       {'slice': 'p17-18', 'note': '照片接力的收尾段'})

        shutil.rmtree(src020)
        print('020 拆分：开场-开门动画 %d 页 ｜ 结尾-开门动画 %d 页（中间段已丢弃）'
              % (count_open, count_end))

    print('完成')


if __name__ == '__main__':
    main()
