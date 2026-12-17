"""Score по формулам GreenData на примере набора.

    python scripts/evaluate.py --data data/example --pred out [-v]

В примере набора в каждый email вставлено «fake.», а позиции разметки посчитаны для текста без вставки.
Поэтому по умолчанию разметка сдвигается под выданный текст; --raw-labels оценивает по ней как есть.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pdn.metric import iou_box, iou_span, score  # noqa: E402


def rows(p):
    return [json.loads(x) for x in Path(p).read_text("utf-8").splitlines() if x.strip()]


def fix(text, ents):
    """Перенести позиции из текста без «fake.» в выданный текст."""
    pos, n = [], 0
    cuts = [(m.start() + 1, m.end()) for m in re.finditer(r"@fake\.", text)]
    keep = [i for i in range(len(text)) if not any(a <= i < b for a, b in cuts)]
    clean = "".join(text[i] for i in keep)
    if not cuts or any(clean[e["start"]:e["end"]] != e["text"] for e in ents):
        return ents
    return [{**e, "start": keep[e["start"]], "end": keep[e["end"] - 1] + 1} for e in ents]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/example")
    ap.add_argument("--pred", default="out")
    ap.add_argument("--raw-labels", action="store_true")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    texts = {r["id"]: r["text"] for r in rows(f"{a.data}/input/text_input.jsonl")}
    pred = {r["id"]: r["entities"] for r in rows(f"{a.pred}/text_pred.jsonl")}
    docs, ids = [], []
    for r in rows(f"{a.data}/labels/text_labels.jsonl"):
        g = r["entities"] if a.raw_labels else fix(texts[r["id"]], r["entities"])
        docs.append(([(e["type"], (e["start"], e["end"])) for e in g],
                     [(e["type"], (e["start"], e["end"])) for e in pred.get(r["id"], [])]))
        ids.append(r["id"])
    qt, ft, per, err = score(docs, iou_span)
    if a.v:
        for n, kind, c, x in err:
            t = texts[ids[n]]
            f = lambda s: repr(t[s[0]:s[1]])
            print(ids[n], kind, c, f(x) if isinstance(x[0], int) else " / ".join(map(f, x)))
    gi = {(r["id"], r["page"]): r["entities"] for r in rows(f"{a.data}/labels/imgs_labels.jsonl")}
    pi = {(r["id"], r["page"]): r["entities"] for r in rows(f"{a.pred}/img_pred.jsonl")}
    docs = [([(e["type"], e["bbox"]) for e in g], [(e["type"], e["bbox"]) for e in pi.get(k, [])]) for k, g in gi.items()]
    qi, fi, peri, err = score(docs, iou_box)
    if a.v:
        for e in err:
            print("IMG", *e)
        for n, p in (("текст", per), ("изображения", peri)):
            print(n, {c: round(x["q"], 2) for c, x in p.items() if x["q"] < .95})
    print(f"Q_text={qt:.3f} (F1-macro {ft:.3f}, классов {len(per)})  Q_img={qi:.3f} (F1-macro {fi:.3f}, классов {len(peri)})  "
          f"Score={.7 * qt + .3 * qi:.3f}")


if __name__ == "__main__":
    main()
