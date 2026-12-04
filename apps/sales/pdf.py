"""Invoice and packing-list PDFs (ORD-01, STO-06). Arabic is shaped with arabic-reshaper + python-bidi and rendered
with the bundled DejaVu Sans font (free licence, see static/fonts/DEJAVU-LICENSE.txt)."""
import io
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT_DIR = Path(settings.BASE_DIR) / "static" / "fonts"
_registered = False


def _fonts():
    global _registered
    if not _registered:
        pdfmetrics.registerFont(TTFont("DAC", str(FONT_DIR / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DAC-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
        _registered = True


def _t(text, lang):
    text = str(text or "")
    if lang == "ar" or any("؀" <= ch <= "ۿ" for ch in text):
        return get_display(arabic_reshaper.reshape(text))
    return text


L = {
    "invoice": ("فاتورة", "INVOICE"), "packing": ("قائمة تجهيز", "PACKING LIST"), "no": ("رقم", "No."),
    "date": ("التاريخ", "Date"), "order": ("الطلب", "Order"), "customer": ("العميل", "Customer"),
    "item": ("الصنف", "Item"), "unit": ("الوحدة", "Unit"), "qty": ("الكمية", "Qty"), "price": ("السعر", "Price"),
    "disc": ("الخصم", "Disc."), "tax": ("الضريبة", "Tax"), "total": ("الإجمالي", "Total"), "subtotal": ("المجموع", "Subtotal"),
    "shipping": ("التوصيل", "Delivery"), "grand": ("الإجمالي المستحق", "Grand total"),
    "pending": ("بيانات الشركة والترخيص بانتظار الاعتماد — مستند تجريبي", "Company & licence data pending approval — test document"),
    "pieces": ("حبة", "pcs"), "location": ("الموقع", "Location"), "lot": ("الدفعة", "Lot"),
}


def _l(key, lang):
    return L[key][0 if lang == "ar" else 1]


def _header(c, title, number, lang, company_snapshot):
    w, h = A4
    c.setFillColor(colors.HexColor("#0F2A4A"))
    c.rect(0, h - 28 * mm, w, 28 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("DAC-Bold", 16)
    name = company_snapshot.get("legal_name_ar" if lang == "ar" else "legal_name_en") or "Dar Al Chail"
    if lang == "ar":
        c.drawRightString(w - 15 * mm, h - 14 * mm, _t(name, lang))
        c.setFont("DAC", 12)
        c.drawString(15 * mm, h - 14 * mm, _t(f"{_l(title, lang)} {number}", lang))
    else:
        c.drawString(15 * mm, h - 14 * mm, name)
        c.setFont("DAC", 12)
        c.drawRightString(w - 15 * mm, h - 14 * mm, f"{_l(title, lang)} {number}")
    if not company_snapshot.get("approved"):
        c.setFont("DAC", 8)
        c.setFillColor(colors.HexColor("#F7C58F"))
        c.drawCentredString(w / 2, h - 23 * mm, _t(_l("pending", lang), lang))
    else:
        bits = []
        if company_snapshot.get("license"):
            bits.append(("رخصة تجارية: " if lang == "ar" else "CR: ") + company_snapshot["license"])
        if company_snapshot.get("tax_no"):
            bits.append(("الرقم الضريبي: " if lang == "ar" else "Tax no: ") + company_snapshot["tax_no"])
        for k in ("phone", "email"):
            if company_snapshot.get(k):
                bits.append(company_snapshot[k])
        if bits:
            c.setFont("DAC", 8)
            line = "  |  ".join(bits)
            if lang == "ar":
                c.drawRightString(w - 15 * mm, h - 23 * mm, _t(line, lang))
            else:
                c.drawString(15 * mm, h - 23 * mm, line)
    c.setFillColor(colors.black)


def _row(c, y, cols, lang, font="DAC", size=9):
    """cols: list of (x_ltr_mm, text, align). For Arabic the x positions are mirrored."""
    w, _ = A4
    c.setFont(font, size)
    for x, text, align in cols:
        xx = (w - x * mm) if lang == "ar" else x * mm
        s = _t(text, lang)
        if (align == "r") ^ (lang == "ar"):
            c.drawRightString(xx, y, s)
        else:
            c.drawString(xx, y, s)


def invoice_pdf(invoice, lang="ar"):
    _fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(invoice.number)
    w, h = A4
    _header(c, "invoice", invoice.number, lang, invoice.company_snapshot)
    y = h - 40 * mm
    issued = timezone.localtime(invoice.issued_at).strftime("%Y-%m-%d %H:%M") if invoice.issued_at else ""
    cust = invoice.customer_snapshot or {}
    addr = cust.get("address") or {}
    area = addr.get("area_ar" if lang == "ar" else "area_en", "")
    for label, value in (("date", issued), ("order", invoice.order.number), ("customer", f"{cust.get('name', '')} — {cust.get('phone', '')}"),
                         ("customer", f"{area} / {addr.get('block', '')} / {addr.get('street', '')} / {addr.get('building', '')}")):
        _row(c, y, [(15, f"{_l(label, lang)}: {value}", "l")], lang)
        y -= 6 * mm
    y -= 4 * mm
    cols = [(15, "item", "l"), (110, "unit", "l"), (135, "qty", "r"), (155, "price", "r"), (175, "disc", "r"), (195, "total", "r")]
    c.setFillColor(colors.HexColor("#F7C58F"))
    c.rect(12 * mm, y - 2 * mm, w - 24 * mm, 7 * mm, fill=1, stroke=0)
    c.setFillColor(colors.black)
    _row(c, y, [(x, _l(k, lang), a) for x, k, a in cols], lang, "DAC-Bold")
    y -= 8 * mm
    for ln in invoice.lines.all():
        if y < 40 * mm:
            c.showPage()
            _header(c, "invoice", invoice.number, lang, invoice.company_snapshot)
            y = h - 40 * mm
        name = (ln.name_ar if lang == "ar" else ln.name_en)[:55]
        unit = f"{ln.unit} × {ln.factor}"
        qty = ln.qty_base // ln.factor if ln.factor else ln.qty_base
        _row(c, y, [(15, name, "l"), (110, unit, "l"), (135, str(qty), "r"), (155, f"{ln.unit_price:.3f}", "r"),
                    (175, f"{ln.discount:.3f}", "r"), (195, f"{ln.gross_amount:.3f}", "r")], lang)
        y -= 6 * mm
    y -= 4 * mm
    c.line(110 * mm, y + 3 * mm, w - 15 * mm, y + 3 * mm)
    for key, val in (("subtotal", invoice.subtotal), ("disc", invoice.discount_total), ("shipping", invoice.shipping_fee),
                     ("tax", invoice.tax_total)):
        _row(c, y, [(130, _l(key, lang), "l"), (195, f"{val:.3f} {invoice.currency_id}", "r")], lang)
        y -= 6 * mm
    _row(c, y, [(130, _l("grand", lang), "l"), (195, f"{invoice.total:.3f} {invoice.currency_id}", "r")], lang, "DAC-Bold", 11)
    c.showPage()
    c.save()
    return buf.getvalue()


def packing_list_pdf(shipment, lang="ar"):
    """Picking/packing list: SKU, barcode, quantity in base units and sell units, lot and location. No prices."""
    _fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    _header(c, "packing", shipment.number, lang, {"approved": True, "legal_name_ar": "دار الچيل", "legal_name_en": "Dar Al Chail"})
    y = h - 40 * mm
    o = shipment.order
    addr = o.address or {}
    for text in (f"{_l('order', lang)}: {o.number}", f"{_l('customer', lang)}: {o.contact_name} — {o.contact_phone}",
                 f"{addr.get('area_ar' if lang == 'ar' else 'area_en', '')} / {addr.get('block', '')} / {addr.get('street', '')} / {addr.get('building', '')}"):
        _row(c, y, [(15, text, "l")], lang)
        y -= 6 * mm
    y -= 4 * mm
    _row(c, y, [(15, _l("item", lang), "l"), (110, "SKU", "l"), (150, _l("qty", lang), "r"), (195, _l("lot", lang), "r")], lang, "DAC-Bold")
    y -= 8 * mm
    for sl in shipment.lines.select_related("order_line__sku"):
        ol = sl.order_line
        lots = ", ".join(sorted({str(a.get("lot") or "-") for a in (sl.allocations or [])})) or "-"
        _row(c, y, [(15, (ol.name_ar if lang == "ar" else ol.name_en)[:50], "l"), (110, ol.sku.code, "l"),
                    (150, f"{sl.qty_base} {_l('pieces', lang)}", "r"), (195, lots, "r")], lang)
        y -= 6 * mm
        if y < 30 * mm:
            c.showPage()
            y = h - 30 * mm
    c.showPage()
    c.save()
    return buf.getvalue()
