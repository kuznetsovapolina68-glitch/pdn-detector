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
DIGIT_FIX = str.maketrans("ОоOoЗзБбlI|", "00003366111")


@lru_cache(1)
def _ocr():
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


LATIN = str.maketrans("ABCEHKMOPTXaceopxy", "АВСЕНКМОРТХасеорху")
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


def ocr_page(img):
    """Сущности на изображении. Наклонная страница распознаётся второй раз после выравнивания."""
    img = img.convert("RGB")
    turn = 0.0                                      # на сколько градусов против часовой повернули страницу
    cur = img
    words, angle, vertical, conf = _recognize(cur)
    if words and (vertical > .5 or conf < .8):      # страница лежит на боку или вверх ногами
        best = (conf if vertical <= .5 else 0.0, 0)
        for t in (90, 270) if vertical > .5 else (180,):
            res = _recognize(_rotate(img, t))
            if res[3] > best[0] + .05:
                best, (words, angle, vertical, conf), turn = (res[3], t), res, float(t)
    for _ in range(2):                              # второй шаг уточняет большой угол
        if not .4 <= abs(angle) <= 40:
            break
        nxt = _recognize(_rotate(img, turn + angle))
        if nxt[3] < conf - .05:
            break
        turn += angle
        words, angle, _, conf = nxt
    cur = _rotate(img, turn)
    found = entities(words, *cur.size)
    if not turn:
        return found
    a = math.radians(turn)
    (w, h), (cw, ch) = img.size, cur.size
    out = []
    for (x1, y1, x2, y2), t, c in found:            # рамка в исходном файле охватывает повёрнутый прямоугольник
        pts = [((x - cw / 2) * math.cos(a) - (y - ch / 2) * math.sin(a) + w / 2,
                (x - cw / 2) * math.sin(a) + (y - ch / 2) * math.cos(a) + h / 2) for x in (x1, x2) for y in (y1, y2)]
        b = [max(0, min(p[0] for p in pts)), max(0, min(p[1] for p in pts)), min(w, max(p[0] for p in pts)), min(h, max(p[1] for p in pts))]
        if b[0] < b[2] and b[1] < b[3]:
            out.append(([round(v, 1) for v in b], t, c))
    return out


def layer_words(page):
    """Слова текстового слоя PDF в пикселях 150 DPI; [] если слоя нет."""
    tp, k = page.get_textpage(), DPI / 72
    h, n = page.get_height(), tp.count_chars()
    if n < 20:
        return []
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
        c = (l * k, (h - t - .17 * (t - b)) * k, r * k, (h - b) * k)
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


def process(path):
    """Список страниц, каждая — список (рамка, тип, уверенность)."""
    from PIL import Image
    if Path(path).suffix.lower() != ".pdf":
        with Image.open(path) as im:                # без поворота по EXIF: координаты исходного файла
            return [ocr_page(im)]
    import pypdfium2 as pdfium
    pdf, pages = pdfium.PdfDocument(path), []
    for p in pdf:
        w, h = p.get_width() * DPI / 72, p.get_height() * DPI / 72
        words = layer_words(p)
        pages.append(entities(words, w, h) if words else ocr_page(p.render(scale=DPI / 72).to_pil()))
    return pages
