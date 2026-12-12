"""
services/quick_pdf.py

Customer-facing Estimate and Bill PDFs (Quick Estimate / Bills screens),
laid out after the studio's reference design (OUVRA_Halo_Ring_Estimate.png):

  ┌ emerald wave header · OUVRA symbol + wordmark · brand tagline ┐
  │ ESTIMATE ───            │ Estimate No. : …                    │
  │ Halo Ring               │ Date         : …                    │
  │ (1 Carat Centre Diamond)│ For          : …                    │
  │ italic line             │ Phone        : …                    │
  │ [item photo] │ ✦ GOLD · 18KT   table + Gold total               │
  │              │ ✦ DIAMONDS      table + Diamonds total           │
  │ ████ TOTAL ██████████████████████████████████ ₹58,392 ████████ │
  │ ✦ SAME DESIGN IN OTHER KARATS   comparison table                │
  │ (shield) Certified  (diamond) Lab-grown  (heart) Craftsmanship  │
  │ ─── THANK YOU FOR CHOOSING OUVRA ───                            │
  │ Instagram │ Malla Jeevan Kumar │ +91-7702990293 │ Hyd - Vizag   │
  └ emerald wave footer ──────────────────────────────────────────┘

Brand rules kept: OUVRA symbol from the website's brand folder (never the old
"OURA DIAMONDS" artwork), emerald #102321 / gold #BE9553 / ivory, Gilda
Display headings, Montserrat text, and the brand-book tagline set in
Montserrat Regular in soft gold. Fonts are bundled (assets/fonts, SIL OFL) so
the ₹ sign renders everywhere.

Sell figures only: this module only ever sees `Option` objects, which carry no
cost, margin or profit fields.
"""
from __future__ import annotations

import io
import os

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, PageBreak, PageTemplate,
    Paragraph, Spacer, Table,
)

