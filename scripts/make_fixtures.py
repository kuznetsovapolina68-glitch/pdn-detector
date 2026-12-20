"""Пограничные входы для изображений и PDF, которых нет в примере набора.

    python scripts/make_fixtures.py /tmp/fixtures/images

PDF с текстовым слоем: многостраничный с пустой страницей, /Rotate 90/180/270, смещённый CropBox, поворот вместе с CropBox.
Сканы: фрагмент страницы 19_audit в PNG и JPEG разных режимов (оттенки серого, палитра, 16 бит, CMYK, прозрачный фон,
EXIF-поворот), многостраничный PDF-скан со страницей вверх ногами, скан со служебным текстовым слоем поверх картинки.
Скриншоты чата в светлой и тёмной теме. Нужны reportlab (BSD) и шрифт DejaVu Sans.
"""
import io
import sys
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial Unicode.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]
LINES = ["Сотрудник: Петров Иван Сергеевич", "Телефон: +7 (916) 123-45-67", "Email: i.petrov@mail.ru", "ИНН 7707083893"]
# на каждой странице с текстом: ФАМИЛИЯ, ИМЯ, ОТЧЕСТВО, ТЕЛЕФОН, EMAIL, ИНН_ЮЛ
LAYER_TYPES = {"EMAIL", "ИМЯ", "ИНН_ЮЛ", "ОТЧЕСТВО", "ТЕЛЕФОН", "ФАМИЛИЯ"}
CHAT = ["Анна: пришлите реквизиты", "Олег: карта 4276 3800 1234 5678", "Олег: мой email oleg.k@yandex.ru",
        "Анна: и телефон?", "Олег: 8 903 555-12-34"]
CHAT_TYPES = {"ИМЯ", "КАРТА_PAN", "EMAIL", "ТЕЛЕФОН"}


def font():
    return next(f for f in FONTS if Path(f).exists())


def scan_crop():
    """Верх подписи аудитора со страницы 19_audit: ФИО, должность, организация, ОГРН, адрес."""
    pdf = pdfium.PdfDocument(str(ROOT / "data/example/input/imgs/19_audit_7743380443.pdf"))
    return pdf[0].render(scale=150 / 72).to_pil().convert("RGB").crop((140, 520, 1160, 940))


def text_pdfs(out):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("F", font()))
    c = canvas.Canvas(str(out / "multi3.pdf"), pagesize=(595, 842))
    for n in range(3):
        c.setFont("F", 12)
        if n != 1:                                  # вторая страница пустая
            for i, line in enumerate(LINES):
                c.drawString(72, 760 - 20 * i, line)
        c.showPage()
    c.save()
    for name, change in [("rot90", lambda p: p.set_rotation(90)), ("rot180", lambda p: p.set_rotation(180)),
                         ("rot270", lambda p: p.set_rotation(270)), ("crop", lambda p: p.set_cropbox(50, 50, 545, 792)),
                         ("rot90crop", lambda p: (p.set_cropbox(50, 50, 545, 792), p.set_rotation(90)))]:
        pdf = pdfium.PdfDocument(str(out / "multi3.pdf"))
        pdf.del_page(2)
        pdf.del_page(1)
        change(pdf[0])
        pdf.save(str(out / f"{name}.pdf"))


def scans(out):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    im = scan_crop()
    im.save(out / "scan.png")
    im.save(out / "scan.jpg", quality=85)
    im.convert("L").save(out / "scan_gray.png")
    im.convert("P").save(out / "scan_pal.png")
    im.convert("CMYK").save(out / "scan_cmyk.jpg")
    Image.fromarray(np.asarray(im.convert("L")).astype(np.uint16) * 257).save(out / "scan_16.png")
    alpha = 255 - np.asarray(im.convert("L"))      # чёрный текст на прозрачном фоне: без подложки весь лист чёрный
    Image.fromarray(np.dstack([np.zeros_like(alpha)] * 3 + [alpha])).save(out / "scan_alpha.png")
    turned = im.rotate(90, expand=True)
    exif = turned.getexif()
    exif[0x0112] = 8                                # просмотрщик повернёт, координаты — по исходным пикселям
    turned.save(out / "scan_exif.jpg", exif=exif)
    im.save(out / "scan2.pdf", save_all=True, append_images=[im.rotate(180)], resolution=150)
    pdfmetrics.registerFont(TTFont("F", font()))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    buf.seek(0)
    w, h = im.width * 72 / 150, im.height * 72 / 150
    c = canvas.Canvas(str(out / "scan_footer.pdf"), pagesize=(w, h))
    c.drawImage(ImageReader(buf), 0, 0, w, h)
    c.setFont("F", 6)
    c.drawString(10, 4, "Документ сформирован системой электронного документооборота 18.12.2026, стр. 1")
    c.showPage()
    c.save()


def chats(out):
    f = ImageFont.truetype(font(), 20)
    for name, dark in (("chat_dark", True), ("chat_light", False)):
        im = Image.new("RGB", (720, 400), (30, 30, 36) if dark else (245, 245, 245))
        d = ImageDraw.Draw(im)
        for i, m in enumerate(CHAT):
            d.rounded_rectangle((20, 20 + 75 * i, 700, 80 + 75 * i), 12, fill=(55, 55, 65) if dark else (255, 255, 255))
            d.text((40, 38 + 75 * i), m, font=f, fill=(230, 230, 230) if dark else (20, 20, 20))
        im.save(out / f"{name}.png")


def make(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    text_pdfs(out)
    scans(out)
    chats(out)
    return out


if __name__ == "__main__":
    print(make(sys.argv[1] if len(sys.argv) > 1 else "/tmp/fixtures/images"))
