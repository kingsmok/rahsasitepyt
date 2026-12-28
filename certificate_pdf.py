# -*- coding: utf-8 -*-
"""PDF گواهی پایان دوره با QR استعلام زنده.

QR به آدرس استعلام عمومی (`/verify-certificate?code=...`) اشاره می‌کند. چون استعلام
همیشه وضعیت فعلی گواهی را از دیتابیس می‌خواند، QR چاپ‌شده بعد از ابطال هم وضعیت درست
(«باطل شده») را نشان می‌دهد؛ PDF نباید وضعیت را ثابت نگه دارد.

فونت و شکل‌دهی فارسی از `invoice_pdf` می‌آید تا فاکتور و گواهی یک سبک داشته باشند.
QR با `reportlab.graphics.barcode.qr` ساخته می‌شود؛ وابستگی جدیدی لازم نیست.
"""
from io import BytesIO

from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from invoice_pdf import _register, _rtl, fa_num

NAVY = colors.HexColor('#0d1f36')
GOLD = colors.HexColor('#b8860b')
TEXT = colors.HexColor('#14283c')
MUTED = colors.HexColor('#64748b')


def certificate_verify_url(base_url, code):
    """آدرس استعلام عمومی گواهی برای QR و صفحهٔ گواهی."""
    return f"{base_url.rstrip('/')}/verify-certificate?code={code}"


def _qr_widget(value, size):
    widget = qr.QrCodeWidget(value)
    x0, y0, x1, y1 = widget.getBounds()
    w, h = x1 - x0, y1 - y0
    drawing = Drawing(size, size, transform=[size / w, 0, 0, size / h, 0, 0])
    drawing.add(widget)
    return drawing


def qr_svg_bytes(value, size=140):
    """SVG خام QR برای نمایش در صفحه (بدون ساخت فایل روی دیسک)."""
    return renderSVG.drawToString(_qr_widget(value, size)).encode('utf-8')


def _fit_text(c, text, font, size, max_width, min_size=9):
    """اندازه را آن‌قدر کم می‌کند تا متن در عرض مجاز جا شود."""
    while size > min_size and pdfmetrics.stringWidth(text, font, size) > max_width:
        size -= 1
    return size


def _center(c, x, y, text, font, size, max_width, shaped=True):
    value = _rtl(text) if shaped else str(text)
    size = _fit_text(c, value, font, size, max_width)
    c.setFont(font, size)
    c.drawCentredString(x, y, value)


def build_certificate_pdf(*, holder_name, course_title, teacher_name, issued_label,
                          code, verify_url, site_name, certificate_text='', sign_text=''):
    """PDF یک‌صفحه‌ای گواهی؛ برمی‌گرداند bytes."""
    _register()
    page_w, page_h = landscape(A4)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_w, page_h), pageCompression=1)
    c.setTitle(f'Certificate {code}')
    c.setSubject('Course completion certificate')

    # قاب دوگانه
    c.setStrokeColor(NAVY)
    c.setLineWidth(3)
    c.rect(12 * mm, 12 * mm, page_w - 24 * mm, page_h - 24 * mm)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.rect(16 * mm, 16 * mm, page_w - 32 * mm, page_h - 32 * mm)

    cx = page_w / 2
    usable = page_w - 60 * mm
    c.setFillColor(NAVY)
    _center(c, cx, page_h - 32 * mm, site_name or 'آکادمی آنلاین', 'AcademyFa-Bold', 16, usable)
    c.setFillColor(GOLD)
    _center(c, cx, page_h - 48 * mm, 'گواهینامه پایان دوره', 'AcademyFa-Bold', 30, usable)

    c.setFillColor(MUTED)
    _center(c, cx, page_h - 66 * mm, 'این گواهینامه به‌این‌وسیله به', 'AcademyFa', 13, usable)
    c.setFillColor(TEXT)
    _center(c, cx, page_h - 82 * mm, holder_name, 'AcademyFa-Bold', 26, usable)
    c.setFillColor(MUTED)
    _center(c, cx, page_h - 94 * mm, 'اعطا می‌شود؛ زیرا دوره', 'AcademyFa', 13, usable)
    c.setFillColor(TEXT)
    _center(c, cx, page_h - 106 * mm, course_title, 'AcademyFa-Bold', 18, usable)
    if certificate_text:
        c.setFillColor(MUTED)
        _center(c, cx, page_h - 118 * mm, certificate_text, 'AcademyFa', 11, usable)

    # QR و متن استعلام (سمت چپ پایین)
    qr_size = 34 * mm
    qr_x, qr_y = 22 * mm, 34 * mm
    renderPDF.draw(_qr_widget(verify_url, qr_size), c, qr_x, qr_y)
    c.setFillColor(MUTED)
    c.setFont('AcademyFa', 8)
    c.drawString(qr_x, qr_y - 6 * mm, _rtl('استعلام:') + ' ' + verify_url[:95])
    c.drawString(qr_x, qr_y - 10 * mm, _rtl('کد رهگیری:') + ' ' + code)

    # تاریخ، امضا و مدرس
    c.setFillColor(TEXT)
    _center(c, cx, 44 * mm, 'تاریخ صدور: ' + fa_num(issued_label), 'AcademyFa', 11, usable)
    sign_x = page_w - 80 * mm
    c.setStrokeColor(MUTED)
    c.setLineWidth(0.6)
    c.line(sign_x - 35 * mm, 42 * mm, sign_x + 35 * mm, 42 * mm)
    _center(c, sign_x, 36 * mm, sign_text or 'مدیر آکادمی', 'AcademyFa-Bold', 11, 70 * mm)
    c.line(cx - 30 * mm, 42 * mm, cx + 30 * mm, 42 * mm)
    _center(c, cx, 36 * mm, 'مدرس دوره: ' + (teacher_name or '—'), 'AcademyFa', 11, 70 * mm)

    c.showPage()
    c.save()
    return buf.getvalue()
