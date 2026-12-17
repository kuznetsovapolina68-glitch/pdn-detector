"""Адреса: улица — опора, город, индекс, дом и страна ищутся рядом с ней."""
import re

from . import names
from .common import rx

W = r"[А-ЯЁ][А-Яа-яё]*(?:-[А-Яа-яё\d]+)*"
ST_PRE = r"(?:улиц[аеыу]|ул\.?|проспект[еа]?|пр-к?т\.?|просп\.|пр\.|переул(?:ок|ке)|пер\.|шоссе|ш\.|набережн(?:ая|ой)|наб\.|бульвар[еа]?|б-р|площад[ьи]|пл\.|проезд[еа]?|аллея|тракт|мкр\.?|микрорайон|линия)"
ST_POST = r"(?:улиц[аеыу]|ул\.|проспект[еа]?|пр-к?т|просп\.|пр\.|переул(?:ок|ке)|пер\.|шоссе|ш\.|набережн(?:ая|ой)|наб\.|бульвар[еа]?|б-р|площад[ьи]|пл\.|проезд[еа]?|аллея|тракт)"
NUMW = r"(?:\d+-?(?:я|й|ая|ый|ой|го)?\s)?"
STREET = re.compile(rf"(?<!\w)(?:(?i:{ST_PRE})\s?{NUMW}{W}(?:\s{W})*(?:\s\d+-?(?:я|й|ая|ый)(?!\w))?|{NUMW}{W}(?:\s{W}){{0,2}}\s(?i:{ST_POST})(?!\w))")
TWO_WORD_CITY = re.compile(r"(?:Нижн|Велик|Набережн|Минеральн|Стар|Сергиев|Вышн|Больш|Верхн|Южн|Красн)[а-яё]*\s[А-ЯЁ]")
UNIT = r"(?:корпус|корп\.?|кор\.?|квартира|кв\.?|к\.?|строение|стр\.?|литера?|лит\.?|офис|оф\.?|помещение|пом\.?|комната|комн\.?|этаж|эт\.?|подъезд|под\.)"
HNUM = r"\d+(?:\s?[А-Яа-я](?![а-яё.]))?(?:[/-]\d+[А-Яа-я]?(?![а-яё\d]))?"
HOUSE = rx(rf"(?<!\w)(?:дом|д\.?|домовладение|вл\.|влд\.)\s?{HNUM}(?:,?\s{{0,2}}{UNIT}\s?№?\s?(?:{HNUM}|(?-i:[А-Я])(?!\w)))*")
HOUSE_BARE = rx(rf"^[,\s]{{1,2}}(?P<v>{HNUM}(?:,?\s{{0,2}}{UNIT}\s?{HNUM})*)(?!\d)")
UNIT_ONLY = rx(rf"(?<!\w)(?:квартира|кв\.|офис|оф\.|помещение|пом\.)\s?{HNUM}(?:,?\s{{0,2}}{UNIT}\s?{HNUM})*")
CITY = re.compile(rf"(?<!\w)(?i:г\.|гор\.|город[еа]?|пос\.|пос[её]лок|пгт\.?|с\.|село|дер\.|деревня|станица|ст-ца|рп\.?|п\.) ?{W}(?:[ -]на[ -]{W})?(?: (?!{ST_PRE}){W})?")
REGION = re.compile(rf"(?<!\w)(?:{W}(?:ая|ой|ую|ий|ого|ому|ом)\s(?:область|области|обл\.?|край|края|крае|автономный округ|АО|р-н|район\w?)(?!\w)|"
                    rf"(?:Республик[аеи]|Респ\.)\s{W}(?:\s\({W}\))?|вн\.\s?тер\.\s?г\.\s?муниципальный округ(?:\s{W})?)")
