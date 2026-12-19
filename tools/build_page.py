# -*- coding: utf-8 -*-
"""按 page_spec.json 生成一页：图片填满图形框、复制文框/标题/导航原生组合、保存并自检。

用法：
  python tools/build_page.py --spec page_spec.json [--manifest 清单.json] [--no-check]

参数表见 docs/SCAFFOLD_PLAN.md。脚本只负责“按规格拼装”，不做任何文学创作。
"""
import argparse
import copy
import glob
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PX = 9525
PAGE_W, PAGE_H = 1280.0, 720.0
NAV_MIN_THICK = 72.0
HERE = Path(__file__).resolve().parent

# 控制台/管道统一 UTF-8：核对子进程的输出里可能带替换字符，GBK 下 print 会抛 UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:  # noqa: BLE001
    pass
WORKSPACE = HERE.parent.parent
LIBRARY = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
LAYOUT_DECK = LIBRARY / 'layout-tools' / 'reference' / '版式库-参考件-103页.pptx'

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import safe_export  # noqa: E402  成品落盘要走安全导出：手改后另存 -v2、备份、回执

# 样式库里用到、但本机可能没有的字体 → 等价替换
FONT_FALLBACK = {
    '华文宋体': '宋体',
    '华文中宋': '宋体',
    '华文楷体': '楷体',
    '华文行楷': '楷体',
    '华文黑体': '黑体',
    '华文细黑': '微软雅黑',
    '思源宋体': '宋体',
    '思源黑体': '微软雅黑',
    '方正小标宋简体': '宋体',
    'HarmonyOS Sans SC': '微软雅黑',
}
FONT_SAFE = ['微软雅黑', '宋体', '黑体', '楷体', '等线']
# 注册表里存的是英文族名（SimSun / Microsoft YaHei…），中文族名要靠这张表对上
FONT_ALIAS = {
    '宋体': ['simsun'],
    '新宋体': ['nsimsun'],
    '黑体': ['simhei'],
    '楷体': ['kaiti'],
    '仿宋': ['fangsong'],
    '微软雅黑': ['microsoft yahei'],
    '等线': ['dengxian'],
    '华文宋体': ['stsong'],
    '华文中宋': ['stzhongsong'],
    '华文楷体': ['stkaiti'],
    '华文行楷': ['stxingkai'],
    '华文黑体': ['stheiti', 'stxihei'],
    '思源宋体': ['source han serif', 'noto serif cjk'],
    '思源黑体': ['source han sans', 'noto sans cjk'],
    '思源黑体 CN': ['source han sans cn'],
    '思源宋体 CN': ['source han serif cn'],
    '霞鹜文楷': ['lxgw wenkai'],
    'MiSans': ['misans'],
    '阿里巴巴普惠体': ['alibaba puhuiti'],
    'OPPO Sans': ['oppo sans', 'opposans'],
    'EB Garamond': ['eb garamond'],
    '阿里妈妈数黑体': ['alimama shuheiti'],
    '阿里妈妈东方大楷': ['alimama dongfang dakai'],
}
_font_cache = None
FONT_NOTES = []


def _add_registry_fonts(names):
    """读机器级和用户级字体表；用户级字体（思源/霞鹜等）原先会被漏掉。"""
    try:
        import winreg
    except Exception:  # noqa: BLE001
        return
    key_path = r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts'
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        key = None
        try:
            key = winreg.OpenKey(hive, key_path)
            count = winreg.QueryInfoKey(key)[1]
            for index in range(count):
                value_name = winreg.EnumValue(key, index)[0]
                # 注册表值是“微软雅黑 & 微软雅黑 Light (TrueType)”这种：去掉括号，再按 & , 拆开
                base = value_name.split('(')[0]
                for part in base.replace('，', ',').split('&'):
                    for piece in part.split(','):
                        family = piece.strip()
                        if family:
                            names.add(family)
        except Exception:  # noqa: BLE001
            continue
        finally:
            if key is not None:
                try:
                    winreg.CloseKey(key)
                except Exception:  # noqa: BLE001
                    pass


def _add_gdi_fonts(names):
    """GDI 枚举，补上用户目录里已加载、但注册表里不一定有的字体。"""
    try:
        import ctypes
        from ctypes import wintypes
        class LOGFONTW(ctypes.Structure):
            _fields_ = [
                ('lfHeight', ctypes.c_long), ('lfWidth', ctypes.c_long),
                ('lfEscapement', ctypes.c_long), ('lfOrientation', ctypes.c_long),
                ('lfWeight', ctypes.c_long), ('lfItalic', ctypes.c_byte),
                ('lfUnderline', ctypes.c_byte), ('lfStrikeOut', ctypes.c_byte),
                ('lfCharSet', ctypes.c_byte), ('lfOutPrecision', ctypes.c_byte),
                ('lfClipPrecision', ctypes.c_byte), ('lfQuality', ctypes.c_byte),
                ('lfPitchAndFamily', ctypes.c_byte), ('lfFaceName', ctypes.c_wchar * 32),
            ]

        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(LOGFONTW), ctypes.c_void_p,
                            wintypes.DWORD, ctypes.c_void_p)
        def _enum(lpelfe, _lptm, _fonttype, _lparam):
            try:
                names.add(lpelfe.contents.lfFaceName.lstrip('@'))
            except Exception:  # noqa: BLE001
                pass
            return 1

        hdc = ctypes.windll.user32.GetDC(None)
        if not hdc:
            return
        try:
            logfont = LOGFONTW()
            logfont.lfCharSet = 1  # DEFAULT_CHARSET
            ctypes.windll.gdi32.EnumFontFamiliesExW.argtypes = [
                wintypes.HDC, ctypes.POINTER(LOGFONTW), type(_enum), wintypes.LPARAM, wintypes.DWORD,
            ]
            ctypes.windll.gdi32.EnumFontFamiliesExW(hdc, ctypes.byref(logfont), _enum, 0, 0)
        finally:
            ctypes.windll.user32.ReleaseDC(None, hdc)
    except Exception:  # noqa: BLE001
        return


def _face_font_names(handle, offset):
    """读单个字体 face 的 name 表；返回族名/完整名/排版族名。"""
    handle.seek(offset)
    header = handle.read(12)
    if len(header) < 12:
        return set()
    sfnt, table_count, _, _, _ = struct.unpack('>4sHHHH', header)
    if sfnt not in (b'\x00\x01\x00\x00', b'OTTO', b'true', b'typ1'):
        return set()
    directory = handle.read(table_count * 16)
    name_offset = name_length = None
    for index in range(table_count):
        record = directory[index * 16:(index + 1) * 16]
        if len(record) < 16:
            break
        tag, _, table_offset, table_length = struct.unpack('>4sIII', record)
        if tag == b'name':
            name_offset, name_length = table_offset, table_length
            break
    if name_offset is None:
        return set()
    handle.seek(name_offset)
    table = handle.read(name_length)
    if len(table) < 6:
        return set()
    _, count, string_offset = struct.unpack('>HHH', table[:6])
    names = set()
    for index in range(count):
        record = table[6 + index * 12:6 + (index + 1) * 12]
        if len(record) < 12:
            break
        platform, encoding, _language, name_id, length, offset = struct.unpack('>HHHHHH', record)
        if name_id not in (1, 4, 16, 21) or length == 0:
            continue
        raw = table[string_offset + offset:string_offset + offset + length]
        try:
            if (platform == 3 and encoding in (1, 10)) or platform == 0:
                value = raw.decode('utf-16-be', 'ignore')
            elif platform == 1 and encoding == 0:
                value = raw.decode('mac_roman', 'ignore')
            else:
                continue
        except Exception:  # noqa: BLE001
            continue
        value = value.strip('\x00').strip()
        if value:
            names.add(value)
    return names


def _add_user_font_files(names):
    """补用户字体目录里的字体名（注册表/GDI 看不到的思源宋体、MiSans 等）。"""
    try:
        local = os.environ.get('LOCALAPPDATA')
        if not local:
            return
        folder = Path(local) / 'Microsoft' / 'Windows' / 'Fonts'
        if not folder.is_dir():
            return
        for path in folder.iterdir():
            if path.suffix.lower() not in ('.ttf', '.otf', '.ttc', '.otc'):
                continue
            try:
                with path.open('rb') as handle:
                    head = handle.read(12)
                    if len(head) < 12:
                        continue
                    offsets = [0]
                    if head[:4] == b'ttcf':
                        face_count = struct.unpack('>I', head[8:12])[0]
                        raw = handle.read(face_count * 4)
                        offsets = [
                            struct.unpack('>I', raw[index * 4:(index + 1) * 4])[0]
                            for index in range(face_count)
                            if len(raw) >= (index + 1) * 4
                        ]
                    for offset in offsets:
                        names.update(_face_font_names(handle, offset))
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        return


