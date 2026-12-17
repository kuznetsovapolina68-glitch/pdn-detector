"""Метрика из docs/solution_estimation.md: Q_c = F1_c * средний IoU_c, Q = среднее по классам."""
from collections import defaultdict
from functools import lru_cache


def iou_span(a, b):
    i = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    return i / ((a[1] - a[0]) + (b[1] - b[0]) - i)


def iou_box(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return w * h / (area(a) + area(b) - w * h)


def match(gold, pred, iou):
    """Максимум пар с IoU >= 0.5, затем максимум суммы IoU. Возвращает список (i, j, IoU)."""
    edges = [[(j, s) for j, p in enumerate(pred) if (s := iou(g, p)) >= .5] for g in gold]
    left, out = {i for i, e in enumerate(edges) if e}, []
    while left:                                     # независимо по связным компонентам
        comp, pj, grow = {left.pop()}, set(), True
        while grow:
            pj |= {j for i in comp for j, _ in edges[i]}
            new = {i for i in left if any(j in pj for j, _ in edges[i])}
            left -= new
            comp |= new
            grow = bool(new)
        order = sorted(comp)

        @lru_cache(None)
        def best(k, used):
            if k == len(order):
                return 0, 0.0, ()
            res = best(k + 1, used)
            for j, s in edges[order[k]]:
                if j not in used:
                    n, t, pairs = best(k + 1, used | {j})
                    res = max(res, (n + 1, t + s, ((order[k], j, s),) + pairs))
            return res
        out += best(0, frozenset())[2]
    return out


def score(docs, iou):
    """docs: список (gold, pred), элементы (тип, геометрия). Возвращает (Q, F1-macro, по классам, ошибки)."""
    st = defaultdict(lambda: [0, 0, 0, 0.0])        # tp, fp, fn, сумма IoU
    errors = []
    for n, (gold, pred) in enumerate(docs):
        for c in {t for t, _ in gold} | {t for t, _ in pred}:
            g, p = [x for t, x in gold if t == c], [x for t, x in pred if t == c]
            m = match(g, p, iou)
            gi, pi = {x[0] for x in m}, {x[1] for x in m}
            s = st[c]
            s[0] += len(m); s[1] += len(p) - len(m); s[2] += len(g) - len(m); s[3] += sum(x[2] for x in m)
            errors += [(n, "FN", c, x) for i, x in enumerate(g) if i not in gi]
            errors += [(n, "FP", c, x) for j, x in enumerate(p) if j not in pi]
            errors += [(n, f"IoU={v:.2f}", c, (g[i], p[j])) for i, j, v in m if v < .999]
    per = {}
    for c, (tp, fp, fn, s) in sorted(st.items()):
        f1 = 2 * tp / (2 * tp + fp + fn)
        per[c] = dict(tp=tp, fp=fp, fn=fn, f1=f1, iou=s / tp if tp else 0.0, q=f1 * s / tp if tp else 0.0)
    k = max(1, len(per))
    return sum(x["q"] for x in per.values()) / k, sum(x["f1"] for x in per.values()) / k, per, errors
