# Детекция ПДн в текстах и изображениях (кейс GreenData)

Находит 51 класс из `docs/classes.md` и пишет `text_pred.jsonl` и `img_pred.jsonl` в формате `docs/solution_estimation.md`.
Гибрид: правила с контекстом, морфология и NER для ФИО, OCR для сканов. Интернет при запуске не нужен.

## Запуск в Docker

Образ собирается без параметров; зависимости и веса моделей внутри, интернет при запуске не нужен.

```bash
docker build -t pdn .
```
Команда организаторов на эталонной машине. На CPU — та же команда без `--gpus`:

```bash
docker run --rm --gpus all --network none -v <каталог с данными>:/data/input:ro -v <пустой каталог для ответа>:/data/output pdn python predict.py --input /data/input --output /data/output
```
GPU не используется: в образе onnxruntime без CUDA, видеопамять 0 из 24 ГБ, поэтому `--gpus all` ничего не меняет (запуск с GPU не проверяли).
Образ 791 МБ. На машине с 2 vCPU и 2 ГиБ пример набора обрабатывается за 6 с, пик памяти 0,8 ГБ.
На примере набора:

```bash
docker run --rm --network none -v "$PWD/data/example/input":/data/input:ro -v "$PWD/out":/data/output pdn
```
По умолчанию не больше четырёх воркеров. На машине, где заметно больше четырёх ядер и есть запас памяти (около 0,7 ГБ на воркер), можно указать `--workers 8`.

## Запуск без Docker (Python 3.12+)

```bash
pip install -r requirements.txt
```
```bash
python predict.py --input data/example/input --output out
```

## Проверка

```bash
python scripts/evaluate.py -v
```
```bash
python scripts/stress.py
```
```bash
python scripts/robustness.py
```
```bash
python -m unittest discover -s tests -t .
```
Тесты страниц требуют `pip install -r requirements-dev.txt` (reportlab, только для тестов), иначе пропускаются.
Скорость и ресурсы: задержка p95 на текст и на страницу, время всего прогона, память, GPU.

```bash
python scripts/benchmark.py
```
Тот же замер внутри контейнера:

```bash
docker run --rm --network none -v "$PWD/scripts":/app/scripts:ro -v "$PWD/data/example/input":/data/example/input:ro pdn python scripts/benchmark.py --input /data/example/input
```

## Устройство

| Файл | Что делает |
|---|---|
| `predict.py` | вход и выход; имена `predict_text`, `pdf_page_count`, `main` как в бейзлайне |
| `pdn/text.py` | правила по форматам и полям, сборка всех детекторов |
| `pdn/address.py` | адреса |
| `pdn/jobs.py` | должности, организация в подписи |
| `pdn/common.py` | разрешение пересечений и общие шаблоны |
| `pdn/names.py` | фамилия, имя, отчество по отдельности |
| `pdn/pages.py` | точка входа для PDF и изображений |
| `pdn/pdf.py`, `pdn/ocr.py`, `pdn/boxes.py` | текстовый слой PDF, OCR с выравниванием, строки, колонки и рамки |
| `pdn/metric.py` | метрика организаторов, повторённая по описанию |
| `models/` | веса русской модели OCR; остальные веса ставятся с пакетами |
| `scripts/benchmark.py` | скорость и ресурсы: p95, время прогона, память, GPU |
