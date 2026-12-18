"""Страницы PDF/PNG/JPEG -> слова с рамками -> текст -> сущности с рамками (по одной на строку)."""
import math
import os
import re
from functools import lru_cache
from pathlib import Path

from .text import detect

DPI = 150
MODELS = Path(os.environ.get("PDN_MODELS", Path(__file__).resolve().parents[1] / "models"))
# OCR путает похожие символы внутри чисел; замены сохраняют длину, поэтому позиции не сдвигаются
# в скане со служебным текстовым слоем (колонтитул СЭД, штамп) символов мало, а картинка во всю страницу
SCAN_LAYER_CHARS = 300
DIGIT_FIX = str.maketrans("ОоOoЗзБбlI|", "00003366111")


def _offline_stubs():
    """rapidocr импортирует requests (а тот certifi) и tqdm только ради скачивания моделей.

    certifi и tqdm под MPL-2.0 (GreenData допускает), shapely тянет GEOS под LGPL (ответа нет). Модели лежат внутри образа,
    сети при запуске нет, поэтому все три можно удалить из образа. Заглушки ставятся, только если пакета нет."""
    import importlib.util
    import sys
    import types
    if importlib.util.find_spec("certifi") is None:
        sys.modules["certifi"] = types.SimpleNamespace(where=lambda: "", contents=lambda: "")
    if importlib.util.find_spec("tqdm") is None:
        class tqdm:                                 # noqa: N801  интерфейс как у tqdm.tqdm
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def update(self, *a): pass
            def close(self): pass
        sys.modules["tqdm"] = types.SimpleNamespace(tqdm=tqdm)
    if importlib.util.find_spec("shapely") is None:
        sys.modules["shapely"] = types.ModuleType("shapely")
        sys.modules["shapely.geometry"] = types.SimpleNamespace(Polygon=Polygon)


class Polygon:
    """Замена shapely.geometry.Polygon для rapidocr: ему нужны только площадь и периметр рамки строки
    (DBPostProcess.unclip). shapely тянет GEOS под LGPL-2.1, без него образ остаётся permissive."""
    def __init__(self, points):
        import numpy as np
        self._p = np.asarray(points, dtype=np.float64).reshape(-1, 2)

    @property
    def area(self):
        import numpy as np
        x, y = self._p[:, 0], self._p[:, 1]
        return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2) if len(x) > 2 else 0.0

    @property
    def length(self):
        import numpy as np
        return float(np.hypot(*(np.roll(self._p, -1, axis=0) - self._p).T).sum()) if len(self._p) > 1 else 0.0


@lru_cache(1)
def _ocr():
    _offline_stubs()
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    return RapidOCR(params={
        "Global.log_level": "error", "Global.use_cls": False, "EngineConfig.onnxruntime.intra_op_num_threads": 2, "Global.max_side_len": 2600,
        "Rec.lang_type": LangRec.ESLAV, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
        "Rec.model_path": str(MODELS / "eslav_PP-OCRv5_rec_mobile.onnx")})


def fix_digits(w):
    """«10З7724» -> «1037724»; части слова проверяются отдельно: «7707083893,БИК» не трогаем."""
    def one(m):
        x = m[0]
        n = sum(c.isdigit() for c in x)
        return x.translate(DIGIT_FIX) if n >= 4 and n >= .7 * len(x) else x
    return re.sub(r"[^\W_]+", one, w)


# латиница -> кириллица: одинаковые на вид буквы и частые ошибки OCR в кириллическом слове (r/г, m/м, n/п, u/и, k/к)
LATIN = str.maketrans("ABCEHKMOPTXaceopxyrmnuk", "АВСЕНКМОРТХасеорхугмпик")
CYRILLIC = str.maketrans("АВСЕНКМОРТХасеорху", "ABCEHKMOPTXaceopxy")
NARROW, WIDE = set(".,:;'`!|()[]«»\"-il1It "), set("шщмжюыфШЩМЖЮЫФWMmw@№")


def fix_letters(w):
    """Двойники в смешанном слове приводим к алфавиту большинства: «AО» -> «АО», «examрle» -> «example»."""
    def one(m):
        x = m[0]
        ru, en = len(re.findall("[А-Яа-яЁё]", x)), len(re.findall("[A-Za-z]", x))
        if not ru or not en:
            return x
        return x.translate(LATIN if ru >= en or x.isupper() else CYRILLIC)
    return re.sub(r"[^\W\d_]+", one, w)


