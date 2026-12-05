"""Convert grayscale/ICC PNG media inside a PPTX to RGB.

PowerPoint rejects some decks whose media contains an 8-bit grayscale PNG
(color type 0) with an ICC profile. Replacing just those parts with RGB PNGs
keeps the package structure and makes the deck open normally.

Usage: python normalize_pptx_images.py <deck.pptx>
"""

import io
import sys
import zipfile

from PIL import Image


def normalize(path: str) -> int:
    with zipfile.ZipFile(path) as source:
        items = [(item, source.read(item.filename)) for item in source.infolist()]

    changed = []
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item, data in items:
            name = item.filename
            if name.startswith("ppt/media/") and name.lower().endswith(".png"):
                try:
                    image = Image.open(io.BytesIO(data))
                    if image.mode not in ("RGB", "RGBA"):
                        target_mode = "RGBA" if (
                            "A" in image.mode or "transparency" in image.info
                        ) else "RGB"
                        converted = image.convert(target_mode)
                        buffer = io.BytesIO()
                        converted.save(buffer, "PNG")
                        data = buffer.getvalue()
                        changed.append(name)
                except Exception:
                    pass
            target.writestr(item, data)

    if not changed:
        return 0
    with open(path, "wb") as handle:
        handle.write(output.getvalue())
    print("normalized:", ", ".join(changed))
    return len(changed)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python normalize_pptx_images.py <deck.pptx>")
        raise SystemExit(2)
    normalize(sys.argv[1])