from config.settings import PDF_PROMISES
from services.quick_estimate import (
    Option, comparison_rows, kt, money, nice_date, qty, weight_ratio,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
SYMBOL = os.path.join(ASSETS, "ouvra-symbol-gold.png")

EMERALD = colors.HexColor("#102321")
EMERALD_2 = colors.HexColor("#173A33")
EMERALD_3 = colors.HexColor("#1F4A40")
GOLD = colors.HexColor("#BE9553")
GOLD_LT = colors.HexColor("#D9BF8C")
GOLD_PALE = colors.HexColor("#F1E3C6")
IVORY = colors.HexColor("#FBF6EC")       # page
CREAM = colors.HexColor("#F4EAD6")       # highlights
INK = colors.HexColor("#1F2421")
MUTED = colors.HexColor("#6B726E")
RULE = colors.HexColor("#E3D5BA")


def _register():
    f = os.path.join(ASSETS, "fonts")
    try:
        pdfmetrics.registerFont(TTFont("Ou-Body", os.path.join(f, "Montserrat-Regular.ttf")))
        pdfmetrics.registerFont(TTFont("Ou-Medium", os.path.join(f, "Montserrat-Medium.ttf")))
        pdfmetrics.registerFont(TTFont("Ou-Bold", os.path.join(f, "Montserrat-SemiBold.ttf")))
        pdfmetrics.registerFont(TTFont("Ou-Display", os.path.join(f, "GildaDisplay-Regular.ttf")))
        try:
            pdfmetrics.registerFont(TTFont("Ou-Italic", os.path.join(f, "Lora-Italic.ttf")))
            italic = "Ou-Italic"
        except Exception:
            italic = "Times-Italic"
        return "Ou-Body", "Ou-Medium", "Ou-Bold", "Ou-Display", italic
    except Exception:          # fonts missing — still produce a PDF
        return "Helvetica", "Helvetica", "Helvetica-Bold", "Times-Roman", "Times-Italic"


BODY, MED, BOLD, DISPLAY, ITALIC = _register()

W, H = A4
MARGIN = 17 * mm
CONTENT_W = W - 2 * MARGIN
HEADER_LOW = H - 54 * mm        # lowest point of the header wave
FRAME_TOP = H - 57 * mm
FRAME_BOTTOM = 54 * mm          # footer block sits below this
PHOTO_COL = 62 * mm


# Vertical spacing scale. 1.0 normally; estimate_pdf/bill_pdf rebuild with a
# smaller value when the content would otherwise spill onto a second page.
_SCALE = 1.0


def _k(x: float) -> float:
    return x * _SCALE


def _ps(name, font=BODY, size=9, color=INK, leading=None, align=TA_LEFT, **kw):
    return ParagraphStyle(name, fontName=font, fontSize=size, textColor=color,
                          leading=leading or size * 1.35, alignment=align, **kw)


S = {
    "title": _ps("title", DISPLAY, 25, EMERALD, 28),
    "subtitle": _ps("subtitle", DISPLAY, 14.5, EMERALD, 18, spaceBefore=3),
    "tagline": _ps("tagline", ITALIC, 10.5, INK, 14),
    "mk": _ps("mk", BODY, 9.5, INK, 13),
    "mc": _ps("mc", BODY, 9.5, MUTED, 13, TA_CENTER),
    "mv": _ps("mv", MED, 10, INK, 13),
    "th": _ps("th", MED, 6.8, MUTED, 9),
    "thr": _ps("thr", MED, 6.8, MUTED, 9, TA_RIGHT),
    "thc": _ps("thc", MED, 6.8, MUTED, 9, TA_CENTER),
    "td": _ps("td", MED, 9.5, INK, 12),
    "tdc": _ps("tdc", BODY, 9.3, INK, 12, TA_CENTER),
    "tdr": _ps("tdr", MED, 9.5, INK, 12, TA_RIGHT),
    "sub": _ps("sub", MED, 9.5, EMERALD, 12),
    "subc": _ps("subc", BODY, 9, EMERALD, 12, TA_CENTER),
    "subr": _ps("subr", BOLD, 10, EMERALD, 12, TA_RIGHT),
    "cmp": _ps("cmp", BODY, 8.8, INK, 11),
    "cmpb": _ps("cmpb", MED, 8.8, EMERALD, 11),
    "cmpc": _ps("cmpc", BODY, 8.8, INK, 11, TA_CENTER),
    "cmpbc": _ps("cmpbc", BOLD, 8.8, EMERALD, 11, TA_CENTER),
    "cmpr": _ps("cmpr", BODY, 8.8, INK, 11, TA_RIGHT),
    "note": _ps("note", ITALIC, 8.3, MUTED, 11),
    "prom_t": _ps("prom_t", ITALIC, 9, INK, 11.5),
    "sml": _ps("sml", BODY, 9, INK, 12),
    "smr": _ps("smr", MED, 9, INK, 12, TA_RIGHT),
    "bal_l": _ps("bal_l", BOLD, 10, EMERALD, 13),
    "bal_v": _ps("bal_v", DISPLAY, 18, EMERALD, 21, TA_RIGHT),
}


def _r(text: str) -> str:
    """Gilda and Lora have no ₹ glyph: set just the sign in Montserrat."""
    return text.replace("₹", f'<font name="{BODY}">₹</font>')


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _spaced(c, text, font, size, x, y, space, align="left"):
    """Letter-spaced text (the reference's tracked capitals)."""
    c.saveState()       # char spacing must not leak into later drawString calls
    w = c.stringWidth(text, font, size) + space * max(len(text) - 1, 0)
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    t = c.beginText()
    t.setFont(font, size)
    t.setCharSpace(space)
    t.setTextOrigin(x, y)
    t.textOut(text)
    c.drawText(t)
    c.restoreState()
    return w


# ── Vector icons (gold line art, drawn — no icon font needed) ─────────────────
def _icon(c, kind, x, y, s, color=GOLD, lw=0.9):
    """Draw icon `kind` in an s×s box whose lower-left corner is (x, y)."""
    c.saveState()
    c.setStrokeColor(color)
    c.setFillColor(color)
    c.setLineWidth(lw)
    c.setLineJoin(1)
    c.setLineCap(1)
    p = c.beginPath()
    if kind == "shield":
        p.moveTo(x + s / 2, y + s)
        p.lineTo(x + s * .92, y + s * .84)
        p.curveTo(x + s * .92, y + s * .35, x + s * .7, y + s * .12, x + s / 2, y)
        p.curveTo(x + s * .3, y + s * .12, x + s * .08, y + s * .35, x + s * .08, y + s * .84)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        q = c.beginPath()
        q.moveTo(x + s * .3, y + s * .5)
        q.lineTo(x + s * .45, y + s * .36)
        q.lineTo(x + s * .72, y + s * .64)
        c.drawPath(q, stroke=1, fill=0)
    elif kind == "diamond":
        top, mid = y + s * .82, y + s * .6
        p.moveTo(x + s * .25, top)
        p.lineTo(x + s * .75, top)
        p.lineTo(x + s, mid)
        p.lineTo(x + s / 2, y + s * .05)
        p.lineTo(x, mid)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.line(x, mid, x + s, mid)
        c.line(x + s * .25, top, x + s * .38, mid)
        c.line(x + s * .75, top, x + s * .62, mid)
        c.line(x + s * .38, mid, x + s / 2, y + s * .05)
        c.line(x + s * .62, mid, x + s / 2, y + s * .05)
    elif kind == "seal":            # rosette: a generic hallmark seal (not the BIS logo)
        cx, cy = x + s / 2, y + s * .62
        c.circle(cx, cy, s * .36, stroke=1, fill=0)
        c.circle(cx, cy, s * .24, stroke=1, fill=0)
        q = c.beginPath()
        q.moveTo(cx - s * .2, cy - s * .3)
        q.lineTo(cx - s * .28, y)
        q.lineTo(cx - s * .12, y + s * .08)
        q.lineTo(cx - s * .04, y - s * .02)
        q.lineTo(cx - s * .02, cy - s * .36)
        q.moveTo(cx + s * .2, cy - s * .3)
        q.lineTo(cx + s * .28, y)
        q.lineTo(cx + s * .12, y + s * .08)
        q.lineTo(cx + s * .04, y - s * .02)
        q.lineTo(cx + s * .02, cy - s * .36)
        c.drawPath(q, stroke=1, fill=0)
    elif kind == "heart":
        p.moveTo(x + s / 2, y + s * .1)
        p.curveTo(x - s * .05, y + s * .45, x + s * .1, y + s * 1.0, x + s / 2, y + s * .72)
        p.curveTo(x + s * .9, y + s * 1.0, x + s * 1.05, y + s * .45, x + s / 2, y + s * .1)
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "instagram":
        c.roundRect(x + s * .06, y + s * .06, s * .88, s * .88, s * .26, stroke=1, fill=0)
        c.circle(x + s / 2, y + s / 2, s * .21, stroke=1, fill=0)
        c.circle(x + s * .73, y + s * .73, s * .05, stroke=0, fill=1)
    elif kind == "person":
        c.circle(x + s / 2, y + s * .72, s * .2, stroke=1, fill=0)
        p.moveTo(x + s * .12, y + s * .05)
        p.curveTo(x + s * .12, y + s * .45, x + s * .88, y + s * .45, x + s * .88, y + s * .05)
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "phone":
        p.moveTo(x + s * .18, y + s * .92)
        p.lineTo(x + s * .38, y + s * .92)
        p.lineTo(x + s * .45, y + s * .68)
        p.lineTo(x + s * .33, y + s * .58)
        p.curveTo(x + s * .42, y + s * .4, x + s * .6, y + s * .22, x + s * .42 + s * .0, y + s * .25)
        p.moveTo(x + s * .33, y + s * .58)
        p.curveTo(x + s * .43, y + s * .38, x + s * .57, y + s * .3, x + s * .62, y + s * .3)
        p.lineTo(x + s * .72, y + s * .42)
        p.lineTo(x + s * .92, y + s * .34)
        p.lineTo(x + s * .92, y + s * .14)
        p.curveTo(x + s * .5, y + s * .1, x + s * .1, y + s * .5, x + s * .18, y + s * .92)
        c.drawPath(p, stroke=0, fill=1)
    elif kind == "pin":
        p.moveTo(x + s / 2, y)
        p.curveTo(x + s * .05, y + s * .5, x + s * .1, y + s, x + s / 2, y + s)
        p.curveTo(x + s * .9, y + s, x + s * .95, y + s * .5, x + s / 2, y)
        c.drawPath(p, stroke=1, fill=0)
        c.circle(x + s / 2, y + s * .62, s * .13, stroke=1, fill=0)
    elif kind == "star":           # the reference's ✦ section mark
        cx, cy, r, k = x + s / 2, y + s / 2, s / 2, s * .13
        p.moveTo(cx, cy + r)
        p.curveTo(cx + k * .3, cy + k, cx + k, cy + k * .3, cx + r, cy)
        p.curveTo(cx + k, cy - k * .3, cx + k * .3, cy - k, cx, cy - r)
        p.curveTo(cx - k * .3, cy - k, cx - k, cy - k * .3, cx - r, cy)
        p.curveTo(cx - k, cy + k * .3, cx - k * .3, cy + k, cx, cy + r)
        c.drawPath(p, stroke=0, fill=1)
    c.restoreState()


class SectionTitle(Flowable):
    """✦  GOLD · 18KT  — gold star, tracked serif capitals."""

    def __init__(self, text, width):
        super().__init__()
        self.text, self.width, self.height = text.upper(), width, 14

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        _icon(c, "star", 0, 2, 9.5)
        c.setFillColor(EMERALD if not self.text.startswith("SAME") else EMERALD)
        _spaced(c, self.text, DISPLAY, 11, 16, 3.2, 1.6)


class Eyebrow(Flowable):
    """ESTIMATE ─────  (tracked gold serif + gold rule)."""

    def __init__(self, text, width):
        super().__init__()
        self.text, self.width, self.height = text.upper(), width, 16

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(GOLD)
        w = _spaced(c, self.text, DISPLAY, 13.5, 0, 3, 3.2)
        c.setStrokeColor(GOLD)
        c.setLineWidth(0.8)
        c.line(w + 9, 7.5, min(w + 9 + 46 * mm, self.width), 7.5)


class Photo(Flowable):
    """The item photo, fitted into a square with soft rounded corners."""

    def __init__(self, data: bytes, side: float):
        super().__init__()
        self.side = side
        self.img = ImageReader(io.BytesIO(data))
        iw, ih = self.img.getSize()
        scale = max(side / iw, side / ih)        # fill the square; edges are clipped
        self.w, self.h = iw * scale, ih * scale

    def wrap(self, aw, ah):
        return self.side, self.side

    def draw(self):
        c, s = self.canv, self.side
        c.saveState()
        path = c.beginPath()
        path.roundRect(0, 0, s, s, 5 * mm)
        c.clipPath(path, stroke=0, fill=0)
        c.setFillColor(colors.white)
        c.rect(0, 0, s, s, stroke=0, fill=1)
        c.drawImage(self.img, (s - self.w) / 2, (s - self.h) / 2, self.w, self.h,
                    preserveAspectRatio=True, mask="auto")
        c.restoreState()
        c.setStrokeColor(GOLD_PALE)
        c.setLineWidth(0.8)
        c.roundRect(0, 0, s, s, 5 * mm, stroke=1, fill=0)


# ── Page furniture: wave header, footer, contacts ─────────────────────────────
def _header(c, brand):
    c.saveState()
    c.setFillColor(IVORY)
    c.rect(0, 0, W, H, stroke=0, fill=1)

    def wave(dy=0.0):
        p = c.beginPath()
        p.moveTo(0, H)
        p.lineTo(W, H)
        p.lineTo(W, HEADER_LOW + 26 + dy)
        p.curveTo(W * .72, HEADER_LOW - 6 + dy, W * .38, HEADER_LOW + 40 + dy, 0, HEADER_LOW + 14 + dy)
        p.close()
        return p

    c.setFillColor(EMERALD)
    c.drawPath(wave(), stroke=0, fill=1)
    c.saveState()
    c.clipPath(wave(), stroke=0, fill=0)     # folds stay inside the header
    # soft "silk" folds
    c.setFillColor(EMERALD_3)
    c.setFillAlpha(0.35)
    f = c.beginPath()
    f.moveTo(0, H - 30)
    f.curveTo(W * .22, H - 10, W * .32, H - 120, W * .55, H - 150)
    f.curveTo(W * .3, H - 135, W * .15, H - 95, 0, H - 120)
    f.close()
    c.drawPath(f, stroke=0, fill=1)
    c.setFillColor(EMERALD_2)
    c.setFillAlpha(0.55)
    g = c.beginPath()
    g.moveTo(W, H - 20)
    g.curveTo(W * .86, H - 60, W * .8, H - 120, W * .62, H - 160)
    g.curveTo(W * .82, H - 140, W * .93, H - 110, W, H - 115)
    g.close()
    c.drawPath(g, stroke=0, fill=1)
    c.setFillAlpha(1)
    c.restoreState()
    # gold edges
    for dy, lw, col in ((0, 1.8, GOLD), (-3.2, 0.5, GOLD_LT)):
        e = c.beginPath()
        e.moveTo(W, HEADER_LOW + 26 + dy)
        e.curveTo(W * .72, HEADER_LOW - 6 + dy, W * .38, HEADER_LOW + 40 + dy, 0, HEADER_LOW + 14 + dy)
        c.setStrokeColor(col)
        c.setLineWidth(lw)
        c.drawPath(e, stroke=1, fill=0)

    # symbol + wordmark
    sym_w = 33 * mm
    sym_h = sym_w * 483 / 1029
    if os.path.exists(SYMBOL):
        c.drawImage(SYMBOL, (W - sym_w) / 2, H - 7 * mm - sym_h, sym_w, sym_h,
                    mask="auto", preserveAspectRatio=True)
    word, tag = brand["wordmark"], brand["descriptor"]
    c.setFillColor(GOLD_LT)
    _spaced(c, word.upper(), DISPLAY, 24, W / 2, H - 33.5 * mm, 6.5, "center")
    c.setFillColor(IVORY)
    _spaced(c, tag.upper(), BODY, 7, W / 2, H - 39 * mm, 3, "center")
    # brand-book tagline: Montserrat Regular, soft gold
    if brand.get("tagline"):
        c.setFillColor(GOLD_LT)
        y = H - 19 * mm
        for line in brand["tagline"]:
            _spaced(c, line.upper(), BODY, 7.2, W - MARGIN, y, 2.4, "right")
            y -= 11
    c.restoreState()


def _footer(c, brand):
    c.saveState()
    # bottom wave band
    base = 13 * mm
    p = c.beginPath()
    p.moveTo(0, 0)
    p.lineTo(W, 0)
    p.lineTo(W, base + 4)
    p.curveTo(W * .66, base + 22, W * .33, base - 12, 0, base + 8)
    p.close()
    c.setFillColor(EMERALD)
    c.drawPath(p, stroke=0, fill=1)
    e = c.beginPath()
    e.moveTo(W, base + 4)
    e.curveTo(W * .66, base + 22, W * .33, base - 12, 0, base + 8)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.6)
    c.drawPath(e, stroke=1, fill=0)

    # the three promises, at a fixed place above the thank-you line
    pr = Promises(PDF_PROMISES)
    pr.wrap(CONTENT_W, 0)
    pr.drawOn(c, MARGIN, 41.5 * mm)

    # thank-you line between rules
    y = 35 * mm
    c.setFillColor(EMERALD)
    w = _spaced(c, f"THANK YOU FOR CHOOSING {brand['wordmark'].upper()}", BODY, 8.6,
                W / 2, y, 2.6, "center")
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.7)
    c.line(MARGIN, y + 3, W / 2 - w / 2 - 10, y + 3)
    c.line(W / 2 + w / 2 + 10, y + 3, W - MARGIN, y + 3)

    # contacts: name │ phone │ places on one line, the Instagram link (printed
    # in full — people type it from paper) centred on the line below
    items = [x for x in brand["contacts"] if x[1]]
    main = [x for x in items if x[0] != "instagram"]
    insta = [x for x in items if x[0] == "instagram"]
    _contact_row(c, main, 26.5 * mm)
    _contact_row(c, insta, 20.5 * mm)
    c.restoreState()