def edges(w, x1, x2):
    """Границы символов внутри слова: OCR даёт рамку слова, ширину символов оцениваем."""
    k = [.5 if c in NARROW else 1.35 if c in WIDE else 1.0 for c in w]
    out, total = [x1], sum(k)
    for v in k:
        out.append(out[-1] + (x2 - x1) * v / total)
    return out


def snap(gray, y1, y2, words):
    """Уточнить x слов строки по пустым столбцам между ними."""
    import numpy as np
    x0, x3 = max(0, int(words[0][1]) - 6), min(gray.shape[1], int(words[-1][2]) + 7)
    strip = gray[max(0, int(y1) + 2):max(1, int(y2) - 2), x0:x3]
    if strip.size == 0:
        return words
    if np.median(strip) < 128:                      # тёмная тема: светлый текст на тёмном
        strip = 255 - strip
    ink = np.flatnonzero((strip < (int(strip.min()) + int(np.median(strip))) / 2).any(axis=0))
    if len(ink) < 2:
        return words
    gaps = np.flatnonzero(np.diff(ink) > 1)
    n = len(words) - 1
    if len(gaps) < n:
        return words
    cut = np.sort(gaps[np.argsort(np.diff(ink)[gaps])[::-1][:n]]) if n else np.array([], int)
    a = [ink[0]] + [ink[i + 1] for i in cut]
    b = [ink[i] for i in cut] + [ink[-1]]
    new = [(w, x0 + float(p), x0 + float(q) + 1) for (w, _, _), p, q in zip(words, a, b)]
    h = y2 - y1                                     # если разбиение не похоже на OCR, оставляем OCR
    return new if all(abs(p[1] - q[1]) < h and abs(p[2] - q[2]) < h for p, q in zip(words, new)) else words


def _recognize(img):
    """Один проход OCR: (слова, наклон строк в градусах, доля вертикальных строк, средняя уверенность)."""
    import numpy as np
    r = _ocr()(np.asarray(img)[:, :, ::-1], return_word_box=True)
    gray = np.asarray(img.convert("L"))
    out, angles, tall = [], [], []
    for line, box in zip(r.word_results or [], r.boxes if r.boxes is not None else []):
        dx, dy = box[1] - box[0]
        width, height = float(np.hypot(dx, dy)), float(np.hypot(*(box[3] - box[0])))
        tall.append((height > 1.5 * width, max(width, height)))
        if width > 4 * height:                      # по коротким строкам угол ненадёжен
            angles.append((math.degrees(math.atan2(dy, dx)), width))
        y1, y2 = float(box[:, 1].min()), float(box[:, 1].max())
        flat = abs(float(dy)) < 4
        ws = [(w, float(min(p[0] for p in q)), float(max(p[0] for p in q)), q) for w, _, q in line if w.strip()]
        if not ws:
            continue
        xs = snap(gray, y1, y2, [w[:3] for w in ws]) if flat else [w[:3] for w in ws]
        for (w, x1, x2), (_, _, _, q) in zip(xs, ws):
            top, bot = (y1, y2) if flat else (float(min(p[1] for p in q)), float(max(p[1] for p in q)))
            w = fix_letters(fix_digits(w))
            out.append((w, (x1, top, x2, bot), edges(w, x1, x2)))
    angle, half = 0.0, sum(w for _, w in angles) / 2
    for v, w in sorted(angles):                     # медиана, взвешенная по длине строк
        half -= w
        if half <= 0:
            angle = v
            break
    total = sum(w for _, w in tall)
    vertical = sum(w for t, w in tall if t) / total if total else 0.0
    return out, angle, vertical, float(np.mean(r.scores)) if r.scores else 0.0


def _rotate(img, deg):
    return img.rotate(deg, expand=True, resample=3, fillcolor=tuple(int(c) for c in _background(img))) if deg else img


def _background(img):
    import numpy as np
    return np.median(np.asarray(img.resize((64, 64))).reshape(-1, 3), axis=0)


