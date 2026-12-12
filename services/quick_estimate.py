"""
services/quick_estimate.py

The arithmetic and the wording behind the Quick Estimate and Bills screens.
Pure Python — no Streamlit, no MongoDB — so every number here can be checked
without running the app (see tests/test_quick_estimate.py).

How a figure is built
---------------------
You give the 24KT gold rate. Each karat's rate is

    24KT rate × purity factor (config.GOLD_PURITY), rounded to the rupee
    e.g. ₹13,900 × 0.760 = ₹10,564 for 18KT;  ₹13,000 × 0.595 = ₹7,735 for 14KT

Every line is  quantity × rate = amount,  rounded to the whole rupee, and the
total is the sum of the rounded lines — so the total always equals what a
customer gets by adding up the printed lines.

An estimate is set out in sections:
    GOLD      gold + making charges (making is charged per gram of gold)
    DIAMONDS  one line per group, with total carat and value
    (extras)  certificate / hallmark, only on orders from the full builder

Same design, other karats (the comparison table)
------------------------------------------------
The piece has one volume, so its weight scales with density. The ratios are
the studio's spec-sheet ones — the same table the OUVRA website uses for
"what would this cost in 14K?" (src/lib/pricing/metal.ts): 18K → 14K ×0.85,
18K → 10K ×0.76. Diamonds don't change between karats.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from config.settings import GOLD_PURITY

# ── Karats ────────────────────────────────────────────────────────────────────
# purity_label is what gets stored on the order doc (a GOLD_PURITY key, so the
# full estimation builder and the vendor ledger keep working on these docs).
# weight_ratio is relative to Sterling 925 (exact seventeenths).
KARATS: dict[str, dict] = {
    "22K": {"purity_label": "22K (91.6%)", "weight_ratio": 28.5 / 17},
    "18K": {"purity_label": "18K (75.0%)", "weight_ratio": 25.0 / 17},
    "14K": {"purity_label": "14K (58.3%)", "weight_ratio": 21.25 / 17},
    "10K": {"purity_label": "10k (41.7%)", "weight_ratio": 19.0 / 17},
    "9K":  {"purity_label": "9K (37.5%)",  "weight_ratio": 18.4 / 17},
}
KARAT_KEYS = list(KARATS)
DEFAULT_COMPARE = ["18K", "14K", "10K"]

# 9K is not in the studio's spec sheets: its weight ratio comes from the
# published 9K density (~11.2 g/cm³) and its purity factor in GOLD_PURITY is
# provisional. The UI says so whenever 9K is used.
PROVISIONAL_KARATS = {"9K"}

DEFAULT_MAKING_PER_GRAM = 1500.0


def kt(karat: str) -> str:
    """'18K' -> '18KT' (how the studio writes it)."""
    return karat.replace("K", "KT")


def purity_factor(karat: str) -> float:
    return float(GOLD_PURITY[KARATS[karat]["purity_label"]])


def karat_from_purity_label(label: str) -> str | None:
    for k, v in KARATS.items():
        if v["purity_label"] == label:
            return k
    return None


def rate_for(rate_24k: float, karat: str) -> float:
    """₹/g for a karat from the 24KT rate. Whole rupees."""
    return float(rupees(rate_24k * purity_factor(karat)))


def convert_weight(weight: float, from_k: str, to_k: str) -> float:
    """Same design, other karat. Rounded to 2 decimals (what a scale shows)."""
    w = weight * KARATS[to_k]["weight_ratio"] / KARATS[from_k]["weight_ratio"]
    return round_to(w, 2)


def weight_ratio(from_k: str, to_k: str) -> float:
    return KARATS[to_k]["weight_ratio"] / KARATS[from_k]["weight_ratio"]


# ── Rounding / formatting ─────────────────────────────────────────────────────
def round_to(x: float, dp: int) -> float:
    q = Decimal(1).scaleb(-dp)
    return float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


def rupees(x: float) -> int:
    """Half-up to the whole rupee (Python's round() would send ₹0.5 to even)."""
    return int(Decimal(str(x)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def inr(n: float) -> str:
    """Indian grouping: 143512 -> '1,43,512'."""
    neg = n < 0
    s = str(abs(rupees(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + s


def money(n: float) -> str:
    return f"₹{inr(n)}"


def signed_money(n: float) -> str:
    if rupees(n) == 0:
        return "—"
    return ("+" if n > 0 else "−") + money(abs(n))


def qty(x: float, dp: int = 3) -> str:
    """3.0 -> '3', 2.5 -> '2.5', 0.49 -> '0.49', 1.105 -> '1.105'."""
    s = f"{round_to(x, dp):.{dp}f}".rstrip("0").rstrip(".")
    return s or "0"


def nice_date(d) -> str:
    if isinstance(d, str):
        try:
            d = datetime.fromisoformat(d[:10]).date()
        except ValueError:
            return d
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime("%d %b %Y") if isinstance(d, date) else str(d)


# ── Model ─────────────────────────────────────────────────────────────────────
@dataclass
class Line:
    label: str           # "Gold (18KT)", "Centre Diamond", "Making Charges"
    qty: float = 0.0     # grams or carats; 0 for a flat charge
    unit: str = ""       # "g" | "ct" | ""
    rate: float = 0.0
    amount: int = 0
    detail: str = ""     # "20 pcs × 0.02 ct" — shown under the label

    @property
    def working(self) -> str:
        """'3 g × ₹10,564' — empty for a flat charge."""
        if self.unit and self.qty:
            return f"{qty(self.qty)} {self.unit} × {money(self.rate)}"
        return ""


@dataclass
class Diamond:
    """
    One group of stones. `carat` is always the group's TOTAL weight — that is
    what ₹/carat multiplies. When entered per stone, `pcs` is the count and the
    per-stone weight is carat / pcs.
    """
    label: str
    carat: float
    rate: float           # ₹ per carat
    pcs: int = 0          # 0 = entered as a total weight

    @property
    def per_stone(self) -> float:
        return self.carat / self.pcs if self.pcs else 0.0

    @property
    def detail(self) -> str:
        if self.pcs > 1:
            return f"{self.pcs} pcs × {qty(self.per_stone)} ct"
        if self.pcs == 1:
            return "1 pc"
        return ""

    def line(self) -> Line:
        return Line(self.label, self.carat, "ct", self.rate,
                    rupees(self.carat * self.rate), self.detail)


def diamond_from_pieces(label: str, pcs: int, ct_each: float, rate: float) -> Diamond:
    return Diamond(label, round_to(pcs * ct_each, 4), rate, int(pcs))


@dataclass
class Option:
    karat: str
    gold_weight: float
    gold_rate: float               # ₹/g for this karat
    making_rate: float
    diamonds: list[Diamond] = field(default_factory=list)
    extras: list[Line] = field(default_factory=list)   # certificate, hallmark …
    rate_24k: float = 0.0          # shown as the basis of gold_rate

    # ── sections ──
    @property
    def gold_line(self) -> Line:
        detail = ""
        if self.rate_24k:
            detail = f"24KT {money(self.rate_24k)}/g × {purity_factor(self.karat):.3f}"
        return Line(f"Gold ({kt(self.karat)})", self.gold_weight, "g", self.gold_rate,
                    rupees(self.gold_weight * self.gold_rate), detail)

    @property
    def making_line(self) -> Line:
        return Line("Making Charges", self.gold_weight, "g", self.making_rate,
                    rupees(self.gold_weight * self.making_rate))

    @property
    def gold_lines(self) -> list[Line]:
        out = [self.gold_line]
        if self.making_rate > 0:
            out.append(self.making_line)
        return out

    @property
    def diamond_lines(self) -> list[Line]:
        return [d.line() for d in self.diamonds if d.carat > 0]

    @property
    def extra_lines(self) -> list[Line]:
        return [e for e in self.extras if e.amount]

    @property
    def sections(self) -> list[tuple[str, list[Line], str]]:
        """(title, lines, subtotal caption) — empty sections are left out."""
        out = [(f"Gold · {kt(self.karat)}", self.gold_lines,
                f"{qty(self.gold_weight)} g")]
        if self.diamond_lines:
            groups = [d for d in self.diamonds if d.carat > 0]
            # A piece count only if every group was entered by pieces —
            # otherwise "20 pcs" would quietly leave out a centre stone.
            n = sum(d.pcs for d in groups) if all(d.pcs for d in groups) else 0
            cap = f"{qty(self.diamond_carat)} ct" + (f" · {n} pcs" if n else "")
            out.append(("Diamonds", self.diamond_lines, cap))
        if self.extra_lines:
            out.append(("Other", self.extra_lines, ""))
        return out

    @property
    def lines(self) -> list[Line]:
        return self.gold_lines + self.diamond_lines + self.extra_lines

    # ── totals ──
    @property
    def gold_total(self) -> int:
        return sum(l.amount for l in self.gold_lines)

    @property
    def diamond_total(self) -> int:
        return sum(l.amount for l in self.diamond_lines)

    @property
    def diamond_carat(self) -> float:
        return round_to(sum(d.carat for d in self.diamonds if d.carat > 0), 4)

    @property
    def total(self) -> int:
        return sum(l.amount for l in self.lines)

    @property
    def title(self) -> str:
        return f"{kt(self.karat)} Gold"


def build_options(base_karat: str, gold_weight: float, rate_24k: float,
                  making_rate: float, diamonds: list[Diamond],
                  compare: list[str] | None = None,
                  weight_overrides: dict | None = None) -> list[Option]:
    """
    The quoted option first, then the same design in each comparison karat,
    in KARATS order. `weight_overrides` maps a karat to a gold weight typed over
    the converted one (e.g. a known 14K weight from a previous casting).
    """
    weight_overrides = weight_overrides or {}

    def make(k, w):
        return Option(k, float(w), rate_for(rate_24k, k), making_rate,
                      list(diamonds), rate_24k=rate_24k)

    opts = [make(base_karat, gold_weight)]
    for k in KARAT_KEYS:
        if k in (compare or []) and k != base_karat:
            opts.append(make(k, weight_overrides.get(k) or
                             convert_weight(gold_weight, base_karat, k)))
    return opts


def comparison_rows(options: list[Option]) -> list[dict]:
    """
    One row per karat for the comparison table, in KARATS order, each with its
    difference from the quoted (first) option.
    """
    base = options[0]
    rows = []
    for o in sorted(options, key=lambda o: KARAT_KEYS.index(o.karat)):
        rows.append({
            "karat": o.karat, "is_base": o is base,
            "weight": o.gold_weight, "weight_diff": round_to(o.gold_weight - base.gold_weight, 3),
            "rate": o.gold_rate, "gold_making": o.gold_total,
            "diamonds": o.diamond_total, "total": o.total,
            "diff": o.total - base.total,
        })
    return rows


# ── Order-document bridge ─────────────────────────────────────────────────────
# Estimates/orders saved here use the same field names as the full estimation
# builder, so Orders, Production, Finance and the old PDFs all read them.

def option_to_doc_fields(opt: Option, gst_rate: float = 0.0) -> dict:
    net = opt.total
    gst = rupees(net * gst_rate)
    rows = [{
        "label": d.label, "shape": "", "quality": "", "sieve": "",
        "pcs": d.pcs, "wt_per_pc": round_to(d.per_stone, 4) if d.pcs else d.carat,
        "tcw": d.carat, "price_per_ct": d.rate, "value": d.line().amount,
        "cost_per_ct": 0.0, "cost_value": 0.0,
    } for d in opt.diamonds if d.carat > 0]
    return {
        "gold_purity": KARATS[opt.karat]["purity_label"],
        "gold_weight": opt.gold_weight,
        "gold_rate_24k": opt.rate_24k,
        "gold_price_gram": opt.gold_rate,
        "gold_value": opt.gold_line.amount,
        "diamond_rows": rows,
        "total_diamond_value": opt.diamond_total,
        "total_tcw": opt.diamond_carat,
        "total_pcs": sum(d.pcs for d in opt.diamonds if d.carat > 0),
        "making_per_gram": opt.making_rate,
        "making_value": opt.making_line.amount if opt.making_rate > 0 else 0,
        "net_amount": net,
        "gst_amount": gst,
        "gross_amount": net + gst,
    }


def option_from_doc(doc: dict) -> Option:
    """
    Rebuild the chosen option from any estimate/order document — including
    ones made in the full builder (certificate and hallmark become extra lines).
    """
    karat = karat_from_purity_label(str(doc.get("gold_purity", ""))) or "18K"
    diamonds = []
    for r in doc.get("diamond_rows") or []:
        tcw = float(r.get("tcw") or 0)
        if tcw <= 0:
            continue
        label = str(r.get("label") or "Diamonds")
        bits = [b for b in (r.get("shape"), r.get("quality")) if b]
        if bits and str(doc.get("source")) != "quick":
            label = f"{label} ({', '.join(map(str, bits))})"
        diamonds.append(Diamond(label, tcw, float(r.get("price_per_ct") or 0),
                                int(r.get("pcs") or 0)))
    extras = []
    cert = float(doc.get("cert_cost") or 0)
    if cert:
        ct = str(doc.get("cert_type") or "")
        extras.append(Line(f"Certificate{f' ({ct})' if ct and ct != 'None' else ''}",
                           amount=rupees(cert)))
    hm = float(doc.get("hallmark_value") or 0)
    if hm:
        extras.append(Line("Hallmarking", amount=rupees(hm)))
    rate = float(doc.get("gold_price_gram") or 0)
    r24 = float(doc.get("gold_rate_24k") or 0)
    if not r24 and rate:
        # Older docs stored only the karat rate; recover the 24K basis.
        r24 = float(rupees(rate / purity_factor(karat)))
        if rate_for(r24, karat) != rate:
            r24 = 0.0            # not an exact round trip — don't print a basis
    return Option(karat, float(doc.get("gold_weight") or 0), rate,
                  float(doc.get("making_per_gram") or 0), diamonds, extras, r24)


# ── Several items in one estimate ─────────────────────────────────────────────
# An estimate (and the order/bill it becomes) can hold several pieces — a ring
# and matching studs, say. Each is an "item": its own name, gold, diamonds,
# karat comparison and photo; the gold rate (24KT) is shared by all of them.
#
# Stored on the estimate/order doc as `items`:
#   {"name", "line", "quick": <form snapshot>, "options": [<doc fields + karat,
#    title, total>], "chosen": <index into options>, "has_photo", "huid"}
# Docs from before items existed are read as one item (see items_from_doc).

DIAMOND_MODES = ["Total weight", "Per stone"]


def diamonds_from_snapshot(rows: list[dict]) -> list[Diamond]:
    out = []
    for r in rows:
        label = (r.get("label") or "").strip() or "Diamonds"
        if r.get("mode") == DIAMOND_MODES[1]:
            out.append(diamond_from_pieces(label, int(r.get("pcs") or 0),
                                           float(r.get("each") or 0), float(r.get("rate") or 0)))
        else:
            out.append(Diamond(label, float(r.get("carat") or 0), float(r.get("rate") or 0)))
    return out


def options_from_snapshot(snap: dict, rate_24k: float) -> list[Option]:
    compare = snap.get("compare", []) if snap.get("show_compare", True) else []
    return build_options(snap["karat"], float(snap.get("weight") or 0), rate_24k,
                         float(snap.get("making") or 0),
                         diamonds_from_snapshot(snap.get("diamonds", [])),
                         compare=compare, weight_overrides=snap.get("overrides") or {})


def photo_key(order_id: str, index: int) -> str:
    """Item 1's photo keeps the plain id (older estimates had only one)."""
    return order_id if index == 0 else f"{order_id}#{index}"


def items_from_doc(doc: dict) -> list[dict]:
    """
    [{"name", "line", "option": Option, "options": [Option…], "chosen", "huid"}]
    for any estimate/order doc — multi-item, single quick estimate, or one
    made in the full builder.
    """
    stored = doc.get("items")
    if not stored:
        opts = [option_from_doc({**o, "source": doc.get("source")})
                for o in doc.get("options") or []] or [option_from_doc(doc)]
        chosen = 0
        return [{"name": doc.get("item_desc", ""), "line": doc.get("item_line", ""),
                 "option": option_from_doc(doc), "options": opts, "chosen": chosen,
                 "huid": doc.get("huid", "")}]
    out = []
    for it in stored:
        opts = [option_from_doc({**o, "source": "quick"}) for o in it.get("options") or []]
        ch = int(it.get("chosen") or 0)
        out.append({"name": it.get("name", ""), "line": it.get("line", ""),
                    "option": opts[ch] if opts else option_from_doc({}),
                    "options": opts, "chosen": ch, "huid": it.get("huid", "")})
    return out


def combined_fields(item_options: list[Option], gst_rate: float = 0.0) -> dict:
    """
    Order-level money fields for several items (what Dashboard, Orders and
    Finance read). The per-piece fields (gold weight, purity…) on the doc
    are item 1's; the money is the sum of every item.
    """
    if not item_options:
        return {}
    first = option_to_doc_fields(item_options[0], gst_rate)
    net = sum(o.total for o in item_options)
    gst = rupees(net * gst_rate)
    first.update(
        net_amount=net, gst_amount=gst, gross_amount=net + gst,
        total_diamond_value=sum(o.diamond_total for o in item_options),
        total_tcw=round_to(sum(o.diamond_carat for o in item_options), 4),
        making_value=sum(o.making_line.amount if o.making_rate > 0 else 0 for o in item_options),
        gold_value=sum(o.gold_line.amount for o in item_options),
    )
    return first


# ── Copy-ready WhatsApp text ──────────────────────────────────────────────────
def _sections_text(opt: Option) -> list[str]:
    out = []
    for title, lines, cap in opt.sections:
        out += [f"*{title.upper()}*"]
        for l in lines:
            out.append(l.label + (f" ({l.detail})" if l.detail and l.unit == "ct" else ""))
            out.append(f"{l.working} = {money(l.amount)}" if l.working else money(l.amount))
        sub = sum(l.amount for l in lines)
        name = title.split(" ·")[0]
        out.append(f"_{name} total{f' ({cap})' if cap else ''}: {money(sub)}_")
        out.append("")
    return out


def comparison_text(options: list[Option]) -> list[str]:
    out = ["*SAME DESIGN IN OTHER KARATS*"]
    for r in comparison_rows(options):
        mark = "  ← quoted" if r["is_base"] else f"  ({signed_money(r['diff'])})"
        out.append(f"{kt(r['karat'])} · {qty(r['weight'], 2)} g · {money(r['total'])}{mark}")
    out.append("_Diamonds stay the same; gold weight and rate change with karat._")
    return out


def _item_title(i: int, n: int, name: str) -> str:
    name = name.strip() or "Your piece"
    return f"*{i}. {name}*" if n > 1 else f"*{name}*"


def estimate_message(*, business: str, estimate_id: str, when, customer: str,
                     items: list[tuple[str, list[Option]]], note: str = "",
                     gst_rate: float = 0.0, footer: list[str] | None = None) -> str:
    """items: [(name, options)] — options[0] is the quoted karat."""
    n = len(items)
    out = [f"*{business}*", f"Estimate {estimate_id} · {nice_date(when)}"]
    if customer.strip():
        out.append(f"For {customer.strip()}")
    for i, (name, options) in enumerate(items, 1):
        base = options[0]
        out += ["", _item_title(i, n, name), ""]
        out += _sections_text(base)
        out.append(f"*{'ITEM ' + str(i) + ' ' if n > 1 else ''}TOTAL: {money(base.total)}*")
        if len(options) > 1:
            out += [""] + comparison_text(options)
    if n > 1:
        out += ["", "*SUMMARY*"]
        for i, (name, options) in enumerate(items, 1):
            out.append(f"{i}. {name.strip() or 'Item'} ({kt(options[0].karat)}) — "
                       f"{money(options[0].total)}")
        out.append(f"*COMBINED TOTAL: {money(sum(o[0].total for _, o in items))}*")
    out.append("")
    if gst_rate:
        out.append(f"GST {gst_rate * 100:g}% extra.")
    r24 = items[0][1][0].rate_24k if items else 0
    out.append((f"_Gold rate 24KT {money(r24)}/g" if r24 else "_Gold rate") +
               f" as on {nice_date(when)}. Final amount is on the actual weight "
               f"after the piece is made._")
    if note.strip():
        out += ["", note.strip()]
    if footer:
        out += [""] + [f for f in footer if f]
    return "\n".join(out).strip()


def bill_message(*, business: str, bill_no: str, when, order_id: str,
                 customer: str, items: list[tuple[str, Option, str]], gst_amount: int,
                 payments: list[dict], footer: list[str] | None = None) -> str:
    """items: [(name, chosen option, huid)]."""
    n = len(items)
    net = sum(o.total for _, o, _ in items)
    total = net + gst_amount
    paid = sum(int(p["amount"]) for p in payments)
    out = [f"*{business}*", f"Bill {bill_no} · {nice_date(when)}",
           f"Order {order_id}" + (f" · {customer.strip()}" if customer.strip() else "")]
    for i, (name, opt, huid) in enumerate(items, 1):
        out += ["", _item_title(i, n, name)]
        if huid.strip():
            out.append(f"HUID: {huid.strip()}")
        out.append("")
        out += _sections_text(opt)
        if n > 1:
            out.append(f"*ITEM {i} TOTAL: {money(opt.total)}*")
    if n > 1:
        out += ["", "*SUMMARY*"]
        for i, (name, opt, _) in enumerate(items, 1):
            out.append(f"{i}. {name.strip() or 'Item'} — {money(opt.total)}")
    if gst_amount:
        out.append(f"Subtotal {money(net)}")
        out.append(f"GST {money(gst_amount)}")
    out.append(f"*{'COMBINED ' if n > 1 else ''}TOTAL: {money(total)}*")
    if payments:            # nothing about payments until something is received
        out.append("")
        for p in payments:
            mode = f", {p['mode']}" if p.get("mode") else ""
            out.append(f"Paid {money(p['amount'])} ({nice_date(p['date'])}{mode})")
        out.append("")
        out.append(f"*Balance due: {money(total - paid)}*" if total - paid > 0
                   else "*Fully paid — thank you!*")
    if footer:
        out += [""] + [f for f in footer if f]
    return "\n".join(out).strip()


def whatsapp_link(text: str, phone: str = "") -> str:
    """wa.me link that opens WhatsApp with the message typed in."""
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits          # Indian mobile typed without the code
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    return f"https://wa.me/{digits}?text={quote(text)}"


# ── Financial year (bill numbers run April–March) ─────────────────────────────
def financial_year(d: date | None = None) -> str:
    d = d or date.today()
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"
