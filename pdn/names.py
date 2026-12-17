"""ФИО по частям: морфология pymorphy2 (словарные пометы Name/Surn/Patr) + NER Natasha."""
import inspect
import re
import sys
import types
from functools import lru_cache

# pymorphy2 0.9.1 рассчитан на старый Python: подставляем убранные из стандартной поставки вещи
if not hasattr(inspect, "getargspec"):
    inspect.getargspec = lambda f: inspect.getfullargspec(f)[:4]
try:
    import pkg_resources  # noqa: F401
except ImportError:
    sys.modules["pkg_resources"] = types.SimpleNamespace(iter_entry_points=lambda *a, **k: [])

import pymorphy2  # noqa: E402
import pymorphy2_dicts_ru  # noqa: E402

_morph = pymorphy2.MorphAnalyzer(path=pymorphy2_dicts_ru.get_path())
CAP = r"(?:[А-ЯЁ][а-яё]+(?:-[А-ЯЁа-яё][а-яё]+)?|[А-ЯЁ]{2,}(?:-[А-ЯЁ]{2,})?)(?![А-Яа-яЁё])"
INI = r"[А-ЯЁ]\."
TOKEN = re.compile(rf"(?<![А-Яа-яЁёA-Za-z\d]){CAP}|(?<![А-Яа-яЁё]){INI}(?![А-Яа-яЁё]{{2}}[а-яё]*\.)|(?<=\.){INI}")
PATR = re.compile(r"(?:(?:[оеё]вич|ьич|[кмт]ич)(?:а|у|ем|е)?|(?:[оеё]вн|ичн|иничн)(?:а|ы|е|у|ой))$", re.I)


@lru_cache(50000)
def kinds(w: str) -> dict:
    """{'N': вес имени, 'S': фамилии, 'P': отчества, 'G': географии, 'X': прочего}."""
    r = dict.fromkeys("NSPGX", 0.0)
    if PATR.search(w) and len(w) > 5:
        r["P"] = 1.0
    for p in _morph.parse(w.split("-")[-1]):
        g = p.tag.grammemes
        k = "N" if "Name" in g else "S" if "Surn" in g else "P" if "Patr" in g else "G" if "Geox" in g else "X"
        r[k] = max(r[k], p.score if p.is_known or k != "X" else p.score / 2)
    r["known"] = _morph.word_is_known(w.lower())
    return r


def is_geo(w: str) -> bool:
    return kinds(w)["G"] > 0


def find(text: str, per_spans, add):
    """add(start, end, тип, уверенность)."""
    toks = [(m.start(), m.end(), m.group()) for m in TOKEN.finditer(text)]
    in_per = lambda s, e: any(a < e and s < b for a, b in per_spans)
    ini = lambda t: t[2].endswith(".")
    N = lambda t: not ini(t) and kinds(t[2])["N"] > 0
    P = lambda t: not ini(t) and kinds(t[2])["P"] > 0

    def S(t):
        if ini(t):
            return False
        k = kinds(t[2])
        if t[2].isupper() and len(t[2]) < 3:        # аббревиатура: «Мария ДБ»
            return False
        return k["S"] > 0 or ((not k["known"] or in_per(t[0], t[1])) and k["P"] < 1)
    used = set()

    def emit(i, pattern, conf):
        for k, c in enumerate(pattern):
            a, b, _ = toks[i + k]
            add(a, b, {"S": "ФАМИЛИЯ", "N": "ИМЯ", "P": "ОТЧЕСТВО"}[c], conf)
            used.add(i + k)

    gap = [text[toks[i][1]:toks[i + 1][0]] for i in range(len(toks) - 1)]
    ok = lambda i: i < len(gap) and re.fullmatch(r"[ \t ]{0,2}|[ \t]*\n[ \t]*", gap[i])
    same = lambda i: i < len(gap) and re.fullmatch(r"[ \t ]{0,2}", gap[i])
    i = 0
    while i < len(toks):
        t = toks[i:i + 3]
        pat, conf = None, .9
        if len(t) == 3 and ok(i) and ok(i + 1) and (same(i) or same(i + 1)):
            a, b, c = t
            if P(c) and not ini(a) and not ini(b) and (N(b) or S(a) or in_per(a[0], a[1])):
                pat, conf = "SNP", .97
            elif P(b) and N(a) and S(c) and same(i):
                pat, conf = ("NPS", .96) if same(i + 1) or in_per(c[0], c[1]) else ("NP", .9)
            elif same(i) and same(i + 1) and ini(b) and ini(c) and S(a):
                pat, conf = "SNP", .92
            elif same(i) and same(i + 1) and ini(a) and ini(b) and S(c):
                pat, conf = "NPS", .92
        if not pat and len(t) >= 2 and same(i):
            a, b = t[:2]
            if N(a) and P(b):
                pat = "NP"
            elif ini(a) and not ini(b) and kinds(b[2])["S"] > 0 and in_per(b[0], b[1]):
                pat, conf = "NS", .7
            elif ini(b) and not ini(a) and kinds(a[2])["S"] > 0 and in_per(a[0], a[1]):
                pat, conf = "SN", .7
            elif not ini(a) and not ini(b) and not (b[2].isupper() and len(b[2]) < 3 and not a[2].isupper()):
                ka, kb = kinds(a[2]), kinds(b[2])
                per = in_per(a[0], a[1]) or in_per(b[0], b[1])
                # «Роман Павлов» / «Павлов Роман»: имя там, где его вес выше
                if N(b) and (ka["S"] > 0 or (per and not ka["known"])) and (not N(a) or kb["N"] >= ka["N"]):
                    pat, conf = "SN", .85 if per else .7
                elif N(a) and (kb["S"] > 0 or (per and not kb["known"])):
                    pat, conf = "NS", .85 if per else .7
        if pat and text[toks[i][0] - 1:toks[i][0]] == "«" and text[toks[i + len(pat) - 1][1]:][:1] == "»":
            used.update(range(i, i + len(pat)))     # название в кавычках, а не человек: «Иван Грозный»
            i += len(pat)
        elif pat:
            emit(i, pat, conf)
            i += len(pat)
        else:
            i += 1
    for m in re.finditer(r"на имя\s+([A-Z][A-Za-z]+)\s([A-Z][A-Za-z-]+)(?!\w)", text):
        add(*m.span(1), "ИМЯ", .9)
        add(*m.span(2), "ФАМИЛИЯ", .9)
    for i, t in enumerate(toks):                    # одиночные — только если их подтвердил NER
        if i in used or ini(t) or not in_per(t[0], t[1]):
            continue
        k = kinds(t[2])
        if max(k["N"], k["S"]) <= max(k["X"], k["G"]):
            continue
        add(t[0], t[1], "ИМЯ" if k["N"] >= k["S"] else "ФАМИЛИЯ", .6)