def _contact_row(c, items, y, size=8.8):
    """icon + text pairs, separated by thin gold bars, centred on the page."""
    if not items:
        return
    gap, isz = 14, 9.5
    while True:
        widths = [isz + 5 + c.stringWidth(v, BODY, size) for _, v, _ in items]
        total = sum(widths) + gap * 2 * (len(items) - 1)
        if total <= CONTENT_W or size <= 7:
            break
        size -= 0.2
    x = (W - total) / 2
    for i, ((kind, text, link), wd) in enumerate(zip(items, widths)):
        _icon(c, kind, x, y - 1.5, isz, EMERALD, 0.85)
        c.setFillColor(INK)
        c.setFont(BODY, size)
        c.drawString(x + isz + 5, y, text)
        if link:
            c.linkURL(link, (x, y - 3, x + wd, y + 10), relative=0)
        x += wd
        if i < len(items) - 1:
            c.setStrokeColor(GOLD)
            c.setLineWidth(0.6)
            c.line(x + gap, y - 2, x + gap, y + 9)
            x += gap * 2


def _doc(buf, brand, title):
    doc = BaseDocTemplate(buf, pagesize=A4, title=title, author=brand["wordmark"],
                          leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=H - FRAME_TOP, bottomMargin=FRAME_BOTTOM)
    frame = Frame(MARGIN, FRAME_BOTTOM, CONTENT_W, FRAME_TOP - FRAME_BOTTOM, id="f",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def on_page(c, d):
        _header(c, brand)
        _footer(c, brand)

    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=on_page)])
    return doc


