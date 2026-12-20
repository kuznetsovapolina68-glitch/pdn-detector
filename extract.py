"""Текст и рамки слов из PDF или изображения без поиска ПДн (отладка OCR).

    python extract.py data/example/input/imgs/19_audit_7743380443.pdf --output out/19.json [--force-ocr]
"""
import argparse
import json
from pathlib import Path

from pdn.document_ocr import extract


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--force-ocr", action="store_true", help="распознавать PDF даже при наличии текстового слоя")
    a = ap.parse_args()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps({"pages": extract(a.input, a.force_ocr)}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
