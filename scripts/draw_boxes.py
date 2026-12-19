"""Нарисовать рамки на страницах: зелёные — разметка, красные — предсказание. Для слайдов и разбора ошибок.

    python scripts/draw_boxes.py --data data/example --pred out --to out/boxes
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pdn.pdf import DPI  # noqa: E402

GREEN, RED = (0, 160, 70), (220, 30, 30)


def rows(p):
    p = Path(p)
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()] if p.exists() else []


def pages(path):
    from PIL import Image
    if path.suffix.lower() != ".pdf":
        return [Image.open(path).convert("RGB")]
    import pypdfium2 as pdfium
    return [p.render(scale=DPI / 72).to_pil().convert("RGB") for p in pdfium.PdfDocument(str(path))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/example")
    ap.add_argument("--pred", default="out")
    ap.add_argument("--to", default="out/boxes")
    ap.add_argument("--labels", action="store_true", help="подписать тип сущности")
    a = ap.parse_args()
    from PIL import ImageDraw

    gold = {(r["id"], r["page"]): r["entities"] for r in rows(f"{a.data}/labels/imgs_labels.jsonl")}
    pred = {(r["id"], r["page"]): r["entities"] for r in rows(f"{a.pred}/img_pred.jsonl")}
    src = next((d for n in ("images", "imgs") if (d := Path(a.data, "input", n)).is_dir()), None)
    if src is None:
        sys.exit(f"нет каталога images/ или imgs/ в {a.data}/input")
    out = Path(a.to)
    out.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.suffix.lower() not in (".pdf", ".png", ".jpg", ".jpeg"):
            continue
        for n, im in enumerate(pages(f)):
            d = ImageDraw.Draw(im)
            for ents, color, width in ((gold.get((f.stem, n), []), GREEN, 3), (pred.get((f.stem, n), []), RED, 2)):
                for e in ents:
                    d.rectangle(e["bbox"], outline=color, width=width)
                    if a.labels and color == RED:
                        d.text((e["bbox"][0], e["bbox"][1] - 11), e["type"], fill=color)
            im.save(out / f"{f.stem}_p{n}.png")
            print(out / f"{f.stem}_p{n}.png")


if __name__ == "__main__":
    main()