# ── Blocks ────────────────────────────────────────────────────────────────────
def _split_item(item: str) -> tuple[str, str]:
    """'Halo Ring (1 Carat Centre Diamond)' -> ('Halo Ring', '(1 Carat Centre Diamond)')."""
    item = (item or "Your piece").strip()
    if "(" in item and not item.startswith("("):
        i = item.index("(")
        return item[:i].strip(), item[i:].strip()
    return item, ""


def _heading(kind: str, item: str, line: str, meta: list[tuple[str, str]]):
    title, sub = _split_item(item)
    left = [Eyebrow(kind, CONTENT_W - 72 * mm), Spacer(1, 6),
            Paragraph(_esc(title), S["title"])]
    if sub:
        left.append(Paragraph(_esc(sub), S["subtitle"]))
    if line.strip():
        left += [Spacer(1, 7), Paragraph(_esc(line.strip()), S["tagline"])]
    rows = [[Paragraph(k, S["mk"]), Paragraph(":", S["mc"]), Paragraph(v, S["mv"])]
            for k, v in meta if v]
    right = Table(rows, colWidths=[25 * mm, 5 * mm, 37 * mm])
    right.setStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])
    t = Table([[left, "", right]], colWidths=[CONTENT_W - 72 * mm, 5 * mm, 67 * mm])
    t.setStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEAFTER", (1, 0), (1, 0), 0.9, GOLD),
                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (2, 0), (2, 0), 10)])
    return t


