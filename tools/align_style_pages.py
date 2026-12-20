# -*- coding: utf-8 -*-
"""把 styles.json 对齐到「分页参考件」：page=i, name=PREFIX-i, defaultSource=分页文件。

分页件（*-named.pptx）才是一页一版式的权威副本；样式集是多格拼页，只作预览。
"""
import json
import pathlib
from workbench_paths import resolve_lib

BASE = resolve_lib('text-tools')
PLAN = {
    'textbox': ('WF', '文框-分页-52-named.pptx', 52),
    'nav': ('NAV', '导航-分页-40-named.pptx', 40),
    'title': ('TITLE', '标题-分页-100-named.pptx', 100),
}

for kind, (prefix, deck, count) in PLAN.items():
    path = BASE / kind / 'styles.json'
    styles = json.loads(path.read_text(encoding='utf-8'))
    if len(styles) != count:
        print('%s 条目数 %d ≠ %d，跳过' % (kind, len(styles), count))
        continue
    for index, entry in enumerate(styles, start=1):
        entry['page'] = index
        entry['name'] = '%s-%03d' % (prefix, index)
        entry['defaultSource'] = 'reference:%s' % deck
    path.write_text(json.dumps(styles, ensure_ascii=False, indent=1), encoding='utf-8')
    names = [s['name'] for s in styles]
    print('%-8s 对齐完成：条目 %d，唯一名 %d，首=%s 末=%s'
          % (kind, len(styles), len(set(names)), names[0], names[-1]))