def installed_fonts():
    """本机已装字体的族名集合（HKLM + HKCU 字体表，再补 GDI 枚举）。"""
    global _font_cache
    if _font_cache is not None:
        return _font_cache
    names = set()
    _add_registry_fonts(names)
    _add_gdi_fonts(names)
    _add_user_font_files(names)
    # 中文族名 ← 英文族名
    lowered = [name.lower() for name in names]
    for chinese, english in FONT_ALIAS.items():
        if any(any(token in candidate for candidate in lowered) for token in english):
            names.add(chinese)
    _font_cache = names
    return names


def resolve_font(name, installed=None):
    """返回 (实际使用字体, 替换说明)。没装的字体会被换成等价的安全字体，并明确报出来。"""
    installed = installed if installed is not None else installed_fonts()
    if not name:
        return '', ''
    if not installed or name in installed:
        return name, ''
    mapped = FONT_FALLBACK.get(name)
    if mapped and mapped in installed:
        return mapped, '%s 本机未安装 → 用 %s' % (name, mapped)
    for candidate in FONT_SAFE:
        if candidate in installed:
            return candidate, '%s 本机未安装（无等价映射）→ 用 %s' % (name, candidate)
    return name, '%s 本机未安装，且没有可用的安全字体' % name


def layout_store_dir():
    return Path(os.path.expanduser('~')) / '.dsh' / 'ppt-effects-workbench' / 'layouts'


def custom_layout(layout_id):
    """自建版式：返回 {base, gray, name}；不是 custom 返回 None。"""
    text = str(layout_id or '')
    if not text.startswith('custom-'):
        return None
    file = layout_store_dir() / 'layouts.json'
    if not file.exists():
        return None
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except Exception:
        return None
    for item in data.get('layouts') or []:
        if str(item.get('id')) == text:
            return {'base': str(item.get('base') or ''), 'gray': item.get('gray') or [], 'name': item.get('name') or text}
    return None


def layout_slide(layout_id, deck_path=None):
    """按版式号取页：p18 / L58 / 58；deck_path 可指定其它版式库文件。"""
    from pptx import Presentation
    digits = ''.join(ch for ch in str(layout_id or '') if ch.isdigit())
    if not digits:
        return None
    deck_file = Path(deck_path) if deck_path else LAYOUT_DECK
    if not Path(deck_file).exists():
        return None
    index = int(digits)
    deck = Presentation(str(deck_file))
    if not (1 <= index <= len(deck.slides)):
        return None
    return deck.slides[index - 1]


def is_gray_shape(shape):
    """版式库里的灰色形状：无文字、纯灰实色、面积不小——按约定这是“版式自带装饰”，要保留。"""
    try:
        if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
            return False
        if getattr(shape, 'shape_type', None) == 13:  # 图片
            return False
        if getattr(shape, 'shape_type', None) == 6:  # 组合形状（GROUP）
            return True
        fill = shape.fill
        if fill.type is None:
            return False
        if 'GRADIENT' in str(fill.type):
            return True            # 渐变底板算灰块（p21 那类）
        if 'SOLID' not in str(fill.type):
            return False
        hex_value = str(fill.fore_color.rgb)
        r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
        if max(r, g, b) - min(r, g, b) > 12:  # 不是灰
            return False
        # B 方案：中性色（R≈G≈B，含近白/浅灰/深灰）才算灰块；彩色装饰不参与
        hex_value = str(fill.fore_color.rgb)
        r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
        return max(r, g, b) - min(r, g, b) <= 24
    except Exception:
        return False