def _section_table(title: str, lines, caption: str, width: float):
    """One section (Gold / Diamonds / Other): its lines and a subtotal band."""
    cw = ([width * .40, width * .17, width * .23, width * .20] if width > 100 * mm
          else [width * .37, width * .16, width * .25, width * .22])
    data = [[Paragraph("DESCRIPTION", S["th"]), Paragraph("WEIGHT", S["thc"]),
             Paragraph("RATE", S["thc"]), Paragraph("AMOUNT", S["thr"])]]
    for l in lines:
        desc = _esc(l.label)
        if l.detail:
            desc += f'<br/><font name="{BODY}" size="7" color="#6B726E">{_esc(l.detail)}</font>'
        data.append([
            Paragraph(desc, S["td"]),
            Paragraph(f"{qty(l.qty)} {l.unit}" if l.unit else "—", S["tdc"]),
            Paragraph(f"{money(l.rate)} / {l.unit}" if l.unit else "—", S["tdc"]),
            Paragraph(money(l.amount), S["tdr"]),
        ])
    name = title.split(" ·")[0]
    data.append([Paragraph(f"{name} total", S["sub"]), Paragraph(caption, S["subc"]), "",
                 Paragraph(money(sum(l.amount for l in lines)), S["subr"])])
    n = len(data)
    style = [
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD),
        ("LINEBELOW", (0, 1), (-1, n - 2), 0.4, RULE),
        ("BACKGROUND", (0, n - 1), (-1, n - 1), GOLD_PALE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), _k(4.2)),
        ("BOTTOMPADDING", (0, 0), (-1, -1), _k(4.2)),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, n - 1), (0, n - 1), 8), ("RIGHTPADDING", (-1, n - 1), (-1, n - 1), 8),
        ("SPAN", (1, n - 1), (2, n - 1)),       # "1.4 ct · 20 pcs" gets two columns
    ]
    return [SectionTitle(title, width), Spacer(1, 4),
            Table(data, colWidths=cw, style=style), Spacer(1, _k(3 * mm))]


def _body(opt: Option, photo: bytes | None) -> list:
    """Sections, with the item photo beside them when there is one."""
    secs = opt.sections
    if not photo:
        # No photo: Gold and Diamonds sit side by side (the photo's space goes
        # to the second section) so the page doesn't turn into two wide, thin
        # tables. A third section (certificate/hallmark) runs full width below.
        if len(secs) >= 2:
            half = (CONTENT_W - 8 * mm) / 2
            cols = [_section_table(t, l, c_, half) for t, l, c_ in secs[:2]]
            t = Table([[cols[0], "", cols[1]]], colWidths=[half, 8 * mm, half])
            t.setStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)])
            out = [t]
            for title, lines, cap in secs[2:]:
                out += _section_table(title, lines, cap, CONTENT_W)
            return out
        return _section_table(*secs[0], CONTENT_W)
    w = CONTENT_W - PHOTO_COL - 6 * mm
    right = []
    for title, lines, cap in secs:
        right += _section_table(title, lines, cap, w)
    t = Table([[Photo(photo, PHOTO_COL), "", right]],
              colWidths=[PHOTO_COL, 6 * mm, w])
    t.setStyle([("VALIGN", (0, 0), (0, 0), "MIDDLE"), ("VALIGN", (2, 0), (2, 0), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)])
    return [t]


