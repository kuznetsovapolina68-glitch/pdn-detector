"""PDF и изображения: поворот, CropBox, многостраничность, режимы PNG/JPEG, сканы со служебным слоем, скриншоты.

Медленные (OCR, около минуты на CPU); нужен reportlab из requirements-dev.txt.
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pdn.metric import iou_box  # noqa: E402
from pdn.pages import DPI, ocr_page, process  # noqa: E402


@unittest.skipUnless(importlib.util.find_spec("reportlab"), "pip install -r requirements-dev.txt")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import make_fixtures
        cls.fx = make_fixtures
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = make_fixtures.make(cls.tmp.name)
        cls.scan_types = {t for _, t, _ in process(cls.dir / "scan.png")[0]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def types(self, page):
        return {t for _, t, _ in page}

    def inside(self, path, pages):
        pdf = pdfium.PdfDocument(str(path))
        for n, page in enumerate(pages):
            w, h = (v * DPI / 72 for v in pdf[n].get_size())
            for (x1, y1, x2, y2), _, _ in page:
                self.assertTrue(0 <= x1 < x2 <= w + 1 and 0 <= y1 < y2 <= h + 1, (path.name, n, x1, y1, x2, y2, w, h))

    def test_multipage(self):
        pages = process(self.dir / "multi3.pdf")
        self.assertEqual(len(pages), 3)
        self.assertEqual(self.types(pages[0]), self.fx.LAYER_TYPES)
        self.assertEqual(pages[1], [])
        self.assertEqual(pages[0], pages[2])

    def test_rotate_and_cropbox(self):
        """Рамки из текстового слоя должны совпасть с рамками OCR той же отрисованной страницы."""
        for name in ("rot90", "rot180", "rot270", "crop", "rot90crop"):
            with self.subTest(name):
                path = self.dir / f"{name}.pdf"
                layer = process(path)[0]
                self.inside(path, [layer])
                self.assertEqual(self.types(layer), self.fx.LAYER_TYPES)
                if name in ("rot90", "rot90crop"):     # OCR медленный: две самые сложные страницы
                    ocr = ocr_page(pdfium.PdfDocument(str(path))[0].render(scale=DPI / 72).to_pil())
                    for box, t, _ in layer:
                        best = max([iou_box(box, b) for b, u, _ in ocr if u == t] or [0])
                        self.assertGreater(best, .5, (name, t, box))

    def test_image_modes(self):
        self.assertGreaterEqual(len(self.scan_types), 8)
        for name in ("scan.jpg", "scan_gray.png", "scan_pal.png", "scan_cmyk.jpg", "scan_16.png", "scan_alpha.png"):
            with self.subTest(name):
                self.assertEqual(self.types(process(self.dir / name)[0]), self.scan_types)

    def test_exif_rotated_jpeg(self):
        from PIL import Image
        page = process(self.dir / "scan_exif.jpg")[0]
        self.assertEqual(self.types(page), self.scan_types)
        with Image.open(self.dir / "scan_exif.jpg") as im:
            w, h = im.size  # координаты по пикселям файла, без поворота по EXIF
        self.assertTrue(all(0 <= b[0] < b[2] <= w and 0 <= b[1] < b[3] <= h for b, _, _ in page))

    def test_scanned_pdfs(self):
        two = process(self.dir / "scan2.pdf")
        self.assertEqual([self.types(p) for p in two], [self.scan_types] * 2)
        self.inside(self.dir / "scan2.pdf", two)
        footer = process(self.dir / "scan_footer.pdf")   # служебный текстовый слой не должен заслонить скан
        self.assertEqual(self.types(footer[0]), self.scan_types)

    def test_chat_screenshots(self):
        for name in ("chat_light.png", "chat_dark.png"):
            with self.subTest(name):
                page = process(self.dir / name)[0]
                # имена говорящих («Анна:») — зона names.py, здесь проверяем только OCR и рамки
                self.assertEqual(self.types(page) - {"ИМЯ"}, self.fx.CHAT_TYPES - {"ИМЯ"})


if __name__ == "__main__":
    unittest.main()
