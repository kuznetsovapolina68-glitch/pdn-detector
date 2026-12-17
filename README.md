# Детекция ПДн в текстах и изображениях (кейс GreenData)

Находит 51 класс из `docs/classes.md` и пишет `text_pred.jsonl` и `img_pred.jsonl` в формате `docs/solution_estimation.md`.
Гибрид: правила с контекстом, морфология и NER для ФИО, OCR для сканов. Интернет при запуске не нужен.

## Запуск в Docker

```bash
docker build -t pdn .
```
```bash
docker run --rm --network none -v "$PWD/data/example/input":/data/input:ro -v "$PWD/out":/data/output pdn
```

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

## Устройство

| Файл | Что делает |
|---|---|
| `predict.py` | вход и выход; имена `predict_text`, `pdf_page_count`, `main` как в бейзлайне |
| `pdn/text.py` | правила по форматам и полям, сборка всех детекторов |
| `pdn/address.py` | адреса |
| `pdn/jobs.py` | должности, организация в подписи |
| `pdn/common.py` | разрешение пересечений и общие шаблоны |
| `pdn/names.py` | фамилия, имя, отчество по отдельности |
| `pdn/pages.py` | PDF и изображения: текстовый слой или OCR, рамки по строкам |
| `pdn/metric.py` | метрика организаторов, повторённая по описанию |
| `models/` | веса русской модели OCR; остальные веса ставятся с пакетами |
