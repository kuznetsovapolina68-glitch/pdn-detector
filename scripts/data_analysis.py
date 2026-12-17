"""Анализ примера набора -> docs/data_analysis.md"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pdn.classes import CATEGORY, TYPES  # noqa: E402

D = ROOT / "data/example"
rows = lambda p: [json.loads(x) for x in (D / p).read_text("utf-8").splitlines() if x.strip()]
texts = {r["id"]: r["text"] for r in rows("input/text_input.jsonl")}
labels = {r["id"]: r["entities"] for r in rows("labels/text_labels.jsonl")}
images = rows("labels/imgs_labels.jsonl")


def kind(t):
    if re.search(r"^(?:GET|POST|PUT|DELETE) \S+ HTTP/|^curl ", t):
        return "HTTP-запрос"
    if re.search(r"(?m)^(?:- - - \[|\{\"ts\"|\[?\d{2,4}[-./]\w{2,3}[-./]\d{2,4}.*(?:INFO|WARN|ERROR|DEBUG))", t):
        return "лог"
    if re.search(r"(?m)^[A-Z_]+=", t) or t.lstrip().startswith("{"):
        return "конфиг или JSON"
    if len(re.findall(r"(?m)^(?:— |(?:\[\d\d:\d\d\] )?(?:Пользователь|Клиент|Посетитель|Поддержка|Служба поддержки): )", t)) >= 2:
        return "диалог"
    if len(re.findall(r"(?m)^[А-ЯЁA-Z][^:\n]{1,40}: \S", t)) >= 4:
        return "анкета или реквизиты"
    return "письмо или сообщение"


cnt, docs = Counter(), defaultdict(set)
for i, es in labels.items():
    for e in es:
        cnt[e["type"]] += 1
        docs[e["type"]].add(i)
img = Counter(e["type"] for r in images for e in r["entities"])
bad = [(i, e) for i, es in labels.items() for e in es if texts[i][e["start"]:e["end"]] != e["text"]]
bad_clean = sum(texts[i].replace("@fake.", "@")[e["start"]:e["end"]] != e["text"] for i, es in labels.items() for e in es)
wrong_cat = sum(CATEGORY[e["type"]] != e["category"] for es in labels.values() for e in es)
kinds = defaultdict(lambda: [0, 0, 0])
for i, t in texts.items():
    k = kinds[kind(t)]
    k[0] += 1
    k[1] += bool(labels[i])
    k[2] += len(labels[i])
total, public = sum(cnt.values()), [t for t in TYPES if CATEGORY[t] == "Общедоступные"]
lens = sorted(map(len, texts.values()))
rare = [t for t in TYPES if cnt[t] <= 3]
top = cnt.most_common(10)

o = [f"""# Анализ данных

Считает `python scripts/data_analysis.py` по `data/example`.

## Коротко
- {len(texts)} текстов, {total} сущностей, классов в наборе {len(cnt)} из {len(TYPES)}. Без сущностей {sum(not e for e in labels.values())} текста.
- Десять самых частых классов дают {sum(n for _, n in top) / total:.0%} сущностей. У {len(rare)} классов не больше трёх примеров.
- Разница между самым частым и самым редким классом: {max(cnt.values())} к {min(cnt.values())}.
- Длина текста: медиана {median(lens):.0f} символа, максимум {lens[-1]}; в правилах предел 25 000.
- Изображения: {len(images)} страницы, {sum(img.values())} рамки, {len(img)} классов. Для выводов о качестве этого мало.

## Что из этого следует
1. **Дисбаланс.** Метрика усредняет классы с равным весом, поэтому ОСАГО с одним примером весит столько же, сколько ФАМИЛИЯ с {cnt['ФАМИЛИЯ']}.
   Проверять нужно каждый класс, а не общий F1.
2. **Обучать модель на этом наборе нельзя:** у {sum(cnt[t] <= 10 for t in TYPES)} классов не больше десяти примеров. Поэтому правила и готовая NER-модель.
3. **В половине текстов искать нечего**, и там есть ловушки: версии ПО, похожие на IP, `traceId`, `userId`, номера платежей.
   Ложные срабатывания так же важны, как пропуски.

## Категории
В `classes.md` названы четыре категории: специальные, биометрические, общедоступные и иные. Классы задания (их {len(TYPES)}) относятся только
к двум: «Иные» — {len(TYPES) - len(public)}, «Общедоступные» — {len(public)} ({', '.join(public)}). Здоровье, убеждения и биометрию искать не требуется.
Категория однозначно определяется классом; в наборе расхождений с `classes.md` {wrong_cat}.

## Ошибка в разметке
Не совпадают с текстом {len(bad)} меток из {total} в {len({i for i, _ in bad})} текстах. В email вставлено `fake.`, а позиции посчитаны без вставки:
если её убрать, несовпадений {bad_clean}. Тексты: {', '.join(sorted({i for i, _ in bad}))}.

## Виды текстов
Вид определён простыми правилами, приблизительно.

| Вид | Текстов | С сущностями | Сущностей |
|---|---:|---:|---:|"""]
o += [f"| {k} | {a} | {b} | {c} |" for k, (a, b, c) in sorted(kinds.items(), key=lambda x: -x[1][2])]
o += ["", "## Распределение классов", "", "| Класс | Категория | Сущностей | Текстов | На изображениях | |", "|---|---|---:|---:|---:|---|"]
o += [f"| {t} | {CATEGORY[t]} | {cnt[t]} | {len(docs[t])} | {img[t] or '—'} | {'█' * round(cnt[t] / 2) or '▏'} |"
      for t in sorted(TYPES, key=lambda t: -cnt[t])]
(ROOT / "docs/data_analysis.md").write_text("\n".join(o) + "\n", "utf-8")
print("docs/data_analysis.md")
