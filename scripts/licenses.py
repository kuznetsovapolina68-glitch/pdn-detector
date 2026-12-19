"""Лицензии всех установленных пакетов, включая косвенные зависимости. Без сети.

    python scripts/licenses.py            # таблица
    python scripts/licenses.py --check    # код 1, если есть GPL/LGPL/AGPL или неизвестная лицензия
"""
import argparse
import re
import sys
from importlib import metadata

RISKY = re.compile(r"\b(A?GPL|LGPL|GNU)\b", re.I)
SKIP = {"pip", "setuptools", "wheel"}


def license_of(dist):
    m = dist.metadata
    expr = m.get("License-Expression")
    if expr:
        return expr
    classes = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    if classes:
        return "; ".join(classes)
    text = (m.get("License") or "").strip().splitlines()
    return text[0][:60] if text and len(text[0]) < 120 else "?"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    rows = sorted({(d.metadata["Name"].lower(), d.version, license_of(d)) for d in metadata.distributions()
                   if d.metadata["Name"] and d.metadata["Name"].lower() not in SKIP})
    print("| Пакет | Версия | Лицензия |\n|---|---|---|")
    for name, ver, lic in rows:
        print(f"| {name} | {ver} | {lic} |")
    bad = [r for r in rows if RISKY.search(r[2]) or r[2] == "?"]
    if bad:
        print("\nПроверить вручную:", ", ".join(f"{n} ({l})" for n, _, l in bad), file=sys.stderr)
    sys.exit(1 if a.check and bad else 0)


if __name__ == "__main__":
    main()
