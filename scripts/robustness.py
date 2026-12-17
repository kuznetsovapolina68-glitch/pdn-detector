"""Устойчивость к наклону, поворотам и шуму: портим ровный скан и сравниваем с результатом на ровном.

Эталон здесь — собственный ответ на ровной странице, поэтому это проверка устойчивости, а не качества.
"""
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pdn.metric import iou_box, score  # noqa: E402
from pdn.pages import DPI, ocr_page  # noqa: E402


def moved(boxes, deg, size, new):
    a, (w, h), (cw, ch) = math.radians(deg), size, new
    out = []
    for (x1, y1, x2, y2), t, _ in boxes:
        p = [((x - w / 2) * math.cos(a) + (y - h / 2) * math.sin(a) + cw / 2,
              -(x - w / 2) * math.sin(a) + (y - h / 2) * math.cos(a) + ch / 2) for x in (x1, x2) for y in (y1, y2)]
        out.append((t, (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))))
    return out


def noisy(im, sigma=25, blur=.8):
    x = np.asarray(im.filter(ImageFilter.GaussianBlur(blur))).astype(float)
    return Image.fromarray(np.clip(x + np.random.default_rng(0).normal(0, sigma, x.shape), 0, 255).astype("uint8"))


def main():
    import pypdfium2 as pdfium
    pages = [p.render(scale=DPI / 72).to_pil().convert("RGB")
             for f in sorted((ROOT / "data/example/input/imgs").glob("*.pdf")) for p in pdfium.PdfDocument(f)]
    base = [ocr_page(p) for p in pages]
    print(f"сущностей на ровных страницах: {sum(map(len, base))}")
    print(f"{'искажение':22}{'найдено':>9}{'лишних':>8}{'ср. IoU':>9}{'с/стр.':>8}")
    cases = [(f"наклон {d}°", d, None) for d in (1, -2, 4, -7, 12, -20)] + [(f"поворот {d}°", d, None) for d in (90, 180, 270)]
    cases += [("шум и размытие", 0, noisy), ("наклон 4° и шум", 4, noisy)]
    for name, d, f in cases:
        docs, t = [], 0.0
        for p, b in zip(pages, base):
            im = p.rotate(d, expand=True, resample=3, fillcolor="white")
            im = f(im) if f else im
            t0 = time.perf_counter()
            res = ocr_page(im)
            t += time.perf_counter() - t0
            docs.append((moved(b, d, p.size, im.size), [(k, tuple(x)) for x, k, _ in res]))
        _, _, per, _ = score(docs, iou_box)
        tp, fp, fn = (sum(v[k] for v in per.values()) for k in ("tp", "fp", "fn"))
        iou = sum(v["iou"] * v["tp"] for v in per.values()) / max(1, tp)
        print(f"{name:22}{f'{tp}/{tp + fn}':>9}{fp:8}{iou:9.2f}{t / len(pages):8.1f}")


if __name__ == "__main__":
    main()