COUNTRY = rx(r"(?<!\w)(?:Росси[яиюей]{1,2}|Российск(?:ая|ой|ую) Федераци[яиюей]{1,2}|РФ|Беларус[ьи]ю?|Белоруссия|Казахстан(?:а|е)?|Украин[аеы]|Армени[яи]|"
             r"Грузи[яи]|Узбекистан(?:а|е)?|Киргизи[яи]|Кыргызстан|Таджикистан(?:а|е)?|Азербайджан(?:а|е)?|Молдов[аы]|Туркменистан|Кита[йяе]|Турци[яи]|"
             r"Германи[яи]|Франци[яи]|Итали[яи]|Испани[яи]|Польш[аеи]|США|Великобритани[яи]|Инди[яи]|Япони[яи]|Израил[ья]|Серби[яи]|Финлянди[яи])(?!\w)", 0)


def find(text, add):
    anchors = []
    for m in STREET.finditer(text):
        add(m.start(), m.end(), "УЛИЦА", .93)
        anchors.append(m.span())
        h = HOUSE_BARE.match(text[m.end():m.end() + 60])
        if h:
            add(m.end() + h.start("v"), m.end() + h.end("v"), "ДОМ_КВАРТИРА", .85)
    near = lambda s, e, w: any(a - w <= e and s <= b + w for a, b in anchors)
    for r in (HOUSE, UNIT_ONLY):
        for m in r.finditer(text):
            if near(m.start(), m.end(), 60) or r is HOUSE and re.search(r"(?i)адрес|прожив", text[max(0, m.start() - 80):m.start()]):
                add(m.start(), m.end(), "ДОМ_КВАРТИРА", .92 if r is HOUSE else .8)
                anchors.append(m.span())
    for m in REGION.finditer(text):
        add(m.start(), m.end(), "МЕСТОПОЛОЖЕНИЕ", .9)
    for m in COUNTRY.finditer(text):
        add(m.start(), m.end(), "СТРАНА", .8)
        if near(m.start(), m.end(), 80):
            anchors.append(m.span())
    for m in re.finditer(r"(?<![\w.,/-])\d{6}(?![\w/-]|\.\d)", text):
        right = text[m.end():m.end() + 40]
        if near(m.start(), m.end(), 70) and (re.match(r"\s*,|\s+[гГ]\.|\s+[А-ЯЁ]", right) or re.search(r",\s*$", text[max(0, m.start() - 4):m.start()])) \
                or re.match(r",?\s*(?:г\.|Росси|РФ|[А-ЯЁ][а-яё]+(?:ая|ий) (?:обл|край))", right):
            add(m.start(), m.end(), "ИНДЕКС", .88)
            anchors.append(m.span())
    for m in CITY.finditer(text):
        addr = near(m.start(), m.end(), 60) or re.search(r"(?i)адрес|прожив|регистрац|прописан", text[max(0, m.start() - 60):m.start()])
        if m[0][0] in "сСпП" and not addr:
            continue
        add(m.start(), m.end(), "ГОРОД" if addr else "МЕСТОПОЛОЖЕНИЕ", .9 if addr else .7)
    for m in re.finditer(rf"(?<![\w«-]){W}(?:\s{W})?(?![\w»])", text):       # город без «г.»
        w = m[0].split()[0]
        if TWO_WORD_CITY.match(m[0]):               # «Нижнем Новгороде», «Великий Новгород»
            w = m[0]
        if names.is_geo(w.split()[-1]) and not COUNTRY.match(w):
            s, e = m.start(), m.start() + len(w)
            addr = near(s, e, 45) and re.search(r"[,:\n]\s*$|^$", text[max(0, s - 3):s]) and re.match(r"\s*(?:[,\n]|$)", text[e:e + 3])
            k = names.kinds(w.split()[-1])
            if addr:
                add(s, e, "ГОРОД", .88)
            elif k["G"] >= max(k["N"], k["S"], k["X"]) and re.search(r"(?i)(?:^|[\s(])(?:в|из|под|около|до|на)\s$", text[max(0, s - 7):s]):
                add(s, e, "МЕСТОПОЛОЖЕНИЕ", .65)