def blank(img):
    """Пустая страница: тёмных пикселей меньше 0,05%. Её не распознаём вовсе."""
    import numpy as np
    g = np.asarray(img.convert("L").resize((max(1, img.width // 4), max(1, img.height // 4))))
    if np.median(g) < 128:
        g = 255 - g
    return (g < np.median(g) - 60).mean() < 5e-4


def ocr_page(img):
    """Сущности на изображении. Наклонная страница распознаётся второй раз после выравнивания."""
    img = img.convert("RGB")
    if blank(img):
        return []
    turn = 0.0                                      # на сколько градусов против часовой повернули страницу
    words, angle, vertical, conf = _recognize(img)
    if not words or vertical > .5 or conf < .8:     # страница лежит на боку или вверх ногами
        best = (conf if words and vertical <= .5 else 0.0, 0)
        # вверх ногами детектор строк часто не находит ничего, тогда пробуем все повороты
        for t in (90, 270) if words and vertical > .5 else (180,) if words else (180, 90, 270):
            res = _recognize(_rotate(img, t))
            score = res[3] if res[2] <= .5 else 0.0  # строки после поворота должны стать горизонтальными
            if res[0] and score > best[0] + .05:
                best, (words, angle, vertical, conf), turn = (score, t), res, float(t)
            if best[0] > .8:
                break
    passes, tilt = [(turn, words)], abs(angle)
    for _ in range(2):                              # второй шаг уточняет большой угол
        if not .4 <= abs(angle) <= 40:
            break
        nxt = _recognize(_rotate(img, turn + angle))
        if nxt[3] < conf - .05:
            break
        turn += angle
        words, angle, _, conf = nxt
        passes.append((turn, words))
    # при наклоне до 1° первый проход читает текст правильно, а повторное распознавание выровненной
    # страницы иногда склеивает слова («ОльгаКонстантиновна»). Тогда берём проход, где нашлось больше
    # сущностей, при равенстве — выровненный: у него точнее рамки. При большем наклоне первый проход
    # находит обрывки и мусор, поэтому всегда берём выровненный.
    if tilt >= 1:
        passes = passes[-1:]
    scored = []
    for n, (t, ws) in enumerate(passes):
        size = _rotate(img, t).size if t else img.size
        found = entities(ws, *size)
        scored.append((len(found), n, t, found, size))
    _, _, turn, found, size = max(scored, key=lambda x: x[:2])
    if not turn:
        return found
    a = math.radians(turn)
    (w, h), (cw, ch) = img.size, size
    out = []
    for (x1, y1, x2, y2), t, c in found:            # рамка в исходном файле охватывает повёрнутый прямоугольник
        pts = [((x - cw / 2) * math.cos(a) - (y - ch / 2) * math.sin(a) + w / 2,
                (x - cw / 2) * math.sin(a) + (y - ch / 2) * math.cos(a) + h / 2) for x in (x1, x2) for y in (y1, y2)]
        b = [max(0, min(p[0] for p in pts)), max(0, min(p[1] for p in pts)), min(w, max(p[0] for p in pts)), min(h, max(p[1] for p in pts))]
        if b[0] < b[2] and b[1] < b[3]:
            out.append(([round(v, 1) for v in b], t, c))
    return out


def image_share(page):
    """Доля страницы, занятая картинками: скан, вставленный в PDF, занимает её почти целиком."""
    import pypdfium2.raw as raw
    l, b, r, t = page.get_bbox()
    area = 0.0
    for o in page.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=4):
        x1, y1, x2, y2 = o.get_bounds()
        area += max(0.0, min(x2, r) - max(x1, l)) * max(0.0, min(y2, t) - max(y1, b))
    return min(1.0, area / max(1e-6, (r - l) * (t - b)))


def to_page(box, rot, size):
    """Рамка в системе текста страницы -> в системе отрисованной страницы.

    /Rotate поворачивает страницу по часовой стрелке при показе; size — размер страницы без поворота."""
    (x1, y1, x2, y2), (w, h) = box, size
    f = {0: lambda x, y: (x, y), 90: lambda x, y: (h - y, x),
         180: lambda x, y: (w - x, h - y), 270: lambda x, y: (y, w - x)}[rot % 360]
    (a, b), (c, d) = f(x1, y1), f(x2, y2)
    return [min(a, c), min(b, d), max(a, c), max(b, d)]


def layer_words(page):
    """Слова текстового слоя PDF в пикселях 150 DPI, отсчёт от левого верхнего угла видимой области
    без учёта /Rotate; [] если слоя нет или это скан с парой служебных строк поверх картинки."""
    tp, k = page.get_textpage(), DPI / 72
    n = tp.count_chars()
    if n < 20 or n < SCAN_LAYER_CHARS and image_share(page) > .5:
        return []
    left, _, _, h = page.get_bbox()                 # верх видимой области (CropBox) в пунктах
    words, cur, box, xs = [], "", None, []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        if not ch.strip() or ch == "￾":
            if cur:
                words.append((cur, box, xs + [box[2]]))
            cur, box, xs = "", None, []
            continue
        l, b, r, t = tp.get_charbox(i, loose=True)
        # loose-рамка pdfium — от ascent до descent шрифта; в эталоне рамка строки выше на ~17% высоты
        c = ((l - left) * k, (h - t - .17 * (t - b)) * k, (r - left) * k, (h - b) * k)
        if box and (abs(c[1] - box[1]) > (box[3] - box[1]) * .6 or c[0] < box[0] or c[0] - box[2] > (box[3] - box[1])):
            words.append((cur, box, xs + [box[2]]))
            cur, box, xs = "", None, []
        cur += ch
        xs.append(c[0])
        box = c if box is None else (min(box[0], c[0]), min(box[1], c[1]), max(box[2], c[2]), max(box[3], c[3]))
    if cur:
        words.append((cur, box, xs + [box[2]]))
    return words


def layout(words):
    """Слова -> сегменты строк -> колонки/блоки. Возвращает список блоков из сегментов из слов."""
    rows = []
    for w in sorted(words, key=lambda w: (w[1][1] + w[1][3]) / 2):
        cy = (w[1][1] + w[1][3]) / 2
        if rows and rows[-1][0][1][1] <= cy <= rows[-1][0][1][3] and cy - (rows[-1][0][1][1] + rows[-1][0][1][3]) / 2 < .4 * (w[1][3] - w[1][1]):
            rows[-1].append(w)
        else:
            rows.append([w])
    segs = []
    for r in rows:
        r.sort(key=lambda w: w[1][0])
        seg = [r[0]]
        for w in r[1:]:
            if w[1][0] - seg[-1][1][2] > 1.6 * (w[1][3] - w[1][1]):
                segs.append(seg)
                seg = []
            seg.append(w)
        segs.append(seg)
    blocks = []
    for s in segs:
        x1, x2, y1, h = s[0][1][0], s[-1][1][2], s[0][1][1], s[0][1][3] - s[0][1][1]
        for b in reversed(blocks):
            l = b[-1]
            if min(x2, l[-1][1][2]) > max(x1, l[0][1][0]) and -.5 * h <= y1 - l[0][1][3] < 1.2 * h:
                b.append(s)
                break
        else:
            blocks.append([s])
    return blocks


def entities(words, width, height):
    text, spans = "", []
    for b in layout(words):
        for line_no, seg in enumerate(b):
            for w, box, xs in seg:
                spans.append((len(text), len(text) + len(w), box, xs, (id(b), line_no)))
                text += w + " "
            text = text[:-1] + "\n"
        text += "\n"
    out = []
    for s, e, t, conf in detect(text):
        lines = {}
        for a, b, (_, y1, _, y2), xs, ln in spans:
            lo, hi = max(a, s), min(b, e)
            if lo < hi:
                # сущность может быть частью слова: «(ПАО», «Тел.:+7…»
                lines.setdefault(ln, []).append((xs[lo - a], y1, xs[hi - a], y2))
        for bs in lines.values():
            x1, y1 = max(0, min(b[0] for b in bs)), max(0, min(b[1] for b in bs))
            x2, y2 = min(width, max(b[2] for b in bs)), min(height, max(b[3] for b in bs))
            if x1 < x2 and y1 < y2:
                out.append(([round(v, 1) for v in (x1, y1, x2, y2)], t, conf))
    return out


def to_rgb(im):
    """Любой режим PIL -> RGB 8 бит: 16-битные и float растягиваются по яркости, прозрачность — на белый фон."""
    import numpy as np
    from PIL import Image
    if im.mode in ("I", "I;16", "I;16B", "I;16L", "I;16N", "F"):
        a = np.asarray(im, dtype=np.float64)
        lo, hi = np.percentile(a, (.5, 99.5))
        im = Image.fromarray(np.clip((a - lo) * 255 / max(hi - lo, 1e-6), 0, 255).astype(np.uint8))
    if im.mode == "P" and "transparency" in im.info:
        im = im.convert("RGBA")
    if im.mode in ("RGBA", "LA", "PA", "RGBa", "La"):
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im.convert("RGBA"))
    return im.convert("RGB")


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
