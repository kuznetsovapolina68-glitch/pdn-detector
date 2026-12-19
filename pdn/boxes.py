"""Строки, колонки и рамки сущностей."""
from .text import detect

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

