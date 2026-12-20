"""Извлечение текста и координат без поиска ПДн: для отладки OCR и разбора ошибок.

Использует те же функции, что и основной пайплайн (pdn/pages.py), поэтому координаты совпадают
с координатами в img_pred.jsonl: пиксели исходного изображения или страницы PDF при 150 DPI с учётом /Rotate и CropBox.
"""
from pathlib import Path

from .pages import DPI, _recognize, layer_words, to_page, to_rgb


def _ocr_words(image):
    words, angle, _, conf = _recognize(to_rgb(image))
    return [{"text": w, "bbox": [round(v, 1) for v in box]} for w, box, _ in words], angle, conf


def extract(path, force_ocr=False):
    """Список страниц: размер, источник (text_layer или ocr) и слова с рамками."""
    from PIL import Image
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        with Image.open(path) as im:
            words, angle, conf = _ocr_words(im)
            return [{"width": im.width, "height": im.height, "source": "ocr", "angle": round(angle, 2),
                     "ocr_confidence": round(conf, 3), "words": words}]
    import pypdfium2 as pdfium
    pages = []
    for p in pdfium.PdfDocument(path):
        w, h = (v * DPI / 72 for v in p.get_size())
        words = [] if force_ocr else layer_words(p)
        if words:
            rot, (l, b, r, t) = p.get_rotation(), p.get_bbox()
            size = ((r - l) * DPI / 72, (t - b) * DPI / 72)
            pages.append({"width": w, "height": h, "source": "text_layer", "words": [
                {"text": x, "bbox": [round(v, 1) for v in to_page(box, rot, size)]} for x, box, _ in words]})
        else:
            words, angle, conf = _ocr_words(p.render(scale=DPI / 72).to_pil())
            pages.append({"width": w, "height": h, "source": "ocr", "angle": round(angle, 2),
                          "ocr_confidence": round(conf, 3), "words": words})
    return pages
