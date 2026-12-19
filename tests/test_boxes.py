"""Изображения: текстовый слой PDF, сборка строк и рамки сущностей."""
import unittest
from pathlib import Path

from pdn.boxes import entities, layout
from pdn.metric import iou_box

DATA = Path(__file__).resolve().parents[1] / "data" / "example"


def word(text, x1, y1, h=20, char=10):
    x2 = x1 + char * len(text)
    return text, (x1, y1, x2, y1 + h), [x1 + char * i for i in range(len(text) + 1)]


class Pages(unittest.TestCase):
    def test_layout_keeps_columns_apart(self):
        ws = [word("Иванов", 100, 100), word("Иван", 170, 100), word("Москва", 600, 100),
              word("Петрович", 100, 125), word("Тверская", 600, 125)]
        blocks = [[" ".join(w[0] for w in seg) for seg in b] for b in layout(ws)]
        self.assertEqual(blocks, [["Иванов Иван", "Петрович"], ["Москва", "Тверская"]])

    def test_entity_box_is_part_of_word(self):
        ws = [word("Тел.:+79161234567", 100, 200)]
        found = entities(ws, 1240, 1754)
        self.assertEqual([t for _, t, _ in found], ["ТЕЛЕФОН"])
        (x1, y1, x2, y2), _, _ = found[0]
        self.assertEqual((x1, y1, x2, y2), (150.0, 200.0, 270.0, 220.0))   # «Тел.:» в рамку не входит

    def test_one_box_per_line(self):
        ws = [word("Адрес:", 100, 300), word("г.", 170, 300), word("Москва,", 200, 300),
              word("ул.", 100, 325), word("Тверская,", 140, 325), word("д.", 240, 325), word("9", 270, 325)]
        ys = sorted(b[1] for b, _, _ in entities(ws, 1240, 1754))
        self.assertTrue(ys and set(ys) <= {300.0, 325.0})

    def test_pdf_text_layer_matches_labels(self):
        import json

        import pypdfium2 as pdfium
        from pdn.pdf import layer_words
        pdfs = sorted((DATA / "input" / "imgs").glob("*.pdf"))
        if not pdfs:
            self.skipTest("нет примера набора")
        gold = {(r["id"], r["page"]): r for r in map(json.loads, (DATA / "labels" / "imgs_labels.jsonl").read_text("utf-8").splitlines())}
        for f in pdfs:
            page = pdfium.PdfDocument(str(f))[0]
            words = layer_words(page)
            if not words:
                continue                                    # скан без слоя проверяет robustness.py
            g = gold[(f.stem, 0)]
            self.assertAlmostEqual(page.get_width() * 150 / 72, g["width"], delta=2)
            hits = sum(any(iou_box(w[1], e["bbox"]) > .5 for w in words) for e in g["entities"] if " " not in e["text"])
            single = sum(" " not in e["text"] for e in g["entities"])
            self.assertGreater(hits, .8 * single, f.name)


if __name__ == "__main__":
    unittest.main()
