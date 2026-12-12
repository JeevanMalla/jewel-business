"""
app_pages/quick_estimate.py

✨ Quick Estimate — built for the phone.

An estimate holds one or more ITEMS (a ring and matching studs, say). Shared
by all items: customer, WhatsApp number, today's 24KT gold rate, the note.
Each item has, in the order its page prints:
  name + optional line + optional photo
  🥇 Gold      karat, weight, making (₹1,500/g by default)
  💎 Diamonds  each group by total weight or pieces × weight per stone,
               always with ₹ per carat; totals for carat and value
  📊 Compare   the same design in other karats

One button saves the estimate (EST-26-0001 …) and gives back a branded PDF —
one page per item, plus a summary page with the combined total when there is
more than one — a copy-ready WhatsApp message, and an "Open in WhatsApp" button.

How the item switcher works: the form's widgets always show the CURRENT item.
The other items wait in st.session_state["qe_items"] as snapshots (plain
dicts). Switching saves the form into its snapshot and loads the other one —
before any item widget is drawn, the only moment Streamlit allows that.

All arithmetic lives in services/quick_estimate.py — nothing is computed here.
"""
import hashlib
import io
import re
from datetime import date

import streamlit as st

from config.settings import BRAND_DEFAULTS, GST_RATE, MESSAGE_FOOTER
from services.database import (
    delete_estimate_photo, get_estimate_photo, get_setting, next_estimate_id,
    prune_estimate_photos, save_estimate_photo, upsert_estimate,
)
from services.quick_estimate import (
    DEFAULT_COMPARE, DEFAULT_MAKING_PER_GRAM, DIAMOND_MODES, KARAT_KEYS, PROVISIONAL_KARATS,
    Diamond, combined_fields, comparison_rows, convert_weight, diamond_from_pieces,
    estimate_message, items_from_doc, kt, money, option_to_doc_fields,
    options_from_snapshot, photo_key, purity_factor, qty, rupees, signed_money, weight_ratio,
    whatsapp_link,
)
from services.quick_pdf import estimate_pdf

P = "qe_"   # every key on this page starts with this
MODES = DIAMOND_MODES


# ── Shared with the Bills page ────────────────────────────────────────────────
def business_profile() -> dict:
    """Header/footer details for the PDFs: Settings page values over defaults."""
    d = BRAND_DEFAULTS
    name = get_setting("business_contact_name", "") or d["contact_name"]
    phone = get_setting("business_phone", "") or d["phone"]
    insta = get_setting("business_instagram", "") or d["instagram"]
    places = get_setting("business_locations", "") or d["locations"]
    # Printed as the link itself (people type it from paper); tappable in the PDF.
    shown = insta.split("://", 1)[-1].removeprefix("www.").rstrip("/")
    digits = "".join(ch for ch in phone if ch.isdigit())
    return {
        **d,
        "name": f"{d['wordmark']} {d['descriptor']}",      # WhatsApp heading
        "gstin": get_setting("business_gstin", ""),
        "message_footer": MESSAGE_FOOTER + ([f"Instagram: {insta}"] if insta else []),
        "contacts": [("instagram", shown, insta if insta.startswith("http") else None),
                     ("person", name, None),
                     ("phone", phone, f"tel:+{digits}" if digits else None),
                     ("pin", places, None)],
    }


