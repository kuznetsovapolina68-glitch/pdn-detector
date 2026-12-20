"""Слова и координаты текстового слоя PDF при 150 DPI."""
DPI = 150
SCAN_LAYER_CHARS = 300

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

