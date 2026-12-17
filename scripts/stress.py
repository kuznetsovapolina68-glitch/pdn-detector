"""Проверка на независимых формулировках: data/stress.txt, разметка [[КЛАСС|текст]]."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pdn.metric import iou_span, score  # noqa: E402
from predict import predict_text  # noqa: E402

source = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "data/stress.txt")
docs, texts = [], []
for line in source.read_text("utf-8").splitlines():
    t, gold, pos = "", [], 0
    for m in re.finditer(r"\[\[(\w+)\|(.*?)\]\]", line):
        t += line[pos:m.start()]
        gold.append((m[1], (len(t), len(t) + len(m[2]))))
        t += m[2]
        pos = m.end()
    t += line[pos:]
    texts.append(t)
    docs.append((gold, [(e["type"], (e["start"], e["end"])) for e in predict_text(t)]))
q, f1, per, err = score(docs, iou_span)
for n, kind, c, x in err:
    print(kind, c, repr(texts[n][x[0]:x[1]]) if isinstance(x[0], int) else [texts[n][a:b] for a, b in x], "|", texts[n][:70])
tp, fp, fn = (sum(p[k] for p in per.values()) for k in ("tp", "fp", "fn"))
print(f"Q_text={q:.3f} F1-macro={f1:.3f} классов={len(per)} TP={tp} FP={fp} FN={fn}")
