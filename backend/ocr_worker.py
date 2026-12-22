"""One page per process. No server/config imports and no network access."""

import json
import math
import os
import re
import sys

import pymupdf

# A4 at 300 dpi is about 8.7 megapixels. Bound pathological page dimensions.
MAX_PIXELS = 12_000_000
MAX_SIDE = 6000
CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff，。！？：；、（）《》“”]")


def render(page):
    w, h = page.rect.width, page.rect.height
    if not (w > 0 and h > 0 and math.isfinite(w * h)):
        raise ValueError("Invalid page dimensions")
    scale = min(300 / 72, MAX_SIDE / max(w, h), math.sqrt(MAX_PIXELS / (w * h)))
    pixels = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale),
        # MuPDF 1.27 can silently return no words for a grayscale pixmap.
        # Render directly in RGB, just like Page.get_textpage_ocr(full=True).
        colorspace=pymupdf.csRGB,
        alpha=False,
        annots=False,
    )
    dpi = max(70, round(scale * 72))
    pixels.set_dpi(dpi, dpi)
    return pixels


def words(page):
    """Use visual page coordinates, including PDF crop and rotation at render time."""
    width, height = page.rect.width, page.rect.height
    boxes = []
    for x0, y0, x1, y1, token, *_ in page.get_text("words"):
        token = token.replace("\x00", "").strip()
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, width), min(y1, height)
        if not token or not (x1 > x0 and y1 > y0):
            continue
        if boxes:
            prev = boxes[-1]
            left, top, right, bottom, text = prev
            # The invisible OCR font can split a single Chinese line into
            # overlapping runs. Trust their visual baseline, not PDF line IDs.
            overlap = min(bottom, y1) - max(top, y0)
            height_min = min(bottom - top, y1 - y0)
            gap = x0 - right
            same_row = (
                overlap >= height_min * 0.5
                and x0 >= left
                and gap <= max(bottom - top, y1 - y0) * 2
            )
            if same_row and CJK.match(text[-1]) and CJK.match(token[0]):
                prev[1:] = [min(top, y0), max(right, x1), max(bottom, y1), text + token]
                continue
            prev[4] += " " if same_row else "\n"
        boxes.append([x0, y0, x1, y1, token])
    return [
        [
            round(x0 / width, 6),
            round(y0 / height, 6),
            round((x1 - x0) / width, 6),
            round((y1 - y0) / height, 6),
            token,
        ]
        for x0, y0, x1, y1, token in boxes
    ]


def recognize(path, number, language):
    with pymupdf.open(path) as doc:
        pixels = render(doc[int(number) - 1])
    # The temporary searchable PDF lives in memory only. Never rewrite the source.
    data = pixels.pdfocr_tobytes(language=language, tessdata=".")
    with pymupdf.open(stream=data, filetype="pdf") as result:
        return words(result[0])


if __name__ == "__main__":
    # The bundled Windows Tesseract cannot open non-ASCII absolute paths.
    # Switch only this isolated child to the language directory; Python handles
    # the Unicode path and Tesseract receives an ASCII relative path.
    folder, language = sys.argv[-2:]
    path = os.path.abspath(sys.argv[1])
    os.chdir(folder)
    if sys.argv[1] == "--check":
        pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 200, 200), False)
        pix.clear_with(255)
        pix.pdfocr_tobytes(language=language, tessdata=".")
    else:
        print(json.dumps(recognize(path, sys.argv[2], language), ensure_ascii=True))