class TotalBand(Flowable):
    """Emerald band: TOTAL (tracked ivory) │ amount in gold serif."""

    def __init__(self, label, amount, width=CONTENT_W):
        super().__init__()
        self.label, self.amount, self.width, self.height = label.upper(), amount, width, 13.5 * mm

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(EMERALD)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        c.setFillColor(GOLD_LT)
        _spaced(c, self.label, DISPLAY, 13, 8 * mm, self.height / 2 - 4.5, 3.4)
        digits = money(self.amount)[1:]
        right = self.width - 7 * mm
        c.setFont(DISPLAY, 23)
        dw = c.stringWidth(digits, DISPLAY, 23)
        c.drawRightString(right, self.height / 2 - 7.5, digits)
        c.setFont(BODY, 19)          # ₹ isn't in Gilda Display
        rw = c.stringWidth("₹", BODY, 19)
        c.drawString(right - dw - rw - 1, self.height / 2 - 6.8, "₹")
        aw = dw + rw + 1
        c.setStrokeColor(GOLD)
        c.setLineWidth(0.8)
        x = self.width - 7 * mm - aw - 6 * mm
        c.line(x, self.height * .25, x, self.height * .75)


def _comparison(options: list[Option]):
    rows = comparison_rows(options)
    base = options[0]
    hdr = ["KARAT", "GOLD WT", "RATE / G", "GOLD + MAKING", "DIAMONDS", "TOTAL",
           f"VS {kt(base.karat)}"]
    data = [[Paragraph(h, S["th"] if i == 0 else (S["thr"] if i == 6 else S["thc"]))
             for i, h in enumerate(hdr)]]
    for r in rows:
        b = r["is_base"]
        d = r["diff"]
        diff = "—" if b else (("+" if d > 0 else "-") + money(abs(d)) if d else "—")
        data.append([
            Paragraph(kt(r["karat"]) + (" (quoted)" if b else ""), S["cmpb"] if b else S["cmp"]),
            Paragraph(f"{qty(r['weight'], 2)} g", S["cmpc"]),
            Paragraph(money(r["rate"]), S["cmpc"]),
            Paragraph(money(r["gold_making"]), S["cmpc"]),
            Paragraph(money(r["diamonds"]), S["cmpc"]),
            Paragraph(money(r["total"]), S["cmpbc"]),
            Paragraph(diff, S["cmpr"]),
        ])
    cw = [CONTENT_W * f for f in (.17, .12, .13, .17, .14, .14, .13)]
    style = [("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD),
             ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), _k(3.4)), ("BOTTOMPADDING", (0, 0), (-1, -1), _k(3.4)),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    for i, r in enumerate(rows, 1):
        if r["is_base"]:
            style.append(("BACKGROUND", (0, i), (-1, i), GOLD_PALE))
    ratios = " · ".join(f"{kt(o.karat)} ×{weight_ratio(base.karat, o.karat):.2f}"
                        for o in options[1:])
    foot = Paragraph(_r(f"Same diamonds in every karat. Gold weight: {ratios} of the "
                        f"{kt(base.karat)} weight; rate = 24KT × purity."), S["note"])
    return KeepTogether([SectionTitle("Same design in other karats", CONTENT_W), Spacer(1, 4),
                         Table(data, colWidths=cw, style=style), Spacer(1, 3), foot])


class Promises(Flowable):
    """Three icon + italic two-line promises, divided by thin gold rules."""

    def __init__(self, items, width=CONTENT_W):
        super().__init__()
        self.items, self.width, self.height = items, width, 12 * mm

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        n = len(self.items)
        col = self.width / n
        isz = 16 if n <= 3 else 14
        for i, (icon, a, b) in enumerate(self.items):
            x0 = i * col
            room = col - isz - 8 - 6
            fs = 9.2
            while fs > 6.8 and max(c.stringWidth(a, ITALIC, fs), c.stringWidth(b, ITALIC, fs)) > room:
                fs -= 0.2
            tw = max(c.stringWidth(a, ITALIC, fs), c.stringWidth(b, ITALIC, fs))
            start = x0 + (col - (isz + 8 + tw)) / 2
            _icon(c, icon, start, self.height / 2 - isz / 2, isz, EMERALD, 0.9)
            c.setFillColor(INK)
            c.setFont(ITALIC, fs)
            c.drawString(start + isz + 8, self.height / 2 + 2, a)
            c.drawString(start + isz + 8, self.height / 2 - fs - 1, b)
            if i:
                c.setStrokeColor(GOLD)
                c.setLineWidth(0.6)
                c.line(x0, 4, x0, self.height - 4)


# ── Public ────────────────────────────────────────────────────────────────────
def _pages(story_maker, brand) -> int:
    """How many pages these flowables take on their own (test build)."""
    doc = _doc(io.BytesIO(), brand, "fit")
    doc.build(story_maker())
    return doc.page


