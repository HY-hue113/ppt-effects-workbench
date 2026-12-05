# -*- coding: utf-8 -*-
"""解析用户 PPT：页数、每页预览图、是否已有文案（给「修改」分区用）。

用法：
  python pptx_outline.py --pptx <文件> --out <输出目录> [--render]

输出 out/outline.json：
{
  "pptx": "...", "pages": 12, "hasText": true,
  "slides": [{"index":1,"preview":"p01.png","texts":3,"sample":"…"}]
}
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--render', action='store_true', help='同时渲染每页预览图')
    args = parser.parse_args()

    deck = Presentation(args.pptx)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    slides = []
    total_text = 0
    for index, slide in enumerate(deck.slides, start=1):
        texts = [sh.text_frame.text.strip()
                 for sh in geo.walk(slide.shapes)
                 if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip()]
        total_text += len(texts)
        slides.append({
            'index': index,
            'preview': 'p%02d.png' % index,
            'texts': len(texts),
            'sample': (texts[0][:20] if texts else ''),
        })

    payload = {
        'pptx': str(Path(args.pptx).resolve()),
        'pages': len(deck.slides),
        'hasText': total_text > 0,
        'textCount': total_text,
        'slides': slides,
    }
    (out_dir / 'outline.json').write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                          encoding='utf-8')

    if args.render:
        subprocess.run([sys.executable, str(HERE / 'render_preview.py'), args.pptx, str(out_dir),
                        '1-%d' % len(deck.slides), '--force'], check=False)

    print('页数 %d ｜ 有文案 %s（%d 段）｜ 输出 %s'
          % (payload['pages'], '是' if payload['hasText'] else '否', payload['textCount'], out_dir))


if __name__ == '__main__':
    main()
