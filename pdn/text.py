"""Детектор текста: поля «ключ: значение», форматы с контекстом, адреса, ФИО.

Все правила складывают кандидатов (start, end, тип, уверенность) в один список;
resolve() оставляет непересекающиеся. Уверенность — эвристический приоритет, не вероятность.
"""
import re
from functools import lru_cache

from . import address, jobs, names
from .checks import ip_ok
from .common import DATE, line_bounds, resolve, rx

THRESHOLD = .5
I = re.I

# ---------- поля «ключ: значение» (анкеты, JSON, .env) ----------
SEP = r"[\"']?\s*[:=]\s*[\"']?"
FIELDS = [(rx(rf"(?<![\w-])(?:{k}){SEP}(?P<v>{v})"), t, c) for k, t, v, c in [
    (r"фамилия|last_?name|surname", "ФАМИЛИЯ", r"[^\W\d_]+(?:-[^\W\d_]+)*", .97),
    (r"имя|first_?name", "ИМЯ", r"[А-ЯЁA-Z][^\W\d_]+(?:-[^\W\d_]+)*", .95),
    (r"отчество|middle_?name|patronymic", "ОТЧЕСТВО", r"[^\W\d_]+", .97),
    (r"место рождения|birth_?place|place_?of_?birth", "МЕСТО_РОЖДЕНИЯ", r"(?:(?<=[гспд])\.|[^\n\"<>;.])+", .98),
    (r"отрасль|industry|сфера деятельности|вид деятельности", "ОТРАСЛЬ", r"[^\n\"<>;]+", .97),
    (r"должность|position|job_?title", "ДОЛЖНОСТЬ", r"[^\n\"<>;,]*[а-яёa-z]{3}[^\n\"<>;,]*", .96),
    (r"город|city", "ГОРОД", r"[^\n\"<>;,]+", .96),
    (r"страна|country|гражданство|citizenship", "СТРАНА", r"[^\n\"<>;,]+", .96),
    (r"улица|street", "УЛИЦА", r"[^\n\"<>;,]+", .95),
    (r"регион|region|субъект(?: рф)?", "МЕСТОПОЛОЖЕНИЕ", r"[А-ЯЁA-Z][^\n\"<>;,]+", .8),
    (r"индекс|почтовый индекс|zip|postal_?code", "ИНДЕКС", r"\d{6}(?!\d)", .97),
    (r"(?:полное |сокращ[её]нное )?наименование(?: организации)?|организация|работодатель|место работы|employer|"
     r"company|organization|компания", "ОРГАНИЗАЦИЯ", r"[^\n<>;:{\[\"]{3,}", .88),
    (r"банк(?: получателя)?|bank(?:_?name)?|наименование банка", "БАНК", r"[^\n<>;:{\[\"]{3,}", .97),
    # запятая перед названием следующего поля в название органа не входит
    (r"кем выдан|орган,? выдавший[^:\n]*|issued_?by", "ПАСПОРТ_КЕМ_ВЫДАН",
     r"(?:(?!,(?=\s*(?:код (?:подразделения|отдела)|дата выдачи|серия|номер)\b))[^\n\"<>;]){5,}", .99),
]]

# ---------- самостоятельные форматы ----------
TLD = r"(?:ru|com|org|net|store|su|рф|io|dev|info|me|app|tech|online|cloud|biz|kz|by|eu|de|uk|site|pro|ai|co|gov|edu|local)"
NOT_URL_TAIL = r"[^\s\"'<>\\»)\],;`]"
L2C = "АВЕКМНОРСТУХABEKMHOPCTYX"
ORG_FORM = (r"(?:ООО|ОАО|ЗАО|ПАО|НАО|АО|АНО ДПО|АНО|НКО|ФГУП|ГУП|МУП|ФГБУ|ФГАОУ ВО|ФГБОУ ВО|ГБУЗ|ГБУ|МБОУ|ГБОУ|ГК|ТК|ТД|ПК|СПАО|"
            r"(?i:(?:публичн\w+ |непубличн\w+ |закрыт\w+ |открыт\w+ )?акционерн\w+\s+обществ\w+|"
            r"обществ\w+\s+с\s+ограниченной\s+ответственностью|ассоциаци\w+|некоммерческ\w+\s+организаци\w+|фонд\w{0,2}))")
