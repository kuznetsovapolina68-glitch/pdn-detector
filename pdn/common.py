"""Общее для всех детекторов."""
import re


def rx(p, f=re.I):
    return re.compile(p, f)


DATE = (r"(?<![\d.])(?:\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d\d|(?:19|20)\d\d[-./]\d{2}[-./]\d{2}|\d{1,2}\s(?:января|февраля|марта|апреля|мая|"
        r"июня|июля|августа|сентября|октября|ноября|декабря)\s(?:19|20)\d\d(?:\s(?:года|г\.))?)(?![\d])")


def line_bounds(text, s, e):
    return text.rfind("\n", 0, s) + 1, (text.find("\n", e) if text.find("\n", e) >= 0 else len(text))


def resolve(c):
    """Без пересечений: сначала увереннее, затем длиннее (внешняя сущность важнее вложенной)."""
    kept = []
    for x in sorted(set(c), key=lambda x: (-x[3], x[0] - x[1], x[0])):
        if all(x[1] <= k[0] or x[0] >= k[1] for k in kept):
            kept.append(x)
    return sorted(kept)