def _fit(story_maker, brand) -> list:
    """
    Flowables for ONE page: built at normal spacing, or — if that spills onto a
    second page — rebuilt tighter (×0.7, then ×0.45). Each page is fitted on its
    own, so a long item page never squeezes the others.
    """
    global _SCALE
    try:
        for scale in (1.0, 0.7, 0.45):
            _SCALE = scale
            if _pages(story_maker, brand) <= 1:
                break
        return story_maker()          # fresh flowables, at the scale that fit
    finally:
        _SCALE = 1.0


def _join(chunks: list[list]) -> list:
    out = []
    for i, ch in enumerate(chunks):
        if i:
            out.append(PageBreak())
        out += ch
    return out


def _rate_note(opt: Option, when, gst_rate: float = 0.0) -> Paragraph:
    rate_txt = (f"24KT {money(opt.rate_24k)}/g" if opt.rate_24k
                else f"{kt(opt.karat)} {money(opt.gold_rate)}/g")
    bits = [f"Gold rate {rate_txt} on {nice_date(when)}.",
            "Final amount is on the actual weight once the piece is made."]
    if gst_rate:
        bits.append(f"GST {gst_rate * 100:g}% extra.")
    return Paragraph(_r(" ".join(bits)), S["note"])


def _payments_block(payments: list[dict], total: int) -> list:
    """Payments received + balance. Nothing at all until a payment exists."""
    if not payments:
        return []
    paid = sum(int(p["amount"]) for p in payments)
    balance = total - paid
    rows = [[Paragraph("DATE", S["th"]), Paragraph("MODE", S["th"]),
             Paragraph("NOTE", S["th"]), Paragraph("RECEIVED", S["thr"])]]
    for p in payments:
        rows.append([Paragraph(nice_date(p["date"]), S["sml"]),
                     Paragraph(_esc(p.get("mode", "")), S["sml"]),
                     Paragraph(_esc(p.get("notes", "")), S["sml"]),
                     Paragraph(money(p["amount"]), S["smr"])])
    rows.append([Paragraph("Total received", S["sub"]), "", "",
                 Paragraph(money(paid), S["subr"])])
    rows.append([Paragraph("BALANCE DUE" if balance > 0 else "PAID IN FULL", S["bal_l"]),
                 "", "", Paragraph(_r(money(max(balance, 0))), S["bal_v"])])
    n = len(rows)
    pt = Table(rows, colWidths=[30 * mm, 30 * mm, CONTENT_W - 106 * mm, 46 * mm])
    pt.setStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD),
                 ("LINEBELOW", (0, 1), (-1, n - 3), 0.4, RULE),
                 ("BACKGROUND", (0, n - 2), (-1, n - 2), GOLD_PALE),
                 ("BACKGROUND", (0, n - 1), (-1, n - 1), CREAM),
                 ("LINEABOVE", (0, n - 1), (-1, n - 1), 1.2, GOLD),
                 ("LINEBELOW", (0, n - 1), (-1, n - 1), 1.2, GOLD),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), _k(3.6)),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), _k(3.6)),
                 ("TOPPADDING", (0, n - 1), (-1, n - 1), _k(6.5)),
                 ("BOTTOMPADDING", (0, n - 1), (-1, n - 1), _k(6.5)),
                 ("SPAN", (0, n - 2), (2, n - 2)), ("SPAN", (0, n - 1), (2, n - 1)),
                 ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)])
    return [Spacer(1, _k(3.5 * mm)),
            KeepTogether([SectionTitle("Payments received", CONTENT_W), Spacer(1, 4), pt])]


def _gst_rows(net: int, gst: int) -> list:
    if not gst:
        return []
    g = Table([[Paragraph("Subtotal", S["sml"]), Paragraph(money(net), S["smr"])],
               [Paragraph("GST", S["sml"]), Paragraph(money(gst), S["smr"])]],
              colWidths=[CONTENT_W - 50 * mm, 50 * mm])
    g.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])
    return [g, Spacer(1, 3)]


def _summary_table(rows: list[dict]) -> Table:
    """Summary page: one line per item, with a small photo when there is one."""
    thumbs = any(r.get("photo") for r in rows)
    tw = 16 * mm if thumbs else 0
    cw = [9 * mm] + ([tw] if thumbs else []) + \
         [CONTENT_W - 9 * mm - tw - 112 * mm, 22 * mm, 26 * mm, 30 * mm, 34 * mm]
    hdr = ["NO."] + ([""] if thumbs else []) + ["ITEM", "KARAT", "GOLD", "DIAMONDS", "AMOUNT"]
    data = [[Paragraph(h, S["thr"] if h == "AMOUNT" else (S["th"] if h in ("NO.", "ITEM", "")
                                                         else S["thc"])) for h in hdr]]
    for i, r in enumerate(rows, 1):
        o = r["option"]
        name = _esc(r["name"] or "Item")
        if r.get("huid"):
            name += f'<br/><font name="{BODY}" size="7" color="#6B726E">HUID {_esc(r["huid"])}</font>'
        row = [Paragraph(str(i), S["td"])]
        if thumbs:
            row.append(Photo(r["photo"], 14 * mm) if r.get("photo") else "")
        row += [Paragraph(name, S["td"]),
                Paragraph(kt(o.karat), S["tdc"]),
                Paragraph(f"{qty(o.gold_weight)} g", S["tdc"]),
                Paragraph(f"{qty(o.diamond_carat)} ct" if o.diamond_carat else "—", S["tdc"]),
                Paragraph(money(o.total), S["tdr"])]
        data.append(row)
    style = [("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD),
             ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), _k(5)), ("BOTTOMPADDING", (0, 0), (-1, -1), _k(5)),
             ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    return Table(data, colWidths=cw, style=style)