def prepare_photo(data: bytes) -> bytes:
    """Upright, RGB, at most 1200 px, JPEG — a phone photo shrinks to ~150 KB."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((1200, 1200))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def file_name(kind: str, ref: str, customer: str) -> str:
    """'OUVRA Estimate EST-26-0012 Priya.pdf' — only characters that save safely."""
    safe = lambda s: "".join(ch for ch in s if ch.isalnum() or ch in " -_").strip()
    bits = ["OUVRA", kind, ref.replace("/", "-"), safe(customer)]
    return " ".join(b for b in bits if b) + ".pdf"


def option_card(opt, heading: str = ""):
    """The estimate as it will print: Gold section, Diamonds section, total."""
    html = '<div class="qe-card">' + (f'<div class="qe-head">{heading}</div>' if heading else "")
    for title, lines, cap in opt.sections:
        html += f'<div class="qe-sect">{title}</div>'
        for l in lines:
            sub = " · ".join(x for x in (l.detail if l.unit == "ct" else "", l.working) if x)
            html += (f'<div class="qe-row"><span>{l.label}<small>{sub}</small></span>'
                     f'<b>{money(l.amount)}</b></div>')
        name = title.split(" ·")[0]
        html += (f'<div class="qe-sub"><span>{name} total'
                 f'{f" <small>{cap}</small>" if cap else ""}</span>'
                 f'<b>{money(sum(l.amount for l in lines))}</b></div>')
    html += f'<div class="qe-total"><span>Total</span><b>{money(opt.total)}</b></div></div>'
    st.markdown(html, unsafe_allow_html=True)


def comparison_card(options):
    base = options[0]
    rows = "".join(
        f'<tr class="{"qe-base" if r["is_base"] else ""}"><td>{kt(r["karat"])}</td>'
        f'<td>{qty(r["weight"], 2)} g</td><td>{money(r["rate"])}</td>'
        f'<td><b>{money(r["total"])}</b></td>'
        f'<td>{"quoted" if r["is_base"] else signed_money(r["diff"])}</td></tr>'
        for r in comparison_rows(options))
    st.markdown(
        f'<div class="qe-card"><table class="qe-cmp"><thead><tr><th>Karat</th>'
        f'<th>Gold wt</th><th>Rate/g</th><th>Total</th><th>vs {kt(base.karat)}</th></tr>'
        f'</thead><tbody>{rows}</tbody></table>'
        f'<div class="qe-note">Diamonds {money(base.diamond_total)} in every row — '
        f'only gold weight, rate and making change.</div></div>',
        unsafe_allow_html=True)


def summary_card(rows: list[tuple[str, object]], heading="All items"):
    """rows: [(name, Option)] — one line each and the combined total."""
    body = "".join(
        f'<div class="qe-row"><span>{i}. {name or "Item"}'
        f'<small>{kt(o.karat)} · {qty(o.gold_weight)} g'
        f'{f" · {qty(o.diamond_carat)} ct" if o.diamond_carat else ""}</small></span>'
        f'<b>{money(o.total)}</b></div>' for i, (name, o) in enumerate(rows, 1))
    total = sum(o.total for _, o in rows)
    st.markdown(f'<div class="qe-card"><div class="qe-head">{heading}</div>{body}'
                f'<div class="qe-total"><span>Combined total</span><b>{money(total)}</b>'
                f'</div></div>', unsafe_allow_html=True)


# ── Item snapshots ────────────────────────────────────────────────────────────
_ROW_KEY = re.compile(rf"^{P}d[lmcper]_\d+$")
_ITEM_KEYS = ["item", "line", "karat", "weight", "making", "compare", "show_cmp", "photo",
              "photo_fid", "basis", "prev_karat", "rows", "next_row"]


def _new_item(diamond_base: float, karat: str = "18K") -> dict:
    return {"name": "", "line": "", "karat": karat, "weight": 0.0,
            "making": DEFAULT_MAKING_PER_GRAM, "compare": list(DEFAULT_COMPARE),
            "show_compare": True, "cw": {}, "photo": None,
            "diamonds": [
                {"label": "Centre Diamond", "mode": MODES[0], "carat": 0.0, "pcs": 1,
                 "each": 0.0, "rate": float(diamond_base)},
                {"label": "Side Diamonds", "mode": MODES[1], "carat": 0.0, "pcs": 0,
                 "each": 0.0, "rate": float(diamond_base)}]}


def _snapshot() -> dict:
    """The current item, as the form shows it, as a plain dict."""
    ss = st.session_state
    rows = []
    for i in ss[P + "rows"]:
        mode = ss[f"{P}dm_{i}"]
        pcs, each = int(ss[f"{P}dp_{i}"]), float(ss[f"{P}de_{i}"])
        carat = (round(pcs * each, 4) if mode == MODES[1] else float(ss[f"{P}dc_{i}"]))
        rows.append({"label": ss[f"{P}dl_{i}"], "mode": mode, "carat": carat, "pcs": pcs,
                     "each": each, "rate": float(ss[f"{P}dr_{i}"])})
    karat, weight = ss[P + "karat"], float(ss[P + "weight"])
    cw = {k[len(P) + 3:]: float(v) for k, v in ss.items() if k.startswith(P + "cw_")}
    overrides = {k: w for k, w in cw.items()
                 if k in ss[P + "compare"] and k in KARAT_KEYS
                 and abs(w - convert_weight(weight, karat, k)) > 1e-9}
    return {"name": ss[P + "item"], "line": ss[P + "line"], "karat": karat, "weight": weight,
            "making": float(ss[P + "making"]), "compare": list(ss[P + "compare"]),
            "show_compare": bool(ss[P + "show_cmp"]), "cw": cw, "overrides": overrides,
            "photo": ss.get(P + "photo"), "diamonds": rows}


def _apply(item: dict):
    """Load a snapshot into the form. Call only before the item widgets are drawn."""
    ss = st.session_state
    for k in [k for k in ss if _ROW_KEY.match(k) or k.startswith(P + "cw_")]:
        del ss[k]
    for k in _ITEM_KEYS:
        ss.pop(P + k, None)
    ss[P + "item"] = item.get("name", "")
    ss[P + "line"] = item.get("line", "")
    ss[P + "karat"] = item.get("karat", "18K")
    ss[P + "weight"] = float(item.get("weight") or 0)
    ss[P + "making"] = float(item.get("making", DEFAULT_MAKING_PER_GRAM))
    ss[P + "compare"] = list(item.get("compare", []))
    ss[P + "show_cmp"] = bool(item.get("show_compare", True))
    ss[P + "basis"] = (ss[P + "karat"], ss[P + "weight"])
    ss[P + "prev_karat"] = ss[P + "karat"]
    for k, w in (item.get("cw") or item.get("overrides") or {}).items():
        ss[f"{P}cw_{k}"] = float(w)
    if item.get("photo"):
        ss[P + "photo"] = item["photo"]
    rows = item.get("diamonds") or []
    ss[P + "rows"] = list(range(len(rows)))
    ss[P + "next_row"] = len(rows)
    for i, r in enumerate(rows):
        _row_defaults(i, r.get("label", "Diamonds"), float(r.get("rate") or 0),
                      float(r.get("carat") or 0), r.get("mode", MODES[0]),
                      int(r.get("pcs") if r.get("pcs") is not None else 1),
                      float(r.get("each") or 0))
    # a different item → a fresh file uploader
    ss["qeup_nonce"] = ss.get("qeup_nonce", 0) + 1


def _row_defaults(i: int, label: str, rate: float, carat: float = 0.0,
                  mode: str = MODES[0], pcs: int = 1, each: float = 0.0):
    ss = st.session_state
    ss.setdefault(f"{P}dl_{i}", label)
    ss.setdefault(f"{P}dm_{i}", mode)
    ss.setdefault(f"{P}dc_{i}", float(carat))
    ss.setdefault(f"{P}dp_{i}", int(pcs))
    ss.setdefault(f"{P}de_{i}", float(each))
    ss.setdefault(f"{P}dr_{i}", float(rate))


def _reset():
    for k in [k for k in st.session_state if k.startswith(P)]:
        del st.session_state[k]
    # The file uploader can't be cleared directly; a new key gives a fresh one.
    st.session_state["qeup_nonce"] = st.session_state.get("qeup_nonce", 0) + 1


def _defaults(gold_base: float, diamond_base: float):
    ss = st.session_state
    ss.setdefault(P + "customer", "")
    ss.setdefault(P + "phone", "")
    ss.setdefault(P + "rate24", float(rupees(gold_base)))
    ss.setdefault(P + "note", "")
    if P + "items" not in ss:
        first = _new_item(diamond_base)
        ss[P + "items"] = [first]
        ss[P + "cur"] = 0
        ss[P + "pick"] = 0
        _apply(first)


def _snapshot_from_saved(doc: dict, i: int, stored: dict | None) -> dict:
    """A form snapshot for item i of a saved estimate (any vintage)."""
    oid = doc.get("order_id", "")
    q = (stored or {}).get("quick") or (doc.get("quick") if i == 0 else {}) or {}
    it = items_from_doc(doc)[i]
    base = it["options"][0] if it["options"] else it["option"]
    snap = {
        "name": it["name"], "line": it["line"],
        "karat": q.get("karat") or base.karat,
        "weight": float(q.get("weight", base.gold_weight) or 0),
        "making": float(q.get("making", base.making_rate) or 0),
        "compare": list(q.get("compare", [o.karat for o in it["options"][1:]])),
        "show_compare": bool(q.get("show_compare", len(it["options"]) > 1)),
        "cw": dict(q.get("cw") or {}),
        "overrides": dict(q.get("overrides") or {}),
        "photo": get_estimate_photo(photo_key(oid, i)),
        "diamonds": q.get("diamonds") or [
            {"label": d.label, "mode": MODES[1] if d.pcs else MODES[0], "carat": d.carat,
             "pcs": d.pcs or 1, "each": d.per_stone, "rate": d.rate} for d in base.diamonds],
    }
    for k, w in list(snap["overrides"].items()):     # older docs stored {"weight": …}
        if isinstance(w, dict):
            snap["overrides"][k] = float(w.get("weight") or 0)
    return snap


def _load(doc: dict):
    """Put a saved estimate back into the form (from Bills → Edit estimate)."""
    _reset()
    ss = st.session_state
    q = doc.get("quick") or {}
    stored = doc.get("items") or [None]
    items = [_snapshot_from_saved(doc, i, s) for i, s in enumerate(stored)]
    first = items_from_doc(doc)[0]["option"]
    ss[P + "id"] = doc.get("order_id")
    ss[P + "customer"] = doc.get("customer", "")
    ss[P + "phone"] = doc.get("phone", "")
    ss[P + "rate24"] = float(q.get("rate_24k") or first.rate_24k or
                             rupees(first.gold_rate / purity_factor(first.karat)))
    ss[P + "note"] = q.get("note", doc.get("notes", ""))
    ss[P + "items"] = items
    ss[P + "cur"] = 0
    ss[P + "pick"] = 0
    _apply(items[0])


# ── Sections (they always show the CURRENT item) ──────────────────────────────
def _item_switcher(diamond_base: float):
    """Item tabs + add/remove. Runs before any item widget is drawn."""
    ss = st.session_state
    items, cur = ss[P + "items"], ss[P + "cur"]

    req = ss.pop(P + "apply_req", None)          # from Add / Remove last run
    if req is not None:
        _apply(items[req])
        ss[P + "cur"] = ss[P + "pick"] = cur = req
    elif ss.get(P + "pick", cur) != cur:         # the radio was tapped
        items[cur] = _snapshot()
        cur = ss[P + "pick"]
        _apply(items[cur])
        ss[P + "cur"] = cur

    n = len(items)
    if ss.get(P + "pick") not in range(n):
        ss[P + "pick"] = cur

    names = [(ss.get(P + "item", "") if i == cur else items[i].get("name", "")).strip()
             for i in range(n)]
    labels = [f"{i + 1}. {nm[:22] or 'New item'}" for i, nm in enumerate(names)]
    if n > 1:
        st.radio("Choose item", list(range(n)), key=P + "pick", format_func=labels.__getitem__,
                 horizontal=True, label_visibility="collapsed")
    a, b = st.columns(2)
    if a.button("➕ Add another item", use_container_width=True):
        items[cur] = _snapshot()
        items.append(_new_item(diamond_base, ss[P + "karat"]))
        ss[P + "apply_req"] = len(items) - 1
        st.rerun()
    if n > 1 and b.button(f"Remove item {cur + 1}", key=f"{P}del_item",
                          use_container_width=True):
        items.pop(cur)
        ss[P + "apply_req"] = max(0, cur - 1)
        st.rerun()


def _photo_section():
    ss = st.session_state
    with st.expander("📷 Item photo (optional)", expanded=bool(ss.get(P + "photo"))):
        if ss.get(P + "photo"):
            a, b = st.columns([1, 2], vertical_alignment="center")
            a.image(ss[P + "photo"], width=140)
            b.caption("This photo goes on this item's page of the estimate and the bill.")
            if b.button("Remove", key=f"{P}del_photo"):
                del ss[P + "photo"]
                ss["qeup_nonce"] = ss.get("qeup_nonce", 0) + 1
                st.rerun()
        up = st.file_uploader("Take or choose a photo", type=["jpg", "jpeg", "png", "webp"],
                              key=f"qeup_{ss.get('qeup_nonce', 0)}",
                              label_visibility="collapsed" if ss.get(P + "photo") else "visible")
        if up is not None and ss.get(P + "photo_fid") != up.file_id:
            try:
                ss[P + "photo"] = prepare_photo(up.getvalue())
                ss[P + "photo_fid"] = up.file_id
                st.rerun()
            except Exception:
                st.error("Couldn't read that image — try a JPG or PNG.")


def _gold_section():
    ss = st.session_state
    st.markdown('<div class="gold-header">🥇 Gold</div>', unsafe_allow_html=True)
    k1, k2 = st.columns(2)
    k1.selectbox("Karat", KARAT_KEYS, key=P + "karat", format_func=kt)
    k2.number_input("Gold weight (g)", key=P + "weight", min_value=0.0, step=0.01, format="%.3f")
    st.number_input("Making ₹/g", key=P + "making", min_value=0.0, step=50.0, format="%.0f")
    karat = ss[P + "karat"]
    st.caption(f"{kt(karat)} rate = {money(ss[P + 'rate24'])} × {purity_factor(karat):.3f} = "
               f"**{money(rupees(ss[P + 'rate24'] * purity_factor(karat)))}/g**"
               + ("  ·  ⚠️ 9KT figures are provisional" if karat in PROVISIONAL_KARATS else ""))


def _diamond_section(diamond_base: float) -> list[Diamond]:
    ss = st.session_state
    st.markdown('<div class="gold-header">💎 Diamonds</div>', unsafe_allow_html=True)
    out = []
    for i in list(ss[P + "rows"]):
        with st.container(border=True):
            st.text_input("Diamond", key=f"{P}dl_{i}", placeholder="e.g. Centre Diamond")
            st.radio("Enter as", MODES, key=f"{P}dm_{i}", horizontal=True,
                     label_visibility="collapsed")
            label = ss[f"{P}dl_{i}"].strip() or "Diamonds"
            if ss[f"{P}dm_{i}"] == MODES[0]:
                a, b = st.columns(2)
                a.number_input("Total carat", key=f"{P}dc_{i}", min_value=0.0, step=0.01,
                               format="%.3f")
                b.number_input("₹ per carat", key=f"{P}dr_{i}", min_value=0.0, step=500.0,
                               format="%.0f")
                d = Diamond(label, float(ss[f"{P}dc_{i}"]), float(ss[f"{P}dr_{i}"]))
            else:
                a, b = st.columns(2)
                a.number_input("Pieces", key=f"{P}dp_{i}", min_value=0, step=1)
                b.number_input("Carat per stone", key=f"{P}de_{i}", min_value=0.0, step=0.005,
                               format="%.3f")
                st.number_input("₹ per carat", key=f"{P}dr_{i}", min_value=0.0, step=500.0,
                                format="%.0f")
                d = diamond_from_pieces(label, int(ss[f"{P}dp_{i}"]),
                                        float(ss[f"{P}de_{i}"]), float(ss[f"{P}dr_{i}"]))
            if d.carat:
                pre = f"{d.detail} = " if d.pcs else ""
                st.caption(f"{pre}{qty(d.carat)} ct × {money(d.rate)} = **{money(d.line().amount)}**")
            if st.button("Remove", key=f"{P}del_{i}", help="Remove this diamond"):
                ss[P + "rows"].remove(i)
                st.rerun()
        out.append(d)
    if st.button("➕ Add diamond", use_container_width=True):
        n = ss[P + "next_row"]
        ss[P + "next_row"] = n + 1
        _row_defaults(n, "Diamonds", diamond_base)
        ss[P + "rows"].append(n)
        st.rerun()
    priced = [d for d in out if d.carat > 0]
    if priced:
        st.markdown(f"**Total diamonds: {qty(sum(d.carat for d in priced))} ct · "
                    f"{money(sum(d.line().amount for d in priced))}**")
    return out


def _compare_section(karat: str, weight: float):
    """Which karats to compare, and any weight typed over the converted one."""
    ss = st.session_state
    st.markdown('<div class="gold-header">📊 Compare karats</div>', unsafe_allow_html=True)
    st.toggle("Add a comparison table for this item", key=P + "show_cmp")
    if not ss[P + "show_cmp"]:
        return
    others = [k for k in KARAT_KEYS if k != karat]
    # Quoting 14KT instead of 18KT swaps them: 18KT moves into the comparison.
    prev = ss.get(P + "prev_karat")
    cmp_now = list(ss[P + "compare"])
    if prev and prev != karat and karat in cmp_now and prev not in cmp_now:
        cmp_now.append(prev)
    ss[P + "prev_karat"] = karat
    ss[P + "compare"] = [k for k in KARAT_KEYS if k in cmp_now and k in others]
    st.multiselect("Karats to compare", others, key=P + "compare", format_func=kt,
                   placeholder="e.g. 14KT, 10KT")
    basis = (karat, weight)
    changed = ss.get(P + "basis") != basis
    ss[P + "basis"] = basis
    chosen = [k for k in ss[P + "compare"] if k != karat]
    if chosen:
        with st.expander("⚖️ Adjust comparison gold weights (optional)"):
            st.caption(f"Worked out from {qty(weight)} g of {kt(karat)} — "
                       f"type over any you know better.")
            for k in chosen:
                auto = convert_weight(weight, karat, k)
                if changed or f"{P}cw_{k}" not in ss:
                    ss[f"{P}cw_{k}"] = auto
                st.number_input(f"{kt(k)} gold weight (g)  ·  ×{weight_ratio(karat, k):.2f}",
                                key=f"{P}cw_{k}", min_value=0.0, step=0.01, format="%.3f")


# ── Page ──────────────────────────────────────────────────────────────────────
def render(gold_base: float, diamond_base: float):
    ss = st.session_state
    if ss.get("qe_load_request"):
        _load(ss.pop("qe_load_request"))
    _defaults(gold_base, diamond_base)

    head, new = st.columns([3, 1], vertical_alignment="bottom")
    head.markdown("# ✨ Quick Estimate")
    if new.button("New", use_container_width=True, help="Clear the form for a new estimate"):
        _reset()
        st.rerun()
    if ss.get(P + "id"):
        st.caption(f"Editing **{ss[P + 'id']}** — generating again updates the same estimate.")

    # Shared by every item
    c1, c2 = st.columns(2)
    c1.text_input("Customer name", key=P + "customer", placeholder="Priya Reddy")
    c2.text_input("WhatsApp number", key=P + "phone", placeholder="98765 43210")
    st.number_input("Today's 24KT gold rate ₹/g", key=P + "rate24", min_value=0.0, step=10.0,
                    format="%.0f", help="Each karat's rate is worked out from it, for every item.")

    # The current item
    _item_switcher(diamond_base)
    items, cur = ss[P + "items"], ss[P + "cur"]
    n = len(items)
    st.markdown(f'<div class="qe-itemhead">Item {cur + 1} of {n}</div>' if n > 1 else "",
                unsafe_allow_html=True)
    st.text_input("Item", key=P + "item", placeholder="Halo Ring (1 Carat Centre Diamond)")
    st.text_input("Line under the item (optional)", key=P + "line",
                  placeholder="A timeless symbol of love, crafted to last forever.")
    _photo_section()
    _gold_section()
    _diamond_section(diamond_base)
    _compare_section(ss[P + "karat"], float(ss[P + "weight"]))

    with st.expander("📝 Note on the estimate (optional)"):
        st.text_area("Note", key=P + "note", label_visibility="collapsed",
                     placeholder="e.g. IGI certificate included. Delivery in 3 weeks.")

    # Every item, with the current one as the form shows it right now
    items[cur] = _snapshot()
    rate24 = float(ss[P + "rate24"])
    all_opts = [options_from_snapshot(it, rate24) for it in items]

    # Preview — exactly what the PDF and message will say
    st.markdown('<div class="gold-header">👀 Estimate</div>', unsafe_allow_html=True)
    option_card(all_opts[cur][0], f"Item {cur + 1} · {items[cur]['name'] or 'New item'}"
                if n > 1 else "")
    if len(all_opts[cur]) > 1:
        comparison_card(all_opts[cur])
    if n > 1:
        summary_card([(it["name"], o[0]) for it, o in zip(items, all_opts)])

    signature = repr((ss[P + "customer"], ss[P + "phone"], ss[P + "note"], rate24,
                      [{**it, "photo": hashlib.md5(it["photo"]).hexdigest() if it.get("photo")
                        else ""} for it in items]))
    problems = []
    for i, (it, o) in enumerate(zip(items, all_opts), 1):
        tag = f"item {i} " if n > 1 else ""
        if not it["name"].strip():
            problems.append(f"{tag}name")
        if o[0].gold_weight <= 0:
            problems.append(f"{tag}gold weight")
    if rate24 <= 0:
        problems.append("24KT gold rate")

    if st.button("📄 Generate PDF & WhatsApp message", type="primary",
                 use_container_width=True, disabled=bool(problems)):
        biz = business_profile()
        est_id = ss.get(P + "id") or next_estimate_id()
        today = date.today()
        names = [it["name"].strip() for it in items]
        stored = [{
            "name": it["name"].strip(), "line": it["line"].strip(),
            "quick": {k: v for k, v in it.items() if k not in ("photo", "name", "line")},
            "options": [{"karat": o.karat, "title": o.title, "total": o.total,
                         **option_to_doc_fields(o, GST_RATE)} for o in opts],
            "chosen": 0, "has_photo": bool(it.get("photo")),
        } for it, opts in zip(items, all_opts)]
        doc = {
            "order_id": est_id, "source": "quick",
            "customer": ss[P + "customer"].strip(), "phone": ss[P + "phone"].strip(),
            "item_desc": " + ".join(names), "item_type": "Other",
            "item_line": items[0]["line"].strip(),
            "order_date": str(today), "notes": ss[P + "note"].strip(),
            **combined_fields([o[0] for o in all_opts], GST_RATE),
            "options": stored[0]["options"] if n == 1 else [],
            "items": stored,
            "quick": {"rate_24k": rate24, "note": ss[P + "note"]},
        }
        upsert_estimate(doc)
        keep = []
        for i, it in enumerate(items):
            key = photo_key(est_id, i)
            if it.get("photo"):
                save_estimate_photo(key, it["photo"])
                keep.append(key)
            else:
                delete_estimate_photo(key)
        prune_estimate_photos(est_id, keep)
        ss[P + "id"] = est_id
        ss[P + "result"] = {
            "sig": signature, "id": est_id,
            "pdf": estimate_pdf(brand=biz, estimate_id=est_id, when=today,
                                customer=doc["customer"], phone=doc["phone"],
                                items=[{"name": it["name"], "line": it["line"], "options": o,
                                        "photo": it.get("photo")}
                                       for it, o in zip(items, all_opts)],
                                note=doc["notes"], gst_rate=GST_RATE),
            "msg": estimate_message(business=biz["name"], estimate_id=est_id, when=today,
                                    customer=doc["customer"],
                                    items=[(it["name"], o) for it, o in zip(items, all_opts)],
                                    note=doc["notes"], gst_rate=GST_RATE,
                                    footer=biz["message_footer"]),
            "file": file_name("Estimate", est_id, doc["customer"]),
        }
    elif problems:
        st.caption("To generate, fill in: " + ", ".join(problems) + ".")

    res = ss.get(P + "result")
    if res and res["sig"] == signature:
        total = sum(o[0].total for o in all_opts)
        st.success(f"Saved as **{res['id']}** · "
                   + (f"{n} items · combined total {money(total)}" if n > 1 else
                      f"total {money(total)}"))
        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Download PDF", res["pdf"], file_name=res["file"],
                           mime="application/pdf", use_container_width=True)
        d2.link_button("💬 Open in WhatsApp", whatsapp_link(res["msg"], ss[P + "phone"]),
                       use_container_width=True)
        st.caption("Message — tap the copy icon at the top-right of the box:")
        st.code(res["msg"], language=None, wrap_lines=True)
        st.caption("When the customer confirms or pays an advance, open **🧾 Bills**.")
    elif res:
        st.info("You changed the details — press Generate again to update "
                f"{res['id']}, its PDF and the message.")
