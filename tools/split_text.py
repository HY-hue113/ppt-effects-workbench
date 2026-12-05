# -*- coding: utf-8 -*-
"""把一份文本文档按目标页数拆成若干段。

用法：
  python split_text.py --file "C:\\path\\notes.docx" --pages 8

输出 JSON：
  {ok, source, pages:[{page, chars, text}], totalChars, warnings}
"""
import argparse
import json
import re
from pathlib import Path


def read_docx(path: Path):
    from docx import Document
    document = Document(str(path))
    blocks = []
    for paragraph in document.paragraphs:
        text = (paragraph.text or '').strip()
        if not text:
            continue
        style = ((paragraph.style.name if paragraph.style else '') or '').lower()
        heading = style.startswith('heading') or style.startswith('标题')
        blocks.append({'text': text, 'heading': heading})
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                value = cell.text.strip()
                if value and (not cells or cells[-1] != value):
                    cells.append(value)
            if cells:
                blocks.append({'text': ' | '.join(cells), 'heading': False})
    return blocks


def read_plain(path: Path):
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    blocks = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        heading = bool(re.match(r'^\s*#{1,3}\s+', line))
        blocks.append({'text': line.strip(), 'heading': heading})
    return blocks


def split_long_blocks(blocks, limit=600):
    """把超长段落按句号/问号/分号切成不超过 limit 字的块，避免整段塞一页。"""
    result = []
    for block in blocks:
        value = block["text"]
        if len(value) <= limit:
            result.append(block)
            continue
        sentences = re.split(r"(?<=[。！？；\n])", value)
        chunk = ""
        for sentence in sentences:
            if not sentence:
                continue
            if chunk and len(chunk) + len(sentence) > limit:
                result.append({"text": chunk.strip(), "heading": False})
                chunk = sentence
            else:
                chunk += sentence
        if chunk.strip():
            result.append({"text": chunk.strip(), "heading": False})
    return result


def split_blocks(blocks, pages):
    if pages <= 1:
        return [blocks]
    usable = split_long_blocks([b for b in blocks if b['text'].strip()])
    if not usable:
        return [[] for _ in range(pages)]
    total = sum(len(b['text']) for b in usable)
    result = []
    start = 0
    remaining = total
    remaining_pages = pages
    for page_index in range(pages):
        if page_index == pages - 1:
            result.append(usable[start:])
            break
        if start >= len(usable):
            result.append([])
            remaining_pages -= 1
            continue
        target = remaining / max(1, remaining_pages)
        take = 0
        acc = 0
        while start + take < len(usable):
            block = usable[start + take]
            acc += len(block['text'])
            take += 1
            left_blocks = len(usable) - (start + take)
            if left_blocks < remaining_pages - 1:
                break
            if acc >= target:
                # 到目标字数就断；只有下一段是标题且还差得不多时才带上
                break
                break

        if take == 0:
            take = 1
        # 标题不能落在页尾：把紧随其后的正文一起带到本页。
        if usable[start + take - 1]['heading'] and start + take < len(usable):
            take += 1
        result.append(usable[start:start + take])
        for block in usable[start:start + take]:
            remaining -= len(block['text'])
        start += take
        remaining_pages -= 1

    # 确保恰好 pages 段；不足补空，过多并入最后一段。
    if len(result) > pages:
        result = result[:pages - 1] + [sum(result[pages - 1:], [])]
    while len(result) < pages:
        result.append([])
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--file', required=True)
    parser.add_argument('--pages', type=int, required=True)
    args = parser.parse_args()
    path = Path(args.file)
    pages = max(1, min(80, args.pages))
    if not path.is_file():
        print(json.dumps({'ok': False, 'error': '文件不存在：' + str(path)}, ensure_ascii=False))
        return 1
    suffix = path.suffix.lower()
    warnings = []
    if suffix == '.docx':
        blocks = read_docx(path)
    elif suffix in ('.txt', '.md', '.markdown'):
        blocks = read_plain(path)
    elif suffix == '.doc':
        print(json.dumps({
            'ok': False,
            'error': '.doc 不能直接读取，请先另存为 .docx 或 .txt',
        }, ensure_ascii=False))
        return 1
    else:
        print(json.dumps({'ok': False, 'error': '不支持的文件类型：' + suffix}, ensure_ascii=False))
        return 1
    if not blocks:
        print(json.dumps({'ok': False, 'error': '文档没有可读取的正文'}, ensure_ascii=False))
        return 1
    chunks = split_blocks(blocks, pages)
    result = []
    for index, chunk in enumerate(chunks):
        text = '\n\n'.join(block['text'] for block in chunk).strip()
        if not text:
            warnings.append('第 %d 页没有分到正文' % (index + 1))
        result.append({'page': index + 1, 'chars': len(text), 'text': text})
    print(json.dumps({
        'ok': True,
        'source': str(path),
        'pages': result,
        'totalChars': sum(item['chars'] for item in result),
        'warnings': warnings,
    }, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