# ── Public ────────────────────────────────────────────────────────────────────
def estimate_pdf(*, brand: dict, estimate_id: str, when, customer: str, phone: str,
                 items: list[dict], note: str = "", gst_rate: float = 0.0) -> bytes:
    """
    items: [{"name", "line", "options": [Option…] (first = quoted), "photo"}]
    One page per item; with more than one item, a summary page with the
    combined total follows.
    """
    n = len(items)
    meta = [("Estimate No.", estimate_id), ("Date", nice_date(when)),
            ("For", _esc(customer)), ("Phone", _esc(phone))]

    def item_page(i, it):
        def make():
            base = it["options"][0]
            m = meta + ([("Item", f"{i + 1} of {n}")] if n > 1 else [])
            story = [_heading("Estimate", it["name"], it.get("line", ""), m),
                     Spacer(1, _k(4.5 * mm))]
            story += _body(base, it.get("photo"))
            story += [Spacer(1, 1 * mm),
                      TotalBand("Item total" if n > 1 else "Total", base.total),
                      Spacer(1, 2.5 * mm), _rate_note(base, when, gst_rate if n == 1 else 0),
                      Spacer(1, 4 * mm)]
            if n == 1 and note.strip():
                story += [Paragraph(_esc(note.strip()), S["sml"]), Spacer(1, 4 * mm)]
            if len(it["options"]) > 1:
                story += [_comparison(it["options"])]
            return story
        return make

    def summary():
        rows = [{"name": it["name"], "option": it["options"][0], "photo": it.get("photo")}
                for it in items]
        net = sum(r["option"].total for r in rows)
        story = [_heading("Estimate", "Summary", "", meta + [("Items", str(n))]),
                 Spacer(1, _k(6 * mm)), SectionTitle("Your selection", CONTENT_W), Spacer(1, 4),
                 _summary_table(rows), Spacer(1, _k(5 * mm)),
                 TotalBand("Combined total", net), Spacer(1, 2.5 * mm),
                 _rate_note(items[0]["options"][0], when, gst_rate), Spacer(1, 4 * mm)]
        if note.strip():
            story += [Paragraph(_esc(note.strip()), S["sml"])]
        return story

    chunks = [_fit(item_page(i, it), brand) for i, it in enumerate(items)]
    if n > 1:
        chunks.append(_fit(summary, brand))
    buf = io.BytesIO()
    _doc(buf, brand, f"Estimate {estimate_id}").build(_join(chunks))
    return buf.getvalue()


def bill_pdf(*, brand: dict, bill_no: str, when, order_id: str, customer: str,
             phone: str, items: list[dict], gst_amount: int, payments: list[dict],
             note: str = "") -> bytes:
    """
    items: [{"name", "line", "option": Option (the chosen karat), "photo", "huid"}]
    One page per item; payments and the balance appear only once something has
    been received — on the item page for a single item, otherwise on the
    summary page with the combined total.
    """
    n = len(items)
    net = sum(it["option"].total for it in items)
    total = net + gst_amount
    meta = [("Bill No.", bill_no), ("Date", nice_date(when)), ("Order", order_id),
            ("Customer", _esc(customer)), ("Phone", _esc(phone))]
    gstin = [("GSTIN", _esc(brand.get("gstin", "")))]

    def item_page(i, it):
        def make():
            opt = it["option"]
            m = meta + ([("Item", f"{i + 1} of {n}")] if n > 1 else []) + \
                [("HUID", _esc(it.get("huid", "")))] + (gstin if n == 1 else [])
            story = [_heading("Bill", it["name"], it.get("line", ""), m),
                     Spacer(1, _k(4.5 * mm))]
            story += _body(opt, it.get("photo"))
            if n == 1:
                story += _gst_rows(net, gst_amount)
                story += [TotalBand("Total", total)]
                story += _payments_block(payments, total)
            else:
                story += [TotalBand("Item total", opt.total)]
            if n == 1 and note.strip():
                story += [Spacer(1, 4 * mm), Paragraph(_esc(note.strip()), S["sml"])]
            return story
        return make

    def summary():
        rows = [{"name": it["name"], "option": it["option"], "photo": it.get("photo"),
                 "huid": it.get("huid", "")} for it in items]
        story = [_heading("Bill", "Summary", "", meta + [("Items", str(n))] + gstin),
                 Spacer(1, _k(6 * mm)), SectionTitle("Items", CONTENT_W), Spacer(1, 4),
                 _summary_table(rows), Spacer(1, _k(5 * mm))]
        story += _gst_rows(net, gst_amount)
        story += [TotalBand("Combined total", total)]
        story += _payments_block(payments, total)
        if note.strip():
            story += [Spacer(1, 4 * mm), Paragraph(_esc(note.strip()), S["sml"])]
        return story

    chunks = [_fit(item_page(i, it), brand) for i, it in enumerate(items)]
    if n > 1:
        chunks.append(_fit(summary, brand))
    buf = io.BytesIO()
    _doc(buf, brand, f"Bill {bill_no}").build(_join(chunks))
    return buf.getvalue()
