# Лицензии компонентов

Требование кейса: только open-source и permissive-лицензии, без сторонних API. Ниже — всё, что попадает в образ после
`pip install -r requirements.txt` (проверено по метаданным установленных пакетов, Python 3.12, декабрь 2026), и модели.

Проверить заново:

```bash
python -c "from importlib.metadata import distributions as d; [print(x.metadata['Name'], x.version, x.metadata.get('License-Expression') or x.metadata.get('License','')[:40]) for x in d()]"
```

## Модели

| Модель | Откуда | Лицензия |
|---|---|---|
| `eslav_PP-OCRv5_mobile_rec` (распознавание, кириллица и латиница), `models/` | PaddleOCR, конвертация в ONNX | Apache-2.0 |
| `PP-OCRv6_det_small` (поиск строк), внутри пакета rapidocr | PaddleOCR, конвертация RapidOCR | Apache-2.0 |
| navec, slovnet NER (Natasha) | natasha | MIT |
| словари pymorphy2 (данные OpenCorpora) | pymorphy2-dicts-ru | код пакета MIT, **данные CC BY-SA 3.0** — GreenData подтвердила, что допустимо |

Источники: README RapidOCR (код Apache-2.0, модели получены из PaddleOCR и распространяются под Apache-2.0),
карточка `PaddlePaddle/eslav_PP-OCRv5_mobile_rec` на Hugging Face (apache-2.0). Модели лежат в образе, при запуске ничего не скачивается.

## Пакеты

| Пакет | Версия | Лицензия | Зачем |
|---|---|---|---|
| rapidocr | 3.10.1 | Apache-2.0 | OCR |
| onnxruntime | 1.32.0 | MIT | запуск моделей OCR |
| opencv-python-headless | 5.1.0.95 | Apache-2.0, **внутри FFmpeg (LGPL-2.1+)** | обработка изображений в rapidocr |
| pypdfium2 / PDFium | 5.15.2 | BSD-3-Clause, Apache-2.0 | чтение и отрисовка PDF |
| pillow | 13.0.0 | MIT-CMU | изображения |
| numpy | 2.5.5 | BSD-3-Clause (и 0BSD, MIT, Zlib, CC0 во вшитых частях) | |
| pyclipper | 1.4.0 | MIT | rapidocr |
| omegaconf, pyyaml, colorlog, flatbuffers, protobuf | | BSD, MIT, MIT, Apache-2.0, BSD-3-Clause | rapidocr, onnxruntime |
| requests, urllib3, idna, charset-normalizer | | Apache-2.0, MIT, BSD-3-Clause, MIT | rapidocr импортирует, сетью не пользуемся |
| natasha, slovnet, navec, razdel, yargy, ipymarkup | | MIT | NER для ФИО |
| pymorphy2, pymorphy2-dicts-ru, dawg-python, docopt | | MIT | морфология |
| intervaltree, sortedcontainers, six, packaging | | Apache-2.0, Apache-2.0, MIT, Apache-2.0 OR BSD-2-Clause | |
| reportlab (только `requirements-dev.txt`, в образ не входит) | 5.1.3 | BSD | генерация тестовых PDF |

## Не permissive и что с этим сделано

Ответы GreenData в чате кейса (записаны в REPORT.md в ветке Полины): **MPL-2.0 допустима, CC BY-SA 3.0 для данных допустима,
про LGPL ответа пока нет.**

| Компонент | Лицензия | Как попадает | Решение |
|---|---|---|---|
| certifi | MPL-2.0 (GreenData: допустимо) | rapidocr → requests | не обязательно, но **можно удалить из образа**: нужен только для HTTPS-загрузки моделей; `pdn/pages.py` ставит заглушку, если пакета нет |
| tqdm | MPL-2.0 AND MIT (GreenData: допустимо) | rapidocr (полоса загрузки моделей) | не обязательно, **можно удалить**, заглушка в `pdn/pages.py` |
| shapely (GEOS внутри) | BSD-3-Clause, GEOS — LGPL-2.1 (ответа нет) | rapidocr, только площадь и периметр рамки строки | **можно удалить**: в `pdn/pages.py` точная замена `Polygon` на numpy, расхождение с shapely ≤ 1e-14 |
| FFmpeg внутри opencv-python-headless (`libavcodec`, `libavformat`, `libswscale` и др.) | LGPL-2.1+ | колесо OpenCV с PyPI | не удаляется: `cv2` слинкован с ним напрямую. Мы его не вызываем (видео не читаем). Варианты ниже |
| libgfortran внутри opencv-python-headless | GPL-3.0 с GCC Runtime Library Exception | колесо OpenCV (OpenBLAS) | исключение разрешает распространять без требований GPL; на практике считается допустимым |

Проверено: в окружении без certifi, tqdm и shapely `img_pred.jsonl` на примере набора совпадает бит в бит,
`tests/test_pages.py` проходит.

**Предложение для Dockerfile (зона Фёдора)**, строка после установки зависимостей. Главное — shapely (LGPL); certifi и tqdm
GreenData разрешила, их удаление только делает образ чище:

```dockerfile
RUN pip uninstall -y shapely certifi tqdm
```

Существующая проверка в Dockerfile (`_ocr()` при сборке) сразу покажет, если заглушки не сработают.

**FFmpeg в OpenCV — вопрос к GreenData остаётся открытым.** Варианты, если они сочтут LGPL недопустимым:
1. Собрать OpenCV из исходников без FFmpeg: `pip install --no-binary opencv-python-headless opencv-python-headless`
   с `CMAKE_ARGS="-DWITH_FFMPEG=OFF -DWITH_OPENBLAS=OFF"`. Сборка образа станет на 20–40 минут дольше; время сборки в замер не входит.
2. Оставить как есть: FFmpeg подключён динамически и не изменён, это обычный для LGPL сценарий использования.
