"""Скорость и ресурсы: задержка на документ, время всего прогона, память, GPU.

    python scripts/benchmark.py [--input data/example/input] [--scans 12] [--runs 3]

Задержка меряется в одном процессе после загрузки моделей. Время прогона — снаружи, как у организаторов:
от запуска predict.py до его завершения, вместе с загрузкой моделей. --scans — сколько копий скана из примера
положить во вход, чтобы измерить пропускную способность OCR.
"""
import argparse
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from predict import IMAGE_EXT, predict_image, predict_text  # noqa: E402


def stats(xs):
    xs = sorted(xs)
    return f"медиана {xs[len(xs) // 2]:9.1f} мс   p95 {xs[min(len(xs) - 1, int(.95 * len(xs)))]:9.1f} мс   max {xs[-1]:9.1f} мс"


def full_run(inp, runs):
    """Медиана времени N запусков predict.py на каталоге inp (выход — во временную папку)."""
    with tempfile.TemporaryDirectory() as out:
        ts = []
        for _ in range(runs):
            t = time.perf_counter()
            subprocess.run([sys.executable, str(ROOT / "predict.py"), "--input", str(inp), "--output", out], check=True)
            ts.append(time.perf_counter() - t)
    return sorted(ts)[len(ts) // 2]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default=str(ROOT / "data/example/input"))
    ap.add_argument("--scans", type=int, default=12, help="копий скана в проверке пропускной способности, 0 — пропустить")
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    src = Path(a.input)
    docs = [json.loads(x) for x in (src / "text_input.jsonl").read_text("utf-8").splitlines() if x.strip()] \
        if (src / "text_input.jsonl").exists() else []
    files = sorted(p for d in ("images", "imgs") if (src / d).is_dir() for p in (src / d).iterdir() if p.suffix.lower() in IMAGE_EXT)

    print(f"{platform.system()} {platform.machine()}, процессоров {os.cpu_count()}, Python {platform.python_version()}, "
          f"воркеров по умолчанию {min(4, os.cpu_count() or 1)}")
    for d in docs:
        predict_text(d["text"])                         # прогрев: загрузка моделей
    lat = []
    for _ in range(3):
        for d in docs:
            t = time.perf_counter()
            predict_text(d["text"])
            lat.append((time.perf_counter() - t) * 1000)
    if lat:
        print(f"Текст, {len(docs)} документов x3: {stats(lat)}")
    for p in files:
        ts, kind = [], page_kind(p)
        for _ in range(3):
            t = time.perf_counter()
            predict_image(str(p))
            ts.append((time.perf_counter() - t) * 1000)
        print(f"{'Текстовый слой' if kind == 'text' else 'Скан (OCR)':14} {p.name}: медиана {sorted(ts)[1]:9.1f} мс   max {max(ts):9.1f} мс")
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(f"Память одного процесса со всеми моделями: {rss / 2**20 if sys.platform == 'darwin' else rss / 1024:.0f} МБ")
    import onnxruntime
    print("GPU: не используется, видеопамять 0 МБ (в образе onnxruntime без CUDA-провайдера)"
          if "CUDAExecutionProvider" not in onnxruntime.get_available_providers() else "GPU: доступен CUDA-провайдер")

    print(f"Весь прогон примера predict.py, медиана из {a.runs}: {full_run(src, a.runs):.1f} с")
    scan = next((p for p in files if page_kind(p) == "scan"), None)
    if a.scans and scan:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "images").mkdir()
            for i in range(a.scans):
                shutil.copy(scan, Path(tmp) / "images" / f"scan_{i:03d}{scan.suffix}")
            med = full_run(Path(tmp), a.runs)
        print(f"{a.scans} сканов, медиана из {a.runs}: {med:.1f} с, {med / a.scans:.2f} с/страница, "
              f"за 2 часа ≈ {7200 * a.scans / med:.0f} страниц")
    cgroup = Path("/sys/fs/cgroup/memory.peak")        # внутри контейнера: всё, что запускалось выше, вместе с воркерами
    if cgroup.exists():
        print(f"Пик памяти контейнера за все прогоны (cgroup memory.peak): {int(cgroup.read_text()) / 2**20:.0f} МБ")


def page_kind(p):
    """'text' — у первой страницы есть текстовый слой, иначе 'scan'."""
    if p.suffix.lower() != ".pdf":
        return "scan"
    import pypdfium2 as pdfium
    return "text" if pdfium.PdfDocument(str(p))[0].get_textpage().count_chars() >= 20 else "scan"


if __name__ == "__main__":
    main()
