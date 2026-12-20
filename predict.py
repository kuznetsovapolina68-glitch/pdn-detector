"""Детекция ПДн. Запуск и имена функций — как в бейзлайне GreenData.

    python predict.py --input /data/input --output /data/output
"""
import argparse
import json
import os
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from pdn.classes import CATEGORY

# по одному потоку OpenMP/BLAS на процесс: иначе с ростом числа воркеров обработка замедляется в десятки раз
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

IMAGE_EXT = (".pdf", ".png", ".jpg", ".jpeg")


def predict_text(text):
    from pdn.text import detect
    return [{"start": s, "end": e, "type": t, "category": CATEGORY[t], "confidence": round(c, 3)}
            for s, e, t, c in detect(text)]


def pdf_page_count(path):
    import pypdfium2
    return len(pypdfium2.PdfDocument(path))


def predict_image(path):
    """Список страниц; страница — список сущностей с bbox."""
    from pdn.pages import process
    return [[{"bbox": b, "type": t, "category": CATEGORY[t], "confidence": round(c, 3)} for b, t, c in page]
            for page in process(path)]


def _safe_text(doc):
    try:
        return doc["id"], predict_text(doc["text"])
    except Exception:                               # один сбойный документ не должен сорвать весь запуск
        traceback.print_exc(file=sys.stderr)
        return doc["id"], []


def _safe_image(path):
    try:
        return predict_image(path)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        try:
            return [[] for _ in range(pdf_page_count(path))] if path.lower().endswith(".pdf") else [[]]
        except Exception:
            return [[]]


def _run(pool, fn, items, **kw):
    """В пуле; если воркера убили по памяти — по одному в основном процессе, иначе файлы ответа останутся пустыми."""
    try:
        return list(pool.map(fn, items, **kw))
    except BrokenProcessPool:
        traceback.print_exc(file=sys.stderr)
        return [fn(x) for x in items]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    a = ap.parse_args()
    os.makedirs(a.output, exist_ok=True)

    docs = []
    text_in = os.path.join(a.input, "text_input.jsonl")
    if os.path.exists(text_in):
        with open(text_in, encoding="utf-8") as f:
            docs = [json.loads(line) for line in f if line.strip()]
    # в спецификации каталог называется images, в примере набора — imgs
    img_dir = next((d for n in ("images", "imgs") if os.path.isdir(d := os.path.join(a.input, n))), None)
    files = [os.path.join(img_dir, n) for n in sorted(os.listdir(img_dir)) if n.lower().endswith(IMAGE_EXT)] if img_dir else []

    with ProcessPoolExecutor(a.workers) as pool:
        with open(os.path.join(a.output, "text_pred.jsonl"), "w", encoding="utf-8") as out:   # текст записан до картинок
            for i, ents in _run(pool, _safe_text, docs, chunksize=8):
                out.write(json.dumps({"id": i, "entities": ents}, ensure_ascii=False) + "\n")
        with open(os.path.join(a.output, "img_pred.jsonl"), "w", encoding="utf-8") as out:
            for path, doc in zip(files, _run(pool, _safe_image, files)):
                doc_id = os.path.splitext(os.path.basename(path))[0]
                for n, ents in enumerate(doc):
                    out.write(json.dumps({"id": doc_id, "page": n, "entities": ents}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
