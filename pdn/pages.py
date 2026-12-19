"""Точка входа обработки PDF и изображений."""
from pathlib import Path

# Сохраняем прежние импорты для скриптов и тестов.
from .boxes import entities, layout  # noqa: F401
from .ocr import (MODELS, Polygon, _ocr, _recognize, edges, fix_digits, fix_letters,
                  ocr_page, to_rgb)  # noqa: F401
from .pdf import DPI, image_share, layer_words, to_page  # noqa: F401

def process(path):
    """Список страниц, каждая — список (рамка, тип, уверенность)."""
    from PIL import Image
    if Path(path).suffix.lower() != ".pdf":
        with Image.open(path) as im:                # без поворота по EXIF: координаты исходного файла
            return [ocr_page(to_rgb(im))]
    import pypdfium2 as pdfium
    pdf, pages = pdfium.PdfDocument(path), []
    for p in pdf:
        words = layer_words(p)
        if not words:
            pages.append(ocr_page(p.render(scale=DPI / 72).to_pil()))
            continue
        rot, (l, b, r, t) = p.get_rotation(), p.get_bbox()
        size = ((r - l) * DPI / 72, (t - b) * DPI / 72)  # без поворота; get_size() уже повёрнут
        pages.append([([round(v, 1) for v in to_page(box, rot, size)], typ, c)
                      for box, typ, c in entities(words, *size)])
    return pages