QUOTED = r"(?:«(?:(?!\s(?:ОГРН|ИНН|КПП|БИК)\b)[^«»\n])*(?:\n[^«»\n]*)?(?:«[^«»\n]{1,60}»?[^«»\n]*)?»|\"[^\"\n\\]{2,60}\"|“[^”\n]{2,60}”)"
FORMATS = [
    ("EMAIL", rx(r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[a-zа-я]{2,}"), .99),
    ("URL", rx(rf"(?<![\w@./-])(?:https?|ftp|wss?)://{NOT_URL_TAIL}+"), .99),
    ("URL", rx(rf"(?<![\w@./-])(?:[a-z0-9-]+\.)+{TLD}(?::\d+)?/{NOT_URL_TAIL}+"), .95),
    ("URL", rx(rf"(?<![\w@./-])www\.(?:[a-z0-9-]+\.)+{TLD}(?![\w.-]*\w)"), .95),
    ("MAC", rx(r"(?<![\w:-])(?:[0-9a-f]{2}([:-]))(?:[0-9a-f]{2}\1){4}[0-9a-f]{2}(?![\w:-])"), .99),
    ("MAC", rx(r"(?<![\w.])[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}(?![\w.])"), .8),
    ("ГЕОЛОКАЦИЯ", rx(r"(?<![\w.])-?\d{1,2}\.\d{4,}°?\s?[NSСЮ]?[,;]?\s?-?\d{1,3}\.\d{4,}°?(?:\s?(?-i:[EWВЗ])\b)?(?!\d|\.\d)"), .97),
    ("ГЕОЛОКАЦИЯ", rx(r"(?<!\w)[NS]\s?\d{1,2}\.\d{3,}°?[,;]?\s?[EW]\s?\d{1,3}\.\d{3,}°?"), .98),
    ("ГЕОЛОКАЦИЯ", rx(r"\d{1,2}°\s?\d{1,2}[′'’]\s?(?:[\d.,]+[″\"”]|[\d.,]+'')?\s?[NSСЮ][,;]?\s?\d{1,3}°\s?\d{1,2}[′'’]\s?"
                      r"(?:[\d.,]+[″\"”]|[\d.,]+'')?\s?[EWВЗ]"), .99),
    ("ГЕОЛОКАЦИЯ", rx(r"(?<![\d.])(?P<v>-?\d{1,3}\.\d{3,}\s*[,;]?\s*[\"']?(?:долгот\w*|lon(?:gitude)?\b|lng\b)[\"']?\s*:?\s*-?\d{1,3}\.\d{3,})"), .97),
    ("ГЕОЛОКАЦИЯ", rx(r"(?<![\d.])(?P<v>-?\d{1,3}\.\d{3,}\s*[,;]?\s*[\"']?(?:широт\w*|lat(?:itude)?\b)[\"']?\s*:?\s*-?\d{1,3}\.\d{3,})"), .97),
    ("ТОКЕН", rx(r"(?<!\w)eyJ[\w-]{8,}\.[\w-]+(?:\.[\w-]+)?", 0), .99),
    ("ТОКЕН", rx(r"(?<!\w)(?:AKIA[0-9A-Z]{16}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|xox[abprs]-[\w-]{10,}|"
                 r"(?:sk|pk|rk)[_-](?:prod|live|test|proj)[_-]\w{10,}|sk-[\w-]{16,}|gd_pat_\w{16,}|AIza[\w-]{30,}|"
                 r"ya29\.[\w-]{20,}|hf_\w{20,}|npm_\w{20,})", 0), .99),
    ("ТОКЕН", rx(r"\bbearer\s+(?P<v>[\w.~+/-]{12,}=*)"), .97),
    ("ТОКЕН", rx(r"\b(?:basic|token)\s+(?P<v>(?=[\w.~+/-]*\d)[\w.~+/-]{12,}=*)"), .97),
    ("ТОКЕН", rx(r"(?:(?:[a-z]+[_-])*(?:token|secret|api[_-]?key|access[_-]?key|private[_-]?key)|токен\w*|ключ\w*(?: доступа| api)?|"
                 r"api[ -]ключ\w*)[\"']?\s*[:=—-]?\s*[\"']?(?P<v>(?=[\w+/.-]*\d)(?=[\w+/.-]*[a-zA-Z])[\w+/.-]{16,}=*)"), .95),
    ("IBAN", rx(r"(?<!\w)(?!RU)[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?(?!\w)", 0), .98),
    ("SWIFT", rx(r"(?:swift|bic)(?:[ /-]?(?:bic|code|код))?[\"']?\s*[:=—-]?\s*[\"']?(?P<v>[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)(?!\w)"), .98),
    ("VIN", rx(r"(?<!\w)(?=[A-Z]*\d)(?=\d*[A-Z])(?![0-9a-f]{17}(?!\w))[A-HJ-NPR-Z\d]{17}(?!\w)"), .9),
    ("VIN", rx(r"\bvin(?:[- ]?код)?[\"']?\s*[:=№-]?\s*[\"']?(?P<v>[A-Z\d]{17})(?!\w)"), .99),
    ("ОСАГО", rx(r"(?<![А-ЯЁ])(?!КПП|ИНН|БИК)[А-ЯЁ]{3}[ -]?(?:№\s?)?\d{10}(?!\d)", 0), .97),
    ("ПТС", rx(r"(?<!\d)\d{2}\s?[А-ЯЁ]{2}\s?(?:№\s?)?\d{6}(?!\d)", 0), .9),
    ("ГОСНОМЕР", rx(rf"(?<![\w])[{L2C}]\s?\d{{3}}\s?[{L2C}]{{2}}[ -]?\d{{2,3}}(?!\w)"), .96),
    ("ЭСП", rx(r"(?<![\d-])\d{3}-\d{10}(?![\d-])"), .97),
    ("СНИЛС", rx(r"(?<![\d-])\d{3}-\d{3}-\d{3}[ -]?\d{2}(?![\d-])"), .97),
    ("ТЕЛЕФОН", rx(r"(?<![\w.+-])(?:\+\s?7|8)(?:[ ()-]{1,3}\d{3}|\(?\d{3}\)?(?=[ ()-]))(?:[ ()-]{0,2}\d){7}(?![\d-])"), .95),
    ("ТЕЛЕФОН", rx(r"(?<![\w.+-])(?:\+7\d{10}|89\d{9})(?!\d)"), .93),
    ("ТЕЛЕФОН", rx(r"(?<![\w.+-])\+(?!7)\d{1,3}(?:[ ()-]{0,2}\d){7,12}(?!\d)"), .93),
    ("ТЕЛЕФОН", rx(r"\bномер\w*\s*:?\s(?P<v>9\d{2}[ -]?\d{3}[ -]?\d{2}[ -]?\d{2})(?![\d-])"), .85),
    ("ТЕЛЕФОН", rx(r"(?:тел(?:ефон\w*|\.)?|моб\.?|phone|whatsapp|звонить)[^\d\n+]{0,15}(?P<v>[78]?[ -]?\(?\d{3,4}\)?(?:[ -]?\d){6,7})(?![\d-])"), .9),
    ("БАНК", rx(rf"(?<!\w)(?:(?:{ORG_FORM})\s)?(?:(?:АКБ|КБ|Банк)\s)+{QUOTED}(?:\s\((?:ПАО|АО|ООО)\))?", 0), .98),
    ("БАНК", rx(rf"(?<!\w){ORG_FORM}\s?(?=«[^»]*(?i:банк)){QUOTED}", 0), .98),
    ("БАНК", rx(r"(?<!\w)(?:ПАО\s|АО\s)?(?:Сбербанк\w{0,2}|Сбер(?:а|е|ом|у)?|ВТБ|Альфа-Банк\w{0,2}|Т-Банк\w{0,2}|Тинькофф(?: Банк)?|Газпромбанк\w{0,2}|"
                r"Россельхозбанк\w{0,2}|Райффайзенбанк\w{0,2}|Промсвязьбанк\w{0,2}|Совкомбанк\w{0,2}|Росбанк\w{0,2})(?!\w)", 0), .8),
    ("ОРГАНИЗАЦИЯ", rx(rf"(?<!\w){ORG_FORM}\s*{QUOTED}", 0), .95),
    ("ОРГАНИЗАЦИЯ", rx(rf"(?<!\w){ORG_FORM}\s*«[^«»\n]{{2,60}}?(?=,?\s(?:ОГРН|ИНН|КПП|БИК|в лице)\b)", 0), .96),
    ("ОРГАНИЗАЦИЯ", rx(rf"(?<!\w){ORG_FORM}\s*(?:«[^«»\n]{{2,60}}(?=\n|$)|[А-ЯЁ][^«»\n\"]{{2,50}}»)", 0), .85),
    ("ОРГАНИЗАЦИЯ", rx(r"(?<!\w)(?:ООО|ОАО|ЗАО|ПАО|НАО|АО|АНО|НКО|ФГУП|МУП)\s[А-ЯЁA-Z][\w-]+(?:\s[А-ЯЁA-Z][\w-]+){0,2}", 0), .7),
    ("МЕСТО_РОЖДЕНИЯ", rx(r"место рождения\s+(?P<v>(?:(?<=[гспд])\.|[^\n\"<>;.,])+)"), .97),
    ("МЕСТО_РОЖДЕНИЯ", rx(r"(?:родил(?:ся|ась)|уроженец|уроженка)\s+(?:в\s+)?(?P<v>(?-i:(?:г\.|гор\.|с\.|пос\.|д\.)?\s?[А-ЯЁ])[а-яё]+(?:-[А-Яа-яё]+)*)"), .9),
    ("ПАСПОРТ_КЕМ_ВЫДАН", rx(r"(?<=выдан )(?P<v>(?:отдел|гу |умвд|уфмс|мвд|овд|увд|тп |оуфмс|управлени)[^\n\"<>;,\d]{5,})"), .99),
]
SECRET = r"(?P<v>[^\s\"',;<>«»]{%d,})"
FORMATS += [
    ("ПАРОЛЬ", rx(r"(?:(?:[a-z]+_)*(?:password|passwd|pwd|passphrase))[\"']?\s*[:=]\s*[\"']?" + SECRET % 4), .97),
    ("ПАРОЛЬ", rx(r"парол\w*(?: +[а-яё]+){0,2} *[:=—-] *[\"'«]?(?![а-яё]+(?:[\s.,!]|$))" + SECRET % 4), .96),
    ("ПАРОЛЬ", rx(r"парол\w*(?:\s+(?:от|для|к)\s+[а-яё]+)?\s+[\"'«]?(?P<v>(?=[!-~]*[a-z])(?=[!-~]*[\d.!@#$%^&*_-])[!-+\--:=?-~]{5,})"), .94),
    ("ЛОГИН", rx(r"(?:(?:[a-z]+_)*(?:login|user_?name|user|account))[\"']?\s*[:=]\s*[\"']?(?P<v>[a-z][\w.-]{2,})(?![\w@{(])"), .95),
    ("ЛОГИН", rx(r"\b(?:password|publickey) for (?:invalid user )?(?P<v>[a-z][\w.-]{2,}) from"), .95),
    ("ЛОГИН", rx(r"\b[a-z][a-z+\d]*://(?P<v>[^\s:/@]{2,}):[^\s@/]+@"), .995),
    ("ПАРОЛЬ", rx(r"\b[a-z][a-z+\d]*://[^\s:/@]{2,}:(?P<v>[^\s@/]+)@"), .995),
    ("ЛОГИН", rx(r"\buser\s+['\"]?(?P<v>[a-z][\w.-]{2,})(?=['\"]|\s+(?:logged|login|from|signed|authenticated))"), .93),
    ("ЛОГИН", rx(r"(?<!\w)(?i:пользовател[ьяю])\s+[\"'«]?(?P<v>[a-z]{4,})(?![\w@.]*[\w@])", 0), .93),   # значение — с маленькой буквы
    ("ЛОГИН", rx(r"(?:логин\w*|уч[её]тн\w+\s+запис\w+|уч[её]тк\w+|(?<!\w)пользовател\w+|\bа под)(?:\s+(?!и\b|или\b)[а-яё]+)?\s*[:=—-]?\s*"
                 r"[\"'«]?(?P<v>[a-z][a-z\d]*(?:[._-][a-z\d]+)+|[a-z]{2,}\d+|(?<=логин )[a-z]{4,}|(?<=логин: )[a-z]{4,})(?![\w@.]*[\w@])"), .93),
]
# консольные клиенты СУБД: пароль приклеен к -p или в кавычках; «-p» отдельным флагом (порт, -print) не считается
CLI_CREDS = rx(r"(?<![\w-])(?:mysqldump|mysqladmin|mariadb|mongosh|mysql|mongo)\b[^\n|;&]*?-(?:u|user)\s*[\"']?(?P<u>[\w.-]+)[\"']?\s+-p(?![\s-])[\"']?(?P<p>[^\s\"']+)")

# ---------- числа, класс которых задаёт ближайшее слово слева ----------
NUM = rx(r"(?<![\w.,/*+-])\d(?:[ .-]?\d){2,24}(?!\d|[.,-]\d|/\d(?!\d{8}(?!\d)))")
KEYS = rx(r"(?P<inn>инн(?:\s?/\s?кпп)?|inn|номер налогоплательщика)|(?P<ogrn>огрн(?:ип)?|ogrn)|(?P<bik>бик\b|\bbik)|(?P<cvv>cv[vc]2?|код безопасности)|"
          r"(?P<pin>\bpin|пин(?:-?код)?\b)|(?P<kod>код\w* подразделения|к/п|(?:department|division)_?code)|(?P<pts>э?птс\b|паспорт\w* тс)|"
          r"(?P<snils>снилс|snils|номер индивидуального лицевого сч[её]т\w*)|(?P<esp>эсп)|(?P<acc>р/с|к/с|сч[её]т\w*|account)|"
          r"(?P<card>карт[аеуыо]\w*|\bcard|\bpan\b|\bvisa\b|mastercard|maestro)|"
          r"(?P<none>кпп|плат[её]ж\w*|трек|заявк\w*|заказ\w*|договор\w*|накладн\w*|табельн\w*|заверш\w+|сумм\w*|тел\w*|окпо|оквэд|октмо|окато|обращени\w*|запис\w*)")
DOC6 = r"(?:\s*,?\s*(?:№|N|номер|-|—)?\s*[:]?\s*)"
PASSPORT = rx(rf"(?:паспорт\w*|passport)(?!\w* ?(?:тс|транспорт))[^\d\n]{{0,25}}(?P<s>\d{{2}}\s?\d{{2}}){DOC6}(?P<n>\d{{6}})(?!\d)")
PASS_S = rx(r"(?<!ву )серия(?: паспорта)?\s*:?\s*(?P<s>\d{2}\s?\d{2})(?!\d)(?:" + DOC6 + r"(?P<n>\d{6})(?!\d))?")
PASS_N = rx(r"(?:номер паспорта|passport_?number)[\"']?\s*[:=]?\s*[\"']?(?P<n>\d{6})(?!\d)")
VU = rx(rf"(?:водительск\w+(?:\s+удостоверени\w+)?|\bв/?у\b|\bправа\b)[^\d\n]{{0,20}}(?P<s>\d{{2}}\s?(?:[А-ЯЁ]{{2}}|\d{{2}})){DOC6}(?P<n>\d{{6}})(?!\d)")
VU_S = rx(r"серия (?:ву|в/у|водительск\w+(?: удостоверени\w+)?)\s*:?\s*(?P<s>\d{2}\s?(?:[А-ЯЁ]{2}|\d{2}))(?!\w)")
VU_N = rx(r"номер (?:ву|в/у|водительск\w+(?: удостоверени\w+)?)\s*:?\s*(?P<n>\d{6})(?!\d)")
EXPIRY = rx(r"(?:срок|действ\w+|valid|exp\w*|до)[^\d\n]{0,25}(?P<v>(?:0[1-9]|1[0-2])\s?[./-]\s?(?:20)?\d{2})(?![\d./-]*\d)")
MONEY = (r"(?:[$€₽]\s?\d[\d  .,]*\d|\d[\d  ]*(?:[.,]\d+)?\s?(?:тыс\.?|млн\.?|т\.)?\s?(?:руб(?:лей|ля|ль|\.)?|р\.|₽|долл\w*|USD|RUB|EUR|\$|€)"
         r"|\d[\d  ]*\s?тыс\.?)(?:\s?(?:/\s?|в\s|за\s)(?:мес(?:яц|\.)?|год|час|month|year)(?:\.)?)?")
SALARY = rx(rf"(?:оклад\w*|зарплат\w*|заработн\w+ плат\w+|salary|\bз/п\b|\bзп\b|\bдоход\w*)[^\d\n$€]{{0,45}}(?P<v>{MONEY})")
COOKIE_HDR = rx(r"cookie\w*[\"']?\s*[:=]\s*[\"']?(?P<v>[^\r\n\"]*)")
COOKIE_PAIR = rx(r"[\w.-]+=[^;\s\"',]+")
COOKIE_ID = rx(r"sess|^sid\b|[._-]sid\b|phpsessid|uid|token|csrf|xsrf|auth|^_ga|^_gid|user|client_?id|visitor|remember|jwt|_id$|^id$|^__")
COOKIE_FREE = rx(r"(?<![\w?&])(?:[a-z]+_session(?:id)?|sessionid|phpsessid|jsessionid|connect\.sid|csrftoken|_ym_uid|_ga)=[\w.%:-]{6,}")

@lru_cache(1)
def _ner():
    from natasha import Doc, NewsEmbedding, NewsNERTagger, Segmenter
    seg, tagger = Segmenter(), NewsNERTagger(NewsEmbedding())

    def run(text):
        d = Doc(text)
        d.segment(seg)
        d.tag_ner(tagger)
        return [(s.start, s.stop, s.type) for s in d.spans]
    return run


def detect(text: str):
    """Список (start, end, тип, уверенность) без пересечений."""
    out = []

    def add(s, e, t, c):
        while e > s and text[e - 1] in " \t\r\n,;":
            e -= 1
        while s < e and text[s] in " \t\r\n":
            s += 1
        if e > s and c >= THRESHOLD:
            out.append((s, e, t, c))

    for r, t, c in FIELDS:
        for m in r.finditer(text):
            s, e = m.span("v")
            v = m["v"].strip()
            if t == "ОРГАНИЗАЦИЯ":
                if re.search(r"(?i)банк|\bКБ\b", v):
                    t2 = "БАНК"
                elif not re.match(r"[«А-ЯЁA-Z]", v):
                    continue
                else:
                    t2 = t
                add(s, e, t2, c)
            elif t in ("ГОРОД", "СТРАНА", "УЛИЦА") and not re.match(r"[а-яёА-ЯЁA-Z\d]", v):
                continue
            else:
                add(s, e, t, c)
    for t, r, c in FORMATS:
        for m in r.finditer(text):
            s, e = m.span("v") if "v" in r.groupindex else m.span()
            v = text[s:e]
            if t == "URL":
                e = s + len(v.rstrip(".:!?"))
            if t in ("ПАРОЛЬ", "ЛОГИН"):
                if v.startswith(("$", "{", "http", "*")) or v.lower() in ("null", "none", "true", "false", "postgres", "yes", "no", "yes)", "no)"):
                    continue
                e = s + len(v.rstrip(".)" if t == "ПАРОЛЬ" and not re.search(r"[(]", v) else "."))
            if t == "ТОКЕН" and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27}", v) and c < .96 and "trace" in text[max(0, s - 20):s].lower():
                continue
            if t == "IBAN" and not re.search(r"(?i)iban", text[max(0, s - 30):s]) and len(re.sub(r"\s", "", v)) < 15:
                continue
            add(s, e, t, c)

    # IP: версии ПО выглядят так же, отличаем по соседям слева
    for m in re.finditer(r"(?<![\w./-])(?:\d{1,3}\.){3}\d{1,3}(?![\d]|\.\d|-\w)", text):
        left = text[max(0, m.start() - 22):m.start()].lower()
        if ip_ok(m[0]) and not re.search(r"верси\w*\s*$|релиз\w*\s*$|сборк\w*\s*$|version\W*$|release\W*$|build\W*$|обнов\w+\s[\w ]+\s$|\bп\.\s*$|пункт\w*\s*$|tag\W*$|"
                                         r"(?:chrome|firefox|safari|yabrowser|browser|браузер|opera|edge)\W*$", left):
            add(m.start(), m.end(), "IP", .9)
    for m in rx(r"(?<![\w:.])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])").finditer(text):
        if ip_ok(m[0]) and len(m[0]) > 3:
            add(m.start(), m.end(), "IP", .9)

    for m in COOKIE_HDR.finditer(text):
        for p in COOKIE_PAIR.finditer(m["v"]):
            k, v = p[0].split("=", 1)
            if COOKIE_ID.search(k) and len(v) >= 6 or len(v) >= 16:
                add(m.start("v") + p.start(), m.start("v") + p.end(), "COOKIE", .97)
    for m in COOKIE_FREE.finditer(text):
        add(m.start(), m.end(), "COOKIE", .9)

    for m in NUM.finditer(text):
        s, e = m.span()
        d = re.sub(r"\D", "", m[0])
        ls = line_bounds(text, s, e)[0]
        left = text[max(ls, s - 45):s]
        if not left.strip():                        # OCR: подпись строкой выше
            left = text[max(0, ls - 40):s]
        keys = list(KEYS.finditer(left))
        k, n = keys[-1].lastgroup if keys else "", len(d)
        if n != 20 and "." in m[0]:                 # через точку пишут только счета; иначе это IP, дата, версия
            continue
        if n == 20 and d[0] in "34":
            t = ("КОРР_СЧЕТ" if d.startswith("301") else "СЧЕТ" if re.match("40817|40820|42[0-6]", d) else "РАСЧЕТНЫЙ_СЧЕТ")
            add(s, e, t, .97)
        elif k == "inn" and n in (10, 12):
            add(s, e, "ИНН_ЮЛ" if n == 10 else "ИНН_ФЛ", .98)
        elif k == "ogrn" and n in (13, 15):
            add(s, e, "ОГРН", .98)
        elif k == "bik" and n == 9:
            add(s, e, "БИК", .98)
        elif k == "cvv" and n in (3, 4):
            add(s, e, "КАРТА_CVV", .97)
        elif 4 <= n <= 6 and (k == "pin" or k == "card" and len(keys) > 1 and keys[-2].lastgroup == "pin"):
            add(s, e, "КАРТА_PIN", .97)
        elif k == "kod" and n == 6:
            add(s, e, "ПАСПОРТ_КОД_ПОДРАЗДЕЛЕНИЯ", .98)
        elif k == "pts" and n == 15:
            add(s, e, "ПТС", .98)
        elif k == "snils" and n == 11:
            add(s, e, "СНИЛС", .97)
        elif 13 <= n <= 19 and (k == "card" or (not k and re.fullmatch(r"[2-6]\d{3}([ -])\d{4}\1\d{4}\1\d{4}(?:\1?\d{1,3})?", m[0]))):
            add(s, e, "КАРТА_PAN", .95)

    for r, ts, tn in ((PASSPORT, "ПАСПОРТ_СЕРИЯ", "ПАСПОРТ_НОМЕР"), (PASS_S, "ПАСПОРТ_СЕРИЯ", "ПАСПОРТ_НОМЕР"), (PASS_N, "", "ПАСПОРТ_НОМЕР"),
                      (VU, "ВУ_СЕРИЯ", "ВУ_НОМЕР"), (VU_S, "ВУ_СЕРИЯ", ""), (VU_N, "", "ВУ_НОМЕР")):
        for m in r.finditer(text):
            for g, t in (("s", ts), ("n", tn)):
                if t and m[g]:
                    add(*m.span(g), t, .98 if r is not PASS_S else .9)
    for m in CLI_CREDS.finditer(text):
        add(*m.span("u"), "ЛОГИН", .95)
        add(*m.span("p"), "ПАРОЛЬ", .95)
    for m in EXPIRY.finditer(text):
        ctx = text[max(0, m.start() - 120):m.end() + 60].lower()
        if re.search(r"карт|card|cvv|pan", ctx):
            add(*m.span("v"), "КАРТА_СРОК", .96)
    for m in SALARY.finditer(text):
        add(*m.span("v"), "ЗАРПЛАТА", .96)
    for m in re.finditer(DATE, text):
        left = text[max(0, m.start() - 35):m.start()].split("\n")[-1]
        right = text[m.end():m.end() + 16]
        if re.search(r"(?i)рожд|родил|birth|\bд\.\s?р\.|\bдр\b|\bdob\b", left) or re.match(r"\s?(?i:г\.\s?р|года? рожд|г\. рожд)", right):
            add(m.start(), m.end(), "ДАТА_РОЖДЕНИЯ", .97)

    address.find(text, add)
    spans = _ner()(text) if re.search(r"[А-ЯЁ][а-яё]", text) else []
    names.find(text, [(a, b) for a, b, t in spans if t == "PER"], add)
    for m in rx(r"(?:держатель|cardholder|card_?holder)[\"']?\s*[:=]?\s*[\"']?(?P<n>[A-Z]{2,})\s(?P<s>[A-Z]{2,})(?!\w)").finditer(text):
        add(*m.span("n"), "ИМЯ", .9)
        add(*m.span("s"), "ФАМИЛИЯ", .9)
    jobs.find(text, add, out)
    return resolve(out)