def tint_gray(shape, primary_hex, alpha=0.22):
    """把灰块朝当前配色“换色”：保留原本的明暗层次，只掺一点主色。"""
    from pptx.dml.color import RGBColor
    try:
        hex_value = str(shape.fill.fore_color.rgb)
        r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
        pr, pg, pb = int(primary_hex[0:2], 16), int(primary_hex[2:4], 16), int(primary_hex[4:6], 16)
        mixed = RGBColor(
            int(round(r * (1 - alpha) + pr * alpha)),
            int(round(g * (1 - alpha) + pg * alpha)),
            int(round(b * (1 - alpha) + pb * alpha)),
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = mixed
        return True
    except Exception:
        return False


REL_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def strip_rel_refs(element):
    """复制形状时清掉指向源文件的 rel（超链接、图片引用）：留着会让包变成“损坏文件”。"""
    from pptx.oxml.ns import qn
    for tag in ('a:hlinkClick', 'a:hlinkHover', 'a:hlinkMouseOver'):
        for node in element.findall('.//' + qn(tag)):
            if node.getparent() is not None:
                node.getparent().remove(node)
    for node in element.iter():
        for attr in list(node.attrib):
            if attr.startswith(REL_NS):
                del node.attrib[attr]
    return element


def is_neutral_gray(shape):
    """只给中性灰/浅灰换色，别把彩色装饰也染了。"""
    try:
        fill = shape.fill
        if fill.type is None or 'SOLID' not in str(fill.type):
            return False
        hex_value = str(fill.fore_color.rgb)
        r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
        if max(r, g, b) - min(r, g, b) > 24:
            return False
        lum = (r + g + b) / 3.0
        return 0x9a <= lum <= 0xfd
    except Exception:
        return False


def flatten_group(dst_slide, group_shape, primary_hex='', tint_alpha=0.35):
    """把组合拆成独立形状贴到幻灯片上（保持绝对位置/尺寸），返回 (新增数, 换色数, 是否成功)。

    含图片的组合不拆（图片需要 rel 引用，拆了会坏），返回 (0, 0, False)。
    """
    try:
        from pptx.oxml.ns import qn
        xfrm = group_shape._element.grpSpPr.xfrm
        ch_off_x = float(xfrm.chOff.x)
        ch_off_y = float(xfrm.chOff.y)
        ch_ext_x = float(xfrm.chExt.cx) or 1.0
        ch_ext_y = float(xfrm.chExt.cy) or 1.0
        grp_x = float(group_shape.left)
        grp_y = float(group_shape.top)
        sx = float(group_shape.width) / ch_ext_x
        sy = float(group_shape.height) / ch_ext_y
        children = list(group_shape.shapes)
        if not children:
            return 0, 0, False
        if any(child._element.tag == qn('p:pic') for child in children):
            return 0, 0, False      # 含图片：不拆，保持原样
        added = 0
        tinted = 0
        for child in children:
            element = strip_rel_refs(copy.deepcopy(child._element))
            # 子形状坐标是“组坐标系”，换算到页面绝对坐标
            abs_x = grp_x + (float(child.left) - ch_off_x) * sx
            abs_y = grp_y + (float(child.top) - ch_off_y) * sy
            abs_w = float(child.width) * sx
            abs_h = float(child.height) * sy
            for xfrm_el in element.iter(qn('a:xfrm')):
                off = xfrm_el.find(qn('a:off'))
                ext = xfrm_el.find(qn('a:ext'))
                if off is not None:
                    off.set('x', str(int(round(abs_x))))
                    off.set('y', str(int(round(abs_y))))
                if ext is not None:
                    ext.set('cx', str(max(1, int(round(abs_w)))))
                    ext.set('cy', str(max(1, int(round(abs_h)))))
                break
            dst_slide.shapes._spTree.append(element)
            added += 1
            if primary_hex:
                clone = dst_slide.shapes[-1]
                if is_neutral_gray(clone) and tint_gray(clone, primary_hex, tint_alpha):
                    tinted += 1
        return added, tinted, added > 0
    except Exception:
        return 0, 0, False


def reembed_blips(dst_slide, element, source_part):
    """复制后把 a:blip 引用的图片重新嵌入目标页，避免 rel 断裂导致的导出失败。"""
    from pptx.oxml.ns import qn
    count = 0
    for blip in element.iter(qn('a:blip')):
        r_id = blip.get(qn('r:embed'))
        if not r_id:
            continue
        try:
            image_part = source_part.related_part(r_id)
            blob = image_part.blob
            _new_part, new_rid = dst_slide.part.get_or_add_image_part(io.BytesIO(blob))
            blip.set(qn('r:embed'), new_rid)
            count += 1
        except Exception:
            continue
    return count


LAYOUT_PLACEHOLDER_WORDS = {'标题', '小标题', '正文', '序号', '标签', '装饰文字'}


def clear_layout_text(shape):
    """清掉版式形状自带的占位词/logo 文案（只用于复制进来的版式形状）。"""
    try:
        if not getattr(shape, 'has_text_frame', False):
            return False
        text = shape.text_frame.text.strip()
        if not text:
            return False
        head = text.split('\n')[0].strip()
        upper = text.upper()
        if head in LAYOUT_PLACEHOLDER_WORDS or upper.startswith('YOUR LOGO') or '单击此处' in text:
            shape.text_frame.text = ''
            return True
    except Exception:
        return False
    return False


def copy_layout(dst_slide, src_slide, hide_placeholders=False, primary_hex='', tint_alpha=0.35, deco_rects=None, gray_marks=None):
    """复制版式页。

    deco_rects：槽位里 role=装饰 的区域。有装饰标记时——命中的灰块保留并换色，
    其余灰块按占位处理删掉；没有装饰标记时保守起见全部保留换色。
    """
    """把版式页的底图/装饰形状复制到目标页（图片重新嵌入，避免 rels 指向源文件）。"""
    from pptx.oxml.ns import qn
    if src_slide is None:
        return 0
    # 背景
    try:
        bg = src_slide._element.find(qn('p:cSld')).find(qn('p:bg'))
        if bg is not None:
            target_csld = dst_slide._element.find(qn('p:cSld'))
            if target_csld.find(qn('p:bg')) is None:
                target_csld.insert(0, copy.deepcopy(bg))
    except Exception:
        pass

    copied = 0
    skipped = 0
    tinted = 0
    keep_needed = bool(deco_rects)

    def marked_as_decoration(shape):
        """灰块是否落在被标记为“装饰”的槽位里（占自身面积 ≥50%）。"""
        if not deco_rects:
            return False
        try:
            box = (float(shape.left) / PX, float(shape.top) / PX,
                   float(shape.width) / PX, float(shape.height) / PX)
        except Exception:
            return False
        area = max(1.0, box[2] * box[3])
        for rect in deco_rects:
            left = max(box[0], float(rect.get('x') or 0))
            top = max(box[1], float(rect.get('y') or 0))
            right = min(box[0] + box[2], float(rect.get('x') or 0) + float(rect.get('w') or 0))
            bottom = min(box[1] + box[3], float(rect.get('y') or 0) + float(rect.get('h') or 0))
            if right <= left or bottom <= top:
                continue
            if (right - left) * (bottom - top) / area >= 0.5:
                return True
        return False

    # 灰块标记：优先进“形状序号”（版式编辑器导出的新数据），
    # 老数据没有 index 时按 bbox 兜底匹配（中心点落在框内 + 面积接近）。
    mark_by_index = {}
    rect_marks = []
    for entry in gray_marks or []:
        mark = str(entry.get('mark') or '')
        if not mark:
            continue
        if entry.get('index') is not None:
            try:
                mark_by_index[int(entry.get('index'))] = mark
                continue
            except Exception:
                pass
        try:
            rect_marks.append((float(entry.get('x') or 0), float(entry.get('y') or 0),
                               float(entry.get('w') or 0), float(entry.get('h') or 0), mark))
        except Exception:
            continue

    def mark_for_shape(shape, index):
        if index in mark_by_index:
            return mark_by_index[index]
        try:
            bx = float(shape.left) / PX
            by = float(shape.top) / PX
            bw = float(shape.width) / PX
            bh = float(shape.height) / PX
        except Exception:
            return ''
        best_mark = ''
        best_key = (0.0, 0.0)
        for rx, ry, rw, rh, mark in rect_marks:
            ix = max(0.0, min(bx + bw, rx + rw) - max(bx, rx))
            iy = max(0.0, min(by + bh, ry + rh) - max(by, ry))
            inter = ix * iy
            if inter <= 0:
                continue
            ratio = inter / max(1.0, bw * bh)   # 灰块被选框覆盖的比例
            # 同样覆盖比例时，面积小的选框更具体（大框里的小装饰块优先跟小框走）
            key = (round(ratio, 4), -max(1.0, rw * rh))
            if key > best_key:
                best_key = key
                best_mark = mark
        return best_mark if best_key[0] >= 0.5 else ''

    for shape_index, shape in enumerate(src_slide.shapes):
        element = shape._element
        gray = is_gray_shape(shape)
        index_mark = mark_for_shape(shape, shape_index)
        if gray and index_mark == '占位':
            skipped += 1
            continue
        if gray and index_mark == '装饰':
            # 明确标成装饰：保留并换色
            keep_needed = True
            deco_rects = deco_rects or []
            deco_rects.append({'x': float(shape.left) / PX, 'y': float(shape.top) / PX,
                               'w': float(shape.width) / PX, 'h': float(shape.height) / PX})
        if gray:
            if hide_placeholders:
                skipped += 1
                continue
            # 没标的灰块默认保留（只有明确标成“占位”才删），避免“没点就全没了”

        if element.tag == qn('p:pic'):
            # 图片重新嵌入，位置沿用原框
            try:
                blob = shape.image.blob
                dst_slide.shapes.add_picture(io.BytesIO(blob), int(shape.left), int(shape.top),
                                             int(shape.width), int(shape.height))
                copied += 1
            except Exception:
                pass
            continue
        try:
            if gray and index_mark == '装饰' and getattr(shape, 'shape_type', None) == 6:
                # 组合：先拆后换（内部中性灰子形状按配色换色）
                added, group_tinted, ok = flatten_group(dst_slide, shape, primary_hex, tint_alpha)
                if ok:
                    copied += added
                    tinted += group_tinted
                    continue
            element = copy.deepcopy(element)
            dst_slide.shapes._spTree.append(element)
            reembed_blips(dst_slide, element, src_slide.part)
            strip_rel_refs(element)
            # 内容文字现在是独立文本框，复制进来的版式形状里的占位词可以安全清掉
            clear_layout_text(dst_slide.shapes[-1])
            copied += 1
            # 灰块按当前配色换色（约定：灰/黑形状是版式装饰，保留并换色，压在内容下面）
            if gray and primary_hex:
                clone = dst_slide.shapes[-1]
                if is_neutral_gray(clone) and tint_gray(clone, primary_hex, tint_alpha):
                    tinted += 1
        except Exception:
            pass
    return copied, skipped, tinted


def emu(value):
    return int(round(float(value) * PX))


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def latest_manifest():
    files = sorted(glob.glob(str(WORKSPACE / 'free' / 'manifests' / 'material-manifest-*.json')), key=os.path.getmtime)
    return files[-1] if files else ''


def find_part(manifest, page_index, kind, style_id):
    pages = manifest.get('buildPages') or []
    page = next((item for item in pages if int(item.get('index') or 0) == int(page_index)), None)
    if page is None:
        page = pages[page_index - 1] if page_index >= 1 and len(pages) >= page_index else {}
    for part in page.get('parts') or []:
        if part.get('kind') != kind:
            continue
        if style_id and style_id not in (part.get('id'), part.get('name')):
            continue
        return part
    return None


def group_affine(group):
    """组合：子坐标 → 幻灯片坐标 的仿射参数 (ox, oy, sx, sy, cx, cy)。"""
    try:
        xfrm = group._element.grpSpPr.xfrm
        off, ext, ch_off, ch_ext = xfrm.off, xfrm.ext, xfrm.chOff, xfrm.chExt
        if None in (off, ext, ch_off, ch_ext):
            return None
        sx = (ext.cx / ch_ext.cx) if ch_ext.cx else 1.0
        sy = (ext.cy / ch_ext.cy) if ch_ext.cy else 1.0
        return (off.x, off.y, sx, sy, ch_off.x, ch_off.y)
    except Exception:
        return None


def abs_rect(group, child):
    """组合内某个子形状在幻灯片上的矩形（EMU）。"""
    mapping = group_affine(group)
    left, top = float(child.left), float(child.top)
    width, height = float(child.width), float(child.height)
    if mapping is None:
        return left, top, width, height
    ox, oy, sx, sy, cx, cy = mapping
    return (ox + (left - cx) * sx, oy + (top - cy) * sy, width * sx, height * sy)


def style_text_frame(group):
    """挑样式组合里“最像正文”的文本框：面积最大、且有文字的那个。"""
    candidates = [child for child in walk_text_shapes(group) if child.text_frame.text.strip()]
    if not candidates:
        candidates = [child for child in walk_text_shapes(group)]
    if not candidates:
        return None
    return max(candidates, key=lambda child: float(child.width) * float(child.height))


def apply_run_style(run, frame, size, font):
    """字体字号按 defaults；颜色/行距尽量沿用样式里的第一个 run。"""
    from pptx.util import Pt
    run.font.size = Pt(size)
    if font:
        run.font.name = font
    source_run = None
    for para in frame.text_frame.paragraphs:
        for item in para.runs:
            source_run = item
            break
        if source_run:
            break
    if source_run is not None:
        try:
            if source_run.font.color and source_run.font.color.type is not None:
                run.font.color.rgb = source_run.font.color.rgb
        except Exception:
            pass
        try:
            run.font.bold = source_run.font.bold
        except Exception:
            pass


def walk_text_shapes(shape, depth=0):
    out = []
    if depth > 6:
        return out
    if getattr(shape, 'has_text_frame', False):
        out.append(shape)
    if getattr(shape, 'shape_type', None) == 6:
        for child in shape.shapes:
            out.extend(walk_text_shapes(child, depth + 1))
    return out


def source_group(part):
    from pptx import Presentation
    style = part.get('style') or {}
    deck_path = style.get('sourcePptx')
    page = int(style.get('page') or 0)
    if not deck_path or not os.path.exists(deck_path) or page < 1:
        raise SystemExit('样式缺少 sourcePptx/page：%s' % part.get('id'))
    deck = Presentation(str(deck_path))
    slide = deck.slides[page - 1]
    groups = [shape for shape in slide.shapes if shape.shape_type == 6]
    if not groups:
        raise SystemExit('样式页没有组合：%s p%s' % (part.get('id'), page))
    name = style.get('shapeName')
    for group in groups:
        if name and group.name == name:
            return group
    if len(groups) == 1:
        return groups[0]
    return groups[0]


LABEL_PATTERN = ('01 文本', '文本')


def body_frames(group):
    """样式里“像正文”的文本框：原本有文字、且不是“01 文本/02 文本”这类带序号的装饰标签，按从上到下排序。"""
    import re
    candidates = []
    for frame in walk_text_shapes(group):
        value = frame.text_frame.text.strip()
        if not value:
            continue
        if re.fullmatch(r'\d{1,2}\s*文本', value):
            continue
        candidates.append(frame)
    candidates.sort(key=lambda item: (int(item.top), int(item.left)))
    return candidates


def fit_frame_text(frame, text, size, font, min_size=9.0, line_factor=1.28):
    """把一段文字塞进这个文本框：关掉“自动缩放”，放不下就按行数估、逐步缩字号。"""
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Pt
    try:
        frame.text_frame.word_wrap = True
        frame.text_frame.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    try:
        # 留出内边距与安全余量，避免文字贴边被裁
        width_pt = float(frame.width) / 12700.0 * 0.92
        height_pt = float(frame.height) / 12700.0 * 0.90
    except Exception:
        return float(size)
    if width_pt <= 0 or height_pt <= 0:
        return float(size)

    def needed(current):
        chars_per_line = max(1.0, width_pt / max(1.0, current))
        lines = 0
        for line in str(text).split('\n'):
            lines += max(1, int((len(line) + chars_per_line - 1) // chars_per_line))
        return lines * current * line_factor

    fitted = float(size)
    while fitted > min_size and needed(fitted) > height_pt * 0.98:
        fitted -= 0.5
    return fitted


def place_group(slide, part, slot, text, lines=None, mode='block'):
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Pt
    group = strip_rel_refs(copy.deepcopy(source_group(part)._element))
    slide.shapes._spTree.append(group)
    shape = slide.shapes[-1]
    shape.left, shape.top = emu(slot['x']), emu(slot['y'])
    shape.width, shape.height = emu(slot['w']), emu(slot['h'])

    defaults = part.get('defaults') or {}
    size = float(defaults.get('sizePt') or 12)
    font, font_note = resolve_font(defaults.get('font') or '')
    if font_note:
        FONT_NOTES.append(font_note)
    payload = [str(line) for line in (lines if lines is not None else [text])] or ['']
    # 单文本框样式：把它的文本框撑满整个槽位（否则样式自带的一行高会把字压到 9pt）
    try:
        frames = body_frames(shape)
        if mode == 'block' and len(frames) == 1:
            from pptx.util import Emu
            group_el = shape._element
            grp = group_el.grpSpPr.xfrm
            frame_shape = frames[0]
            off = frame_shape._element.spPr.xfrm
            off.off.x = int(grp.chOff.x)
            off.off.y = int(grp.chOff.y)
            off.ext.cx = int(grp.chExt.cx)
            off.ext.cy = int(grp.chExt.cy)
    except Exception:
        pass
    # 样式组里自带的占位文字（正文/标题等）先清掉，避免成品里残留
    for frame in walk_text_shapes(shape):
        try:
            if frame.text_frame.text.strip() in ('标题', '小标题', '正文', '序号', '标签'):
                frame.text_frame.text = ''
        except Exception:
            pass
    # 关掉样式里的“自动调整大小”，否则 PowerPoint 会把形状撑大（视觉上就压到别的框上）
    for frame in walk_text_shapes(shape):
        try:
            frame.text_frame.word_wrap = True
            frame.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        except Exception:
            pass
    shrunk_note = []

    # rows 模式：文字多行、样式里也有多个正文位时，逐行填进各自的行位（更像原设计）
    if mode == 'rows' and len(payload) > 1:
        targets = body_frames(shape)
        if len(targets) >= len(payload):
            for frame in walk_text_shapes(shape):
                frame.text_frame.text = ''
            for index, value in enumerate(payload):
                frame = targets[index]
                frame.text_frame.text = value
                fitted = fit_frame_text(frame, value, size, font)
                if fitted < size - 0.01:
                    shrunk_note.append(round(fitted, 1))
                for para in frame.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.size = Pt(fitted)
                        if font:
                            run.font.name = font
            if shrunk_note:
                FONT_NOTES.append('%s 按框高缩字号到 %spt' % (slot.get('role') or '文框', min(shrunk_note)))
            return shape

    # A1：样式只负责“长相”，正文单独放一块——清空样式自带占位文字，
    # 在样式里最大的那个文本框的位置放一块新正文（字体字号颜色沿用样式）。
    body = style_text_frame(shape)
    body_rect = abs_rect(shape, body) if body is not None else (
        emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
    for frame in walk_text_shapes(shape):
        frame.text_frame.text = ''

    box = slide.shapes.add_textbox(int(body_rect[0]), int(body_rect[1]), int(body_rect[2]), int(body_rect[3]))
    box.text_frame.word_wrap = True
    block_text = '\n'.join(payload)
    block_size = fit_frame_text(box, block_text, size, font)
    if block_size < size - 0.01:
        FONT_NOTES.append('文框按框高缩字号到 %spt' % round(block_size, 1))
    for index, value in enumerate(payload):
        paragraph = box.text_frame.paragraphs[0] if index == 0 else box.text_frame.add_paragraph()
        paragraph.text = str(value)
        for run in paragraph.runs:
            run.font.size = Pt(block_size)
            if font:
                run.font.name = font
            apply_run_style(run, body if body is not None else box, block_size, font)
    return shape


def recolor_material(shapes, hex_value, keep_neutral=False):
    """把素材（含组合内部）里“有彩色填充”的形状改成指定颜色；keep_neutral=True 时中性灰不动。"""
    from pptx.dml.color import RGBColor
    if not hex_value:
        return 0
    target = RGBColor.from_string(str(hex_value).upper())
    painted = 0

    def visit(shape):
        nonlocal painted
        try:
            if shape.shape_type == 6:
                for child in shape.shapes:
                    visit(child)
                return
        except Exception:
            pass
        try:
            fill = shape.fill
            if fill.type is None or 'SOLID' not in str(fill.type):
                return
            rgb = str(fill.fore_color.rgb)
            r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
            sat = max(r, g, b) - min(r, g, b)
            if keep_neutral and sat <= 16:
                return
            if sat <= 16 and max(r, g, b) > 240:
                return                      # 近白底不动
            fill.fore_color.rgb = target
            painted += 1
        except Exception:
            return

    for shape in shapes:
        visit(shape)
    return painted


def paint_runs(shapes, hex_value):
    """把给定形状（含组合子形状）里所有文字 run 改成指定颜色。"""
    from pptx.dml.color import RGBColor
    if not hex_value:
        return 0
    painted = 0
    for shape in shapes:
        for frame in walk_text_shapes(shape):
            for para in frame.text_frame.paragraphs:
                for run in para.runs:
                    if not run.text:
                        continue
                    try:
                        run.font.color.rgb = RGBColor.from_string(str(hex_value).upper())
                        painted += 1
                    except Exception:
                        continue
    return painted


def place_plain_text(slide, part, slot, text, lines=None):
    """标题按 B2：只要样式的文字格式，不要装饰；直接放一块文本框在标题槽里。"""
    defaults = part.get('defaults') or {}
    size = float(defaults.get('sizePt') or 32)
    font, font_note = resolve_font(defaults.get('font') or '')
    if font_note:
        FONT_NOTES.append(font_note)
    group = source_group(part)
    frame = style_text_frame(group)
    box = slide.shapes.add_textbox(emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
    box.text_frame.word_wrap = True
    payload = lines if lines is not None else [text]
    payload = [line for line in payload] or ['']
    for index, value in enumerate(payload):
        paragraph = box.text_frame.paragraphs[0] if index == 0 else box.text_frame.add_paragraph()
        paragraph.text = str(value)
        for run in paragraph.runs:
            apply_run_style(run, frame if frame is not None else box, size, font)
    return box


FIT_TOLERANCE = 0.15


def fit_picture(slide, image_path, slot, bg_hex='', mode='auto'):
    """按“保完整”策略放图。

    - 宽高比差异 ≤ FIT_TOLERANCE：轻微不匹配 → 居中裁剪（cover），不变形；
    - 差异更大：改为等比 contain，空出的边用底色块补齐，保证图不被裁掉。
    返回 (shape, decision)；decision ∈ {'cover', 'contain'}。
    """
    from PIL import Image
    from pptx.util import Emu
    with Image.open(image_path) as image:
        src_ratio = image.width / float(image.height or 1)
    slot_ratio = float(slot['w']) / float(slot['h'] or 1)
    crop = 0.0
    if src_ratio >= slot_ratio:
        crop = (1 - slot_ratio / src_ratio) / 2
    else:
        crop = (1 - src_ratio / slot_ratio) / 2

    use_contain = mode == 'contain' or (mode == 'auto' and crop > FIT_TOLERANCE)
    if not use_contain:
        picture = slide.shapes.add_picture(str(image_path), emu(slot['x']), emu(slot['y']),
                                           emu(slot['w']), emu(slot['h']))
        if src_ratio > slot_ratio:
            picture.crop_left = crop
            picture.crop_right = crop
        elif src_ratio < slot_ratio:
            picture.crop_top = crop
            picture.crop_bottom = crop
        return picture, 'cover'

    # contain：等比缩到框内，居中；四周补底色块（若给了颜色）
    width = float(slot['w'])
    height = float(slot['h'])
    if src_ratio >= slot_ratio:
        draw_w, draw_h = width, width / src_ratio
    else:
        draw_h, draw_w = height, height * src_ratio
    left = float(slot['x']) + (width - draw_w) / 2
    top = float(slot['y']) + (height - draw_h) / 2
    if bg_hex:
        try:
            from pptx.enum.shapes import MSO_SHAPE
            from pptx.dml.color import RGBColor
            band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, emu(slot['x']), emu(slot['y']),
                                          emu(width), emu(height))
            band.fill.solid()
            band.fill.fore_color.rgb = RGBColor.from_string(str(bg_hex).lstrip('#').upper())
            band.line.fill.background()
        except Exception:
            pass
    picture = slide.shapes.add_picture(str(image_path), emu(left), emu(top), emu(draw_w), emu(draw_h))
    return picture, 'contain'


def cover_picture(slide, image_path, slot):
    from pptx.util import Emu
    from PIL import Image
    with Image.open(image_path) as image:
        src_ratio = image.width / float(image.height or 1)
    slot_ratio = float(slot['w']) / float(slot['h'] or 1)
    picture = slide.shapes.add_picture(str(image_path), emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
    if src_ratio > slot_ratio:
        crop = (1 - slot_ratio / src_ratio) / 2
        picture.crop_left = crop
        picture.crop_right = crop
    elif src_ratio < slot_ratio:
        crop = (1 - src_ratio / slot_ratio) / 2
        picture.crop_top = crop
        picture.crop_bottom = crop
    return picture


def nav_orientation(part):
    """按样式页的内容包围盒判断横向还是竖向导航（样式比人可靠）。"""
    try:
        from pptx import Presentation
        style = part.get("style") or {}
        deck_path = style.get("sourcePptx")
        page = int(style.get("page") or 0)
        if not deck_path or page < 1:
            return "horizontal"
        slide = Presentation(str(deck_path)).slides[page - 1]
        shapes = list(slide.shapes)
        if not shapes:
            return "horizontal"
        width = max(float(s.left) + float(s.width) for s in shapes) - min(float(s.left) for s in shapes)
        height = max(float(s.top) + float(s.height) for s in shapes) - min(float(s.top) for s in shapes)
        return "vertical" if height > width * 1.2 else "horizontal"
    except Exception:
        return "horizontal"


def nav_rect(slot, orientation):
    w = float(slot.get('w') or 0)
    h = float(slot.get('h') or 0)
    horizontal = (orientation or '').startswith('h') or (not orientation and w >= h)
    if horizontal:
        return {'x': 0.0, 'y': 0.0, 'w': PAGE_W, 'h': max(h, NAV_MIN_THICK)}
    return {'x': 0.0, 'y': 0.0, 'w': max(w, NAV_MIN_THICK), 'h': PAGE_H}


def estimate_text_width(text, size_pt):
    """粗估文本宽度（磅）：中文按 1 个字号宽，西文/数字按 0.55。"""
    units = 0.0
    for ch in str(text):
        units += 1.0 if ord(ch) > 0x2E80 else 0.55
    return units * float(size_pt)


def fit_font_size(frame, text, size, font, min_size=9.0):
    """按文本框宽度估一下：放不下就一磅一磅往下收，别让字挤出格子。"""
    try:
        box_width_pt = float(frame.width) / 12700.0  # EMU → pt
    except Exception:
        return size
    if box_width_pt <= 0:
        return size
    try:
        box_height_pt = float(frame.height) / 12700.0
    except Exception:
        box_height_pt = 0.0
    size = float(size)

    def fits(current):
        # 允许换行：能排几行 = 框高 / 行高；每行能放几个字 = 框宽 / 字宽
        width = estimate_text_width(text, current)
        if width <= box_width_pt * 0.98:
            return True
        if box_height_pt <= 0:
            return False
        lines = max(1, int(box_height_pt / max(1.0, current * 1.30)))
        return width <= box_width_pt * lines * 0.98

    while size > min_size and not fits(size):
        size -= 1.0
    return size


def find_active_band(copies, target):
    """找样式里的“选中色带”：高饱和实色、宽 5%–30% 页宽、高 ≥60% 导航高，且唯一。"""
    candidates = []
    for shape in copies:
        try:
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                continue
            width_ratio = float(shape.width) / (target['w'] * PX)
            height_ratio = float(shape.height) / (target['h'] * PX)
            if not (0.05 <= width_ratio <= 0.30 and height_ratio >= 0.6):
                continue
            fill = shape.fill
            if fill.type is None or 'SOLID' not in str(fill.type):
                continue
            hex_value = str(fill.fore_color.rgb)
            r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
            if max(r, g, b) - min(r, g, b) < 40:  # 不够鲜艳，多半是底板
                continue
            candidates.append(shape)
        except Exception:
            continue
    if len(candidates) == 1:
        return candidates[0]
    return None


def nav_visual_top(shapes):
    """返回这组形状（含组合内部子形状）的最小可见 top（EMU）。"""
    from pptx.oxml.ns import qn
    best = None

    def visit(shape, offset_y, scale_y):
        nonlocal best
        try:
            top = float(shape.top) * scale_y + offset_y
        except Exception:
            return
        is_group = False
        try:
            is_group = (shape.shape_type == 6)
        except Exception:
            is_group = False
        if not is_group:
            ink_top = top
            # 自由曲线/自绘形状：路径可能只占 bbox 的一部分，按路径点算真实顶部
            try:
                paths = shape._element.findall('.//' + qn('a:path'))
                for path in paths:
                    path_h = float(path.get('h') or 0)
                    pts = path.findall('.//' + qn('a:pt'))
                    if path_h <= 0 or not pts:
                        continue
                    min_y = min(float(pt.get('y') or 0) for pt in pts)
                    ratio = min_y / path_h
                    ink = top + float(shape.height) * ratio
                    if ink < ink_top:
                        ink_top = ink
            except Exception:
                pass
            if best is None or ink_top < best:
                best = ink_top
        try:
            if is_group:      # GROUP
                xfrm = shape._element.grpSpPr.xfrm
                ch_off = float(xfrm.chOff.y)
                ch_ext = float(xfrm.chExt.cy) or 1.0
                inner_scale = (float(shape.height) / ch_ext)
                for child in shape.shapes:
                    visit(child, top - ch_off * inner_scale, inner_scale)
        except Exception:
            return

    for shape in shapes:
        visit(shape, 0.0, 1.0)
    return best


def place_nav(slide, part, slot, orientation, items, active=None, active_color=None):
    from pptx import Presentation
    from pptx.util import Pt
    style = part.get('style') or {}
    deck_path = style.get('sourcePptx')
    page = int(style.get('page') or 0)
    if not deck_path or not os.path.exists(deck_path) or page < 1:
        raise SystemExit('导航样式缺少 sourcePptx/page：%s' % part.get('id'))
    src_slide = Presentation(str(deck_path)).slides[page - 1]
    shapes = list(src_slide.shapes)
    if not shapes:
        raise SystemExit('导航样式页没有形状：%s p%s' % (part.get('id'), page))

    left = min(int(s.left) for s in shapes)
    top = min(int(s.top) for s in shapes)
    right = max(int(s.left) + int(s.width) for s in shapes)
    bottom = max(int(s.top) + int(s.height) for s in shapes)
    target = nav_rect(slot, orientation)
    # 优先保障导航完整：等比缩放，不压扁；按宽度算出来的高度不够就长高
    horizontal = (orientation or nav_orientation(part)).startswith('h')
    content_w = max(1.0, float(right - left))
    content_h = max(1.0, float(bottom - top))
    if horizontal:
        sx = (target['w'] * PX) / content_w
        needed_h = content_h * sx
        target['h'] = max(target['h'], needed_h / PX)
        sy = sx
    else:
        sy = (target['h'] * PX) / content_h
        needed_w = content_w * sy
        target['w'] = max(target['w'], needed_w / PX)
        sx = sy

    copies = []
    for shape in shapes:
        element = strip_rel_refs(copy.deepcopy(shape._element))
        slide.shapes._spTree.append(element)
        copies.append(slide.shapes[-1])

    for original, clone in zip(shapes, copies):
        clone.left = emu(target['x']) + int((int(original.left) - left) * sx)
        clone.top = emu(target['y']) + int((int(original.top) - top) * sy)
        clone.width = max(1, int(int(original.width) * sx))
        clone.height = max(1, int(int(original.height) * sy))

    # 横向导航：以“主色带”（最宽的那条）贴顶为准，样式里悬浮在上方的小装饰会被页边裁掉
    if horizontal:
        band = None
        threshold = target['w'] * PX * 0.86
        for clone in copies:
            try:
                if int(clone.width) >= threshold:
                    if band is None or int(clone.width) > int(band.width):
                        band = clone
            except Exception:
                continue
        if band is not None:
            delta = int(band.top) - emu(target['y'])
            if abs(delta) > emu(1):
                for clone in copies:
                    clone.top = int(clone.top) - delta

    # 纵向导航：以“最高那条色带”贴左（x=0）为准
    if not horizontal:
        band = None
        threshold = target['h'] * PX * 0.86
        for clone in copies:
            try:
                if int(clone.height) >= threshold:
                    if band is None or int(clone.height) > int(band.height):
                        band = clone
            except Exception:
                continue
        if band is not None:
            delta_x = int(band.left) - emu(target['x'])
            if abs(delta_x) > emu(1):
                for clone in copies:
                    clone.left = int(clone.left) - delta_x

    defaults = part.get('defaults') or {}
    size = float(defaults.get('sizePt') or 12)
    font, font_note = resolve_font(defaults.get('font') or '')
    if font_note:
        FONT_NOTES.append(font_note)
    frames = []
    for clone in copies:
        frames.extend(walk_text_shapes(clone))
    # 只认“原本就有文字”的文本框当标签槽：样式里的底板/色带也有空文本框，
    # 按坐标排序会把文字写进底板（首页直接跑到整条底板上）。
    labels = [frame for frame in frames if frame.text_frame.text.strip()]
    if horizontal:
        labels.sort(key=lambda shape: int(shape.left))
    else:
        labels.sort(key=lambda shape: int(shape.top))

    # 条目比槽位多/少时不再改样式内部结构（那会把色带弄乱）：
    # 少 → 多余槽位保留样式自带的占位文字；多 → build() 报错并列出可换样式
    slot_delta = 0
    if len(items) > len(labels):
        raise SystemExit('导航条目 %d 条 > 样式文本槽 %d 个（%s）' % (len(items), len(labels), part.get('id')))
    shrunk = 0
    for index, frame in enumerate(labels):
        if index >= len(items):
            break
        value = str(items[index])
        frame.text_frame.text = value
        fitted = fit_font_size(frame, value, size, font)
        if fitted < size:
            shrunk += 1
        for para in frame.text_frame.paragraphs:
            for run in para.runs:
                run.font.size = Pt(fitted)
                if font:
                    run.font.name = font

    # 选中态：①把样式自带的色带挪到当前项 ②文字加粗（可选字色）
    highlight = None
    band_moved = False
    if active:
        from pptx.dml.color import RGBColor
        target_index = None
        for index, frame in enumerate(labels):
            if frame.text_frame.text.strip() != str(active):
                continue
            target_index = index
            for para in frame.text_frame.paragraphs:
                for run in para.runs:
                    try:
                        run.font.bold = True
                    except Exception:
                        pass
                    if active_color:
                        try:
                            run.font.color.rgb = RGBColor.from_string(str(active_color).lstrip('#'))
                        except Exception:
                            pass
            highlight = str(active)
            break
        if target_index is not None:
            band = find_active_band(copies, target)
            if band is not None:
                frame = labels[target_index]
                band_center = int(band.left) + int(band.width) // 2
                frame_center = int(frame.left) + int(frame.width) // 2
                band.left = int(band.left) + (frame_center - band_center)
                band_moved = True
    return {'copied': len(copies), 'labelled': min(len(labels), len(items)),
            'active': highlight, 'bandMoved': band_moved, 'shrunk': shrunk,
            'slots': len(labels), 'slotDelta': slot_delta,
            'rect': {key: round(float(target[key]), 1) for key in ('x', 'y', 'w', 'h')}}


NAV_CATALOG = None


def nav_style_catalog():
    """扫一遍导航样式库：每个样式的标签槽数（决定能放几条）。"""
    global NAV_CATALOG
    if NAV_CATALOG is not None:
        return NAV_CATALOG
    from pptx import Presentation
    base = LIBRARY / 'text-tools' / 'nav'
    result = []
    try:
        items = json.loads((base / 'styles.json').read_text(encoding='utf-8'))
        prs = Presentation(str(base / 'reference' / '导航-分页-40.pptx'))
    except Exception:
        NAV_CATALOG = result
        return result
    for item in items:
        style_id = item.get('id') or ''
        num = int(''.join(ch for ch in style_id if ch.isdigit()) or 0)
        if not (1 <= num <= len(prs.slides)):
            continue
        count = 0

        def walk(shapes, depth=0):
            nonlocal count
            for shape in shapes:
                if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                    count += 1
                if getattr(shape, 'shape_type', None) == 6 and depth < 4:
                    walk(shape.shapes, depth + 1)

        walk(prs.slides[num - 1].shapes)
        result.append({
            'kind': 'nav', 'id': style_id, 'name': item.get('name') or style_id,
            'defaults': {'font': item.get('font') or '', 'sizePt': item.get('sizePt') or 12},
            'style': {'sourcePptx': str(base / 'reference' / '导航-分页-40.pptx'), 'page': num},
            'capacity': count,
        })
    NAV_CATALOG = result
    return result


def nav_label_count(part):
    entry = next((row for row in nav_style_catalog() if row['id'] == part.get('id')), None)
    return entry['capacity'] if entry else 0


def place_style_backdrop(slide, part, slot):
    """只复制样式的装饰部分（去掉自带文字形状），按槽位尺寸贴底。"""
    from pptx.oxml.ns import qn
    try:
        element = copy.deepcopy(source_group(part)._element)
    except Exception:
        return None
    # 去掉自带文字形状，避免一行高的空框干扰
    for sp in list(element.iter(qn('p:sp'))):
        if sp.find('.//' + qn('a:t')) is not None:
            parent = sp.getparent()
            if parent is not None:
                parent.remove(sp)
    slide.shapes._spTree.append(element)
    shape = slide.shapes[-1]
    shape.left, shape.top = emu(slot['x']), emu(slot['y'])
    shape.width, shape.height = emu(slot['w']), emu(slot['h'])
    strip_rel_refs(element)
    return shape


def place_slot_textbox(slide, part, slot, text, size_hint=14.0):
    """在槽位范围内新建一个文本框（尺寸=槽位），文字按框大小自动缩。"""
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    defaults = part.get('defaults') or {}
    font, font_note = resolve_font(defaults.get('font') or '')
    if font_note:
        FONT_NOTES.append(font_note)
    size = float(defaults.get('sizePt') or size_hint)
    size = max(size, float(size_hint))
    box = slide.shapes.add_textbox(emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
    frame = box.text_frame
    frame.word_wrap = True
    try:
        from pptx.enum.text import MSO_AUTO_SIZE
        frame.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    frame.text = str(text)
    try:
        from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
        frame.vertical_anchor = MSO_ANCHOR.TOP
        for para in frame.paragraphs:
            para.alignment = PP_ALIGN.LEFT
    except Exception:
        pass
    for para in frame.paragraphs:
        for run in para.runs:
            run.font.size = Pt(size)
            if font:
                run.font.name = font
    fitted = fit_frame_text(box, str(text), size, font or '')
    if fitted < size:
        for para in frame.paragraphs:
            for run in para.runs:
                run.font.size = Pt(fitted)
    return box, fitted


def build(spec, manifest):
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation()
    prs.slide_width = emu(PAGE_W)
    prs.slide_height = emu(PAGE_H)
    reports = []
    toc = [str(item) for item in (spec.get('toc') or [])]

    content_seq = 0
    for page in spec.get('pages') or []:
        index = int(page.get('index') or 1)
        page_type = page.get('type') or 'content'
        # 清单只登记“内容页”；章节页由 toc 生成、不占清单页号。
        # 所以内容页按 manifestIndex 或“第几个内容页”去对清单，而不是按 spec 页号。
        manifest_index = page.get('manifestIndex')
        if manifest_index is None:
            if page_type == 'content':
                content_seq += 1
                manifest_index = content_seq
            else:
                manifest_index = None
        slot_plan = []
        if manifest_index is not None:
            for other in (manifest.get('buildPages') or []):
                if int(other.get('index') or 0) == int(manifest_index):
                    slot_plan = other.get('slotPlan') or []
                    break

        text_slots = [slot for slot in slot_plan if slot.get('role') == '文框']
        image_slots = [slot for slot in slot_plan if slot.get('role') == '图形框']
        title_slots = [slot for slot in slot_plan if slot.get('role') == '标题']
        nav_slots = [slot for slot in slot_plan if slot.get('role') == '导航']

        slide = prs.slides.add_slide(prs.slide_layouts[6])
        report = {'page': index, 'layout': page.get('layout') or '', 'type': page_type,
                  'manifestIndex': manifest_index,
                  'images': 0, 'textboxes': 0, 'title': False, 'nav': None, 'warnings': []}

        # 版式底图：给了 layout 就把版式库那一页复制过来当底
        layout_id = page.get('layout')
        custom = custom_layout(layout_id) if layout_id else None
        base_layout = (custom or {}).get('base') or layout_id
        gray_marks = list(page.get('grayMarks') or (custom or {}).get('gray') or [])
        # 槽位里 role=占位 的区域同样按删除处理（版式库可以直接标占位）
        for _slot in (slot_plan or []):
            if _slot.get('role') == '占位':
                gray_marks.append({'x': _slot.get('x'), 'y': _slot.get('y'),
                                  'w': _slot.get('w'), 'h': _slot.get('h'), 'mark': '占位'})
        if custom and custom.get('name'):
            report['layout'] = '自建·' + custom['name']
        _palette = page.get('palette') or {}
        text_hex = str(_palette.get('text') or '').lstrip('#')   # 只在明确选字色时才改
        if base_layout:
            # 约定：灰/黑形状默认是版式装饰，保留 + 换色 + 压在下层；只有显式 keep=false 才删
            hide = str(page.get('layoutPlaceholders') or 'auto') == 'hide'
            palette = page.get('palette') or {}
            primary = str(palette.get('primary') or '').lstrip('#')
            text_hex = str(palette.get('text') or palette.get('primary') or '').lstrip('#')
            # 换色强度：默认 0.35（比 0.22 更明显）；spec 里可用 page.tintStrength 覆盖
            strength = page.get('tintStrength')
            if strength is None:
                strength = spec.get('tintStrength')
            try:
                alpha = float(strength) if strength is not None else 0.35
            except (TypeError, ValueError):
                alpha = 0.35
            alpha = min(1.0, max(0.0, alpha))
            deco_rects = [slot for slot in slot_plan if slot.get('role') == '装饰']
            _deck = page.get('layoutDeck') or spec.get('layoutDeck')
            copied, skipped, tinted = copy_layout(slide, layout_slide(base_layout, _deck), hide, primary, alpha, deco_rects, gray_marks)
            notes = []
            if tinted:
                notes.append('灰块换色 %d 个' % tinted)
            if skipped:
                notes.append('去掉灰占位块 %d 个' % skipped)
            if deco_rects:
                notes.append('装饰区 %d 个' % len(deco_rects))
            report['layout'] = '%s（%d 形状%s）' % (page.get('layout'), copied,
                                                ('，' + '，'.join(notes)) if notes else '')
            if copied == 0 and skipped == 0:
                report['warnings'].append('版式 %s 没复制到形状（版式库缺失或页号越界）' % page.get('layout'))

        # 章节分隔页：只放章节号 + 章节名，不填正文/图片
        if report['type'] == 'chapter':
            chapter = int(page.get('chapter') or 1)
            number = page.get('number') or '0%d' % chapter
            box = slide.shapes.add_textbox(emu(80), emu(240), emu(1120), emu(120))
            box.text_frame.word_wrap = True
            box.text_frame.text = str(number) + '  ' + str(page.get('text') or (toc[chapter - 1] if chapter <= len(toc) else ''))
            for para in box.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(44)
                    font, note = resolve_font('华文中宋')
                    if note:
                        FONT_NOTES.append(note)
                    if font:
                        run.font.name = font
            report['title'] = True
            report['slotPlan'] = [dict(slot) for slot in slot_plan]
            reports.append(report)
            continue

        # 导航：第一格是主标题（横向时在最左），后面接目录条目；当前章高亮
        nav = dict(page.get('nav') or {})
        main_title = str(nav.get('title') or spec.get('deckTitle') or '')
        if toc or main_title:
            nav['items'] = ([main_title] if main_title else []) + toc
        if (toc or main_title) and not nav_slots:
            # 版式本身没有导航槽位时，默认放顶部通栏（符合“横向导航贴顶拉满”的规则）
            nav_slots = [{'role': '导航', 'x': 0, 'y': 0, 'w': PAGE_W, 'h': NAV_MIN_THICK}]
        if nav.get('items'):
            chapter = int(page.get('chapter') or 0)
            if 1 <= chapter <= len(toc):
                nav.setdefault('active', toc[chapter - 1])
        if nav and nav_slots:
            part = find_part(manifest, manifest_index, 'nav', nav.get('styleId'))
            if part is None:
                raise SystemExit('清单里没有导航样式：%s' % nav.get('styleId'))
            # 条目多于槽位：不自动改结构、也不自动换样式（两者都会把版式内部色带弄乱），
            # 而是报错并列出“装得下”的导航样式，由人或助手明确选一个。
            needed = len(nav.get('items') or [])
            capacity = nav_label_count(part)
            if needed > capacity:
                options = [row for row in nav_style_catalog() if row['capacity'] >= needed]
                options.sort(key=lambda row: row['capacity'])
                names = '、'.join('%s(%d格)' % (row['id'], row['capacity']) for row in options[:5])
                raise SystemExit('导航 %s 只有 %d 格，装不下 %d 条（主标题 1 + 章节 %d）。可换：%s'
                                 % (part.get('id'), capacity, needed, max(0, needed - 1),
                                    names or '样式库里没有更宽的导航'))
            # 横竖以样式自身为准（竖版样式塞进横向槽位会散架），spec 可显式覆盖
            orientation = str(nav.get('orientation') or nav_orientation(part))
            thickness = nav.get('thicknessPx')
            slot = dict(nav_slots[0])
            if thickness:
                slot['h' if orientation.startswith('h') else 'w'] = float(thickness)
            report['nav'] = place_nav(slide, part, slot, orientation, nav.get('items') or [],
                                      nav.get('active'), nav.get('activeColor'))
            delta = report['nav'].get('slotDelta') or 0
            if delta > 0:
                report['warnings'].append('导航条目多于槽位，已补 %d 个格子（同一款式）' % delta)
            elif delta < 0:
                report['warnings'].append('导航条目少于槽位，已删 %d 个空格' % (-delta))
            if report['nav'].get('bandMoved'):
                report['warnings'].append('选中色带已移到当前章')
            if report['nav'].get('shrunk'):
                report['warnings'].append('%d 个导航标签太长，已缩字号' % report['nav']['shrunk'])

        # 导航先放：占位与厚度优先保障，内容让位（往下推）
        nav_avoid = 0.0
        if nav and nav_slots and report.get('nav'):
            rect = report['nav'].get('rect') or {}
            nav_y = float(rect.get('y', 1) if rect.get('y') is not None else 1)
            nav_h = float(rect.get('h') or 0)
            if nav_y <= 0.5 and nav_h > 0:
                nav_avoid = nav_h
        if nav_avoid:
            content_slots = [*title_slots, *text_slots, *image_slots]
            if content_slots:
                top_limit = nav_avoid + 6
                min_top = min(float(slot.get('y') or 0) for slot in content_slots)
                max_bottom = max(float(slot.get('y') or 0) + float(slot.get('h') or 0) for slot in content_slots)
                span = max(1.0, max_bottom - min_top)
                available = max(60.0, PAGE_H - top_limit)
                k = min(1.0, available / span)
                for slot in content_slots:
                    slot['y'] = top_limit + (float(slot.get('y') or 0) - min_top) * k
                    slot['h'] = float(slot.get('h') or 0) * k
                report['warnings'].append('导航占 %dpx，内容整体下移并把高度压到 %d%% 让位'
                                          % (int(nav_avoid), round(k * 100)))

        # 图片：按图形框顺序填，不够就循环
        images = [path for path in (page.get('images') or []) if path]
        if image_slots and not images:
            raise SystemExit('第 %d 页有 %d 个图形框但没有图片' % (index, len(image_slots)))
        for position, slot in enumerate(image_slots):
            source = images[position % len(images)]
            _pic, decision = fit_picture(slide, source, slot, str(_palette.get('secondary') or '').lstrip('#'))
            if decision == 'contain':
                report.setdefault('notes', []).append('图片按原比例适配（不裁剪）')
            report['images'] += 1
        if images and len(images) < len(image_slots):
            report['warnings'].append('图片 %d 张 < 图形框 %d 个，已循环复用' % (len(images), len(image_slots)))

        # 文框
        text_specs = {int(item.get('slot') or 0): item for item in (page.get('textboxes') or [])}
        for position, slot in enumerate(text_slots):
            item = text_specs.get(position)
            if item is None:
                report['warnings'].append('第 %d 个文框没有给内容，已跳过' % position)
                continue
            part = find_part(manifest, manifest_index, 'textbox', item.get('styleId'))
            if part is None:
                raise SystemExit('清单里没有文框样式：%s' % item.get('styleId'))
            lines = [line for line in str(item.get('text') or '').split('\n')]
            before_count = len(slide.shapes)
            if (item.get('textMode') or '') == 'slotbox':
                if not page.get('noBackdrop'):
                    place_style_backdrop(slide, part, slot)
                place_slot_textbox(slide, part, slot, item.get('text') or '')
            else:
                place_group(slide, part, slot, item.get('text') or '', lines, item.get('textMode') or 'block')
            added = [slide.shapes[i] for i in range(before_count, len(slide.shapes))]
            accent = str(_palette.get('accent') or _palette.get('secondary') or '').lstrip('#')
            recolored = recolor_material(added, accent)
            if recolored:
                report.setdefault('notes', []).append('文框素材换色 %d 个形状' % recolored)
            painted = paint_runs(added, text_hex)
            if painted:
                report.setdefault('notes', []).append('文框换字色 %d 处' % painted)
            report['textboxes'] += 1

        # 标题
        title = page.get('title') or {}
        if title and title_slots:
            part = find_part(manifest, manifest_index, 'title', title.get('styleId'))
            if part is None:
                raise SystemExit('清单里没有标题样式：%s' % title.get('styleId'))
            place_plain_text(slide, part, title_slots[0], title.get('text') or '')
            report['title'] = True

        # 把“实际用到的槽位”（含导航让位后的下移）记进 report，写进 sidecar 给核对用
        report['slotPlan'] = [dict(slot) for slot in slot_plan]
        reports.append(report)

    out = Path(spec.get('out') or '')
    if not out.is_absolute():
        out = WORKSPACE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    # 安全导出：正常重建原地覆盖（带备份）；被人工改过的成品自动另存 -v2，不覆盖
    final = safe_export.save_pptx(prs, out, pages=len(prs.slides), notes='build_page')
    if final != out:
        print('成品已存在且被改过，另存为：%s' % final.name)
    out = final
    # 页序说明：核对工具靠它区分“章节页/内容页”，否则会拿内容页槽位去比章节页
    sidecar = Path(str(out)[:-5] + '.pages.json')
    sidecar.write_text(json.dumps({'pages': [
        {'slide': position + 1, 'type': report['type'], 'manifestIndex': report.get('manifestIndex'),
         'slotPlan': report.get('slotPlan') or []}
        for position, report in enumerate(reports)
    ]}, ensure_ascii=False, indent=1), encoding='utf-8')
    return out, reports


def render_layout_preview(layout_id, target_png):
    """只铺版式（不加内容）渲染一张真图，给「我的版式」缩略图用。"""
    custom = custom_layout(layout_id)
    base = (custom or {}).get('base') or (layout_id if re.match(r'^p\d{1,2}$', str(layout_id or '')) else '')
    if not base:
        return None
    gray_marks = (custom or {}).get('gray') or []
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width = emu(PAGE_W)
    prs.slide_height = emu(PAGE_H)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    copy_layout(slide, layout_slide(base), False, '', 0.35, [], gray_marks)
    work = Path(tempfile.gettempdir()) / 'dsh-layout-preview' / re.sub(r'[^\w.-]', '_', str(layout_id))
    work.mkdir(parents=True, exist_ok=True)
    pptx = work / 'layout.pptx'
    prs.save(str(pptx))
    shot_dir = work / 'shot'
    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(pptx), str(shot_dir), '1', '--force'],
                          capture_output=True)
    png = shot_dir / 'p01.png'
    if proc.returncode != 0 or not png.exists():
        return None
    target = Path(target_png)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(png, target)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--spec', default='')
    parser.add_argument('--manifest', default='')
    parser.add_argument('--no-check', action='store_true')
    parser.add_argument('--layout-preview', default='')
    parser.add_argument('--png', default='')
    parser.add_argument('--max-overlap', type=float, default=None,
                        help='成品里跨角色重叠超过这个比例就判失败，例如 0.7')
    args = parser.parse_args()

    if args.layout_preview:
        done = render_layout_preview(args.layout_preview, args.png or '')
        print(('预览已生成：' + str(done)) if done else '预览生成失败')
        return 0 if done else 1
    spec = load_json(args.spec)
    manifest_path = args.manifest or latest_manifest()
    if not manifest_path or not os.path.exists(manifest_path):
        print('manifest missing:', manifest_path)
        return 2
    manifest = load_json(manifest_path)

    out, reports = build(spec, manifest)
    print('【成品】' + str(out))
    for report in reports:
        print('  第 %d 页 [%s] 版式 %s：图 %d / 文框 %d / 标题 %s / 导航 %s'
              % (report['page'], report['type'], report['layout'] or '无',
                 report['images'], report['textboxes'],
                 '有' if report['title'] else '无',
                 ('%d 形状' % report['nav']['copied']) if report['nav'] else '无'))
        for warning in report['warnings']:
            print('  ! ' + warning)
    for note in sorted(set(FONT_NOTES)):
        print('  * 字体：' + note)

    # 成品级重叠自检：形状越界 / 图与文互相压（比槽位自检更接近肉眼所见）
    overlap_fail = False
    try:
        from check_slots import audit_deck, summary as slot_summary
        for row in audit_deck(out):
            if not row['pairs'] and not row['errors']:
                continue
            print('  ! 第 %d 页重叠检查：%s' % (row['page'], slot_summary(row)))
            for item in sorted(row['pairs'], key=lambda pair: pair.get('ratio') or 0, reverse=True)[:3]:
                print('      ' + item['detail'] + '（' + ' / '.join(item['slots']) + '）')
            worst = max([pair.get('ratio') or 0 for pair in row['pairs']], default=0)
            if args.max_overlap is not None and worst > args.max_overlap:
                overlap_fail = True
    except Exception as error:  # noqa: BLE001
        print('  ! 重叠自检跳过：' + str(error))

    if args.no_check:
        return 1 if overlap_fail else 0
    code, log = run_check(out, manifest_path)
    for line in log.splitlines():
        if line.strip():
            print(line)
    write_check_sidecar(out, code, log)
    if overlap_fail:
        return 1
    return code


def parse_check_log(log):
    """把 --all 的逐页输出解析成结构化结果（面板靠它显示核对状态）。"""
    pages = []
    current = None
    for line in log.splitlines():
        text = line.strip()
        if text.startswith('第 ') and '页：' in text:
            head, _, verdict = text.partition('：')
            page_no = int(''.join(ch for ch in head if ch.isdigit()) or 0)
            current = {'page': page_no, 'ok': verdict.strip().upper().startswith('PASS'), 'fails': []}
            pages.append(current)
            continue
        if current is not None and text.startswith('FAIL '):
            parts = text.split(None, 2)
            name = parts[1] if len(parts) > 1 else ''
            detail = parts[2] if len(parts) > 2 else ''
            current['fails'].append({'name': name, 'detail': detail[:400]})
    return pages


def write_check_sidecar(pptx_path, code, log):
    """写 <成品>.check.json：面板的「结构核对」直接读这个文件，不用猜聊天文本。"""
    try:
        payload = {
            'ok': code == 0,
            'pptx': str(pptx_path),
            'at': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
            'pages': parse_check_log(log),
            'fail': len([page for page in parse_check_log(log) if not page['ok']]),
        }
        sidecar = Path(str(pptx_path)[:-5] + '.check.json')
        sidecar.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding='utf-8')
        return sidecar
    except Exception:
        return None


def run_check(pptx_path, manifest_path):
    """逐页核对整册（--all），一本书一次查完。"""
    proc = subprocess.run([sys.executable, str(HERE / 'check_against_plan.py'), str(pptx_path),
                           '--all', '--manifest', str(manifest_path)], capture_output=True)

    def decode(raw):
        for encoding in ('utf-8', 'gbk'):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode('utf-8', 'replace')

    return proc.returncode, decode(proc.stdout or b'') + decode(proc.stderr or b'')


if __name__ == '__main__':
    raise SystemExit(main())
