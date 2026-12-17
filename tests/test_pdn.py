import re
import unittest
from pathlib import Path

from pdn.classes import CATEGORY, TYPES
from pdn.metric import iou_box, iou_span, score
from predict import predict_text

ROOT = Path(__file__).resolve().parents[1]
# короткий контекст для классов, которые без подписи не определить
CONTEXT = {
    "ФАМИЛИЯ": "Фамилия: {}", "ИМЯ": "Имя: {}", "ОТЧЕСТВО": "Отчество: {}", "ДАТА_РОЖДЕНИЯ": "Дата рождения: {}",
    "МЕСТО_РОЖДЕНИЯ": "Место рождения: {}", "ЛОГИН": "мой логин {}, не пускает", "ПАРОЛЬ": "пароль {}",
    "ГОРОД": "Адрес: {}, ул. Мира, д. 5", "УЛИЦА": "живу на {}, дом 4", "ДОМ_КВАРТИРА": "г. Тула, ул. Мира, {}",
    "ИНДЕКС": "{}, г. Санкт-Петербург, ул. Лесная, д. 1", "СТРАНА": "Гражданство: {}", "КАРТА_PAN": "карта {}",
    "КАРТА_CVV": "CVV {}", "КАРТА_PIN": "PIN-код {}", "КАРТА_СРОК": "карта действует до {}", "БИК": "БИК {}", "SWIFT": "SWIFT {}",
    "ВУ_СЕРИЯ": "водительское удостоверение {} 123456", "ВУ_НОМЕР": "водительское удостоверение 99 АА {}",
    "ПАСПОРТ_СЕРИЯ": "паспорт {} 123456", "ПАСПОРТ_НОМЕР": "паспорт 45 08 {}", "ПАСПОРТ_КЕМ_ВЫДАН": "выдан {}",
    "ПАСПОРТ_КОД_ПОДРАЗДЕЛЕНИЯ": "код подразделения {}", "ОТРАСЛЬ": "Отрасль: {}", "ИНН_ЮЛ": "ИНН {}", "ИНН_ФЛ": "ИНН {}",
    "ОГРН": "ОГРН {}", "ДОЛЖНОСТЬ": "Должность: {}", "ЗАРПЛАТА": "Оклад {}", "COOKIE": "Cookie: {}",
}


def found(t):
    return {(e["type"], t[e["start"]:e["end"]]) for e in predict_text(t)}


class Tests(unittest.TestCase):
    def test_official_examples(self):
        rows = re.findall(r"^\| \*.*?\(`(\w+)`\) \| .*? \| (.*?) \| (\S+) \|$", (ROOT / "docs/classes.md").read_text("utf-8"), re.M)
        self.assertEqual({r[0] for r in rows}, set(TYPES))
        for t, example, category in rows:
            with self.subTest(t):
                self.assertEqual(CATEGORY[t], category)
                example = example.rstrip("…")
                self.assertIn((t, example), found(CONTEXT.get(t, "данные {} в заявке").format(example)))

    def test_spec_message(self):
        t = ("Здравствуйте! Я Смирнова Ольга Павловна, бухгалтер ООО «Северный ветер». Не могу войти в кабинет: логин o.smirnova, "
             "пароль Veter#2024. Связь: o.smirnova@example.ru, +7 (912) 345-67-89. ИНН 773412345677, заходила с IP 192.168.14.27.")
        self.assertEqual(found(t), {
            ("ФАМИЛИЯ", "Смирнова"), ("ИМЯ", "Ольга"), ("ОТЧЕСТВО", "Павловна"), ("ДОЛЖНОСТЬ", "бухгалтер"),
            ("ОРГАНИЗАЦИЯ", "ООО «Северный ветер»"), ("ЛОГИН", "o.smirnova"), ("ПАРОЛЬ", "Veter#2024"), ("EMAIL", "o.smirnova@example.ru"),
            ("ТЕЛЕФОН", "+7 (912) 345-67-89"), ("ИНН_ФЛ", "773412345677"), ("IP", "192.168.14.27")})

    def test_negatives(self):
        for t in ("У нас версия 3.6.7.80, после обновления пропала кнопка", "номер платежа 363592902361", "userId=4802 saved",
                  "Счёт № 9647390 на сумму 50685 руб. оплачен", "карта ****4435, счёт GD-51444", "пароль не менял\n— Учётная запись была",
                  "Стоимость 22 968,06 руб. в месяц", "traceId=2f2cc617-7c24-4b0a-b7ad-825f4afb7ed6", "DB_PASSWORD=${DB_PASSWORD}"):
            self.assertEqual(found(t), set(), t)

    def test_offsets_are_code_points_and_do_not_overlap(self):
        t = "👋 Иван Петров\r\nтел. +7 912 345-67-89 👋 a@b.ru"
        es = predict_text(t)
        self.assertEqual({t[e["start"]:e["end"]] for e in es}, {"Иван", "Петров", "+7 912 345-67-89", "a@b.ru"})
        for a, b in zip(es, es[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_lost_closing_quote(self):
        self.assertEqual(found("ООО «ОРАНТА-АУДИТ ОГРН 1037724022709\nЧлен СРО Ассоциация «Содружество»"), {
            ("ОРГАНИЗАЦИЯ", "ООО «ОРАНТА-АУДИТ"), ("ОГРН", "1037724022709"), ("ОРГАНИЗАЦИЯ", "Ассоциация «Содружество»")})

    def test_ocr_fixes(self):
        from pdn.pages import fix_digits, fix_letters
        self.assertEqual([fix_digits(x) for x in ("10З7724022709", "7707083893,БИК", "Б-12")],
                         ["1037724022709", "7707083893,БИК", "Б-12"])
        self.assertEqual([fix_letters(x) for x in ("AО«К-Строй»", "ivan@examрle.com", "ИHН", "Smith")],
                         ["АО«К-Строй»", "ivan@example.com", "ИНН", "Smith"])

    def test_metric_matches_spec_example(self):
        G = [("ФАМИЛИЯ", (16, 24)), ("ИМЯ", (25, 30)), ("ОТЧЕСТВО", (31, 39)), ("ДОЛЖНОСТЬ", (41, 50)), ("ОРГАНИЗАЦИЯ", (51, 71)),
             ("ЛОГИН", (104, 114)), ("ПАРОЛЬ", (123, 133)), ("EMAIL", (142, 163)), ("ТЕЛЕФОН", (165, 183)), ("ИНН_ФЛ", (189, 201)), ("IP", (217, 230))]
        P = [("ФАМИЛИЯ", (16, 24)), ("ИМЯ", (25, 30)), ("ОТЧЕСТВО", (31, 39)), ("ОРГАНИЗАЦИЯ", (55, 71)), ("ЛОГИН", (104, 114)),
             ("ЛОГИН", (123, 133)), ("EMAIL", (142, 163)), ("ТЕЛЕФОН", (168, 183)), ("ИНН_ФЛ", (189, 201)), ("ТЕЛЕФОН", (189, 201))]
        q, f1, *_ = score([(G, P)], iou_span)
        self.assertEqual((round(q, 3), round(f1, 3)), (.638, .667))
        self.assertAlmostEqual(iou_box([464, 441, 829, 479], [470, 438, 835, 482]), .84, 2)


if __name__ == "__main__":
    unittest.main()
