"""
app_pages/bills.py

🧾 Bills & Advances — the life of an estimate after it's sent.

  Estimate (EST-26-0012)
     │  customer says yes → pick the karat they chose for each item,
     │  record any advance
     ▼
  Order   (same id: EST-26-0012 — so it's always traceable to the quote)
     │  record further payments, correct final weights after making, HUIDs
     ▼
  Bill    (INV/26-27/0001 — numbered once, in sequence per financial year)
          PDF: one page per item, plus a summary page with the combined
          total when there is more than one. Payments and the balance appear
          only once something has been received.

Payments are ordinary Customer Ledger rows (party_type "customer",
direction "in", order_ref = the order id), so Finance sees them too.
"""
from datetime import date

import streamlit as st

from config.settings import GST_RATE
from services.database import (
    assign_bill_no, convert_estimate_to_order, delete_transaction, get_estimate_photo,
    get_all_estimates, get_all_orders, get_order, get_order_payments,
    init_production_pipeline, save_transaction, update_estimate, update_order,
)
from services.quick_estimate import (
    KARAT_KEYS, Diamond, Option, bill_message, combined_fields, financial_year,
    items_from_doc, kt, money, option_to_doc_fields, photo_key, purity_factor,
    rate_for, rupees, whatsapp_link,
)
from services.quick_pdf import bill_pdf
from app_pages.quick_estimate import business_profile, file_name, option_card, summary_card

MODES = ["UPI", "Cash", "Bank Transfer", "Card", "Cheque"]
B = "bl_"


def _label(d: dict) -> str:
    kind = "Estimate" if d.get("status") == "Estimate" else "Order"
    n = len(d.get("items") or []) or 1
    bits = [d.get("order_id", "?"), d.get("customer") or "—",
            (d.get("item_desc") or "")[:28] + (f" ({n} items)" if n > 1 else ""),
            money(float(d.get("gross_amount") or 0)), kind]
    return " · ".join(b for b in bits if b)


def _payments(oid: str) -> list[dict]:
    return [{"id": p["_id"], "date": p.get("date", ""), "mode": p.get("mode", ""),
             "amount": rupees(float(p.get("cash_amount") or 0)), "notes": p.get("notes", "")}
            for p in get_order_payments(oid)]


def _record_payment(oid, customer, amount, when, mode, note):
    save_transaction(dict(
        party_name=customer, party_type="customer", date=str(when), mode=mode,
        direction="in", cash_amount=round(float(amount), 2), gold_grams=0.0, gold_rate=0.0,
        order_ref=oid, notes=note or "Advance",
    ))


def _option_entry(o: Option) -> dict:
    return {"karat": o.karat, "title": o.title, "total": o.total,
            **option_to_doc_fields(o, GST_RATE)}


def _save_items(doc: dict, items: list[dict], extra: dict | None = None, *, estimate: bool):
    """
    Write chosen options / edited figures back. Multi-item docs keep them in
    `items`; older single-item docs keep them in the top-level fields.
    """
    oid = doc["order_id"]
    chosen = [it["option"] for it in items]
    if doc.get("items"):
        stored = [dict(s) for s in doc["items"]]
        for s, it in zip(stored, items):
            s["chosen"] = it["chosen"]
            s["huid"] = it.get("huid", s.get("huid", ""))
            opts = list(s.get("options") or [])
            if opts:
                opts[it["chosen"]] = _option_entry(it["option"])
            else:
                opts = [_option_entry(it["option"])]
            s["options"] = opts
        fields = {**combined_fields(chosen, GST_RATE), "items": stored}
    else:
        fields = option_to_doc_fields(chosen[0], GST_RATE)
        # keep a full-builder doc's diamond-row details (shape, quality, cost …)
        rows = [dict(r) for r in doc.get("diamond_rows") or []]
        priced = [r for r in rows if float(r.get("tcw") or 0) > 0]
        if priced and len(priced) == len(chosen[0].diamonds):
            for row, d in zip(priced, chosen[0].diamonds):
                row.update(tcw=d.carat, price_per_ct=d.rate, value=d.line().amount,
                           wt_per_pc=d.carat / max(int(row.get("pcs") or 1), 1))
            fields["diamond_rows"] = rows
            fields["total_pcs"] = doc.get("total_pcs", len(rows))
        fields["net_amount"] = chosen[0].total
        fields["gst_amount"] = rupees(chosen[0].total * GST_RATE)
        fields["gross_amount"] = fields["net_amount"] + fields["gst_amount"]
        fields["huid"] = items[0].get("huid", doc.get("huid", ""))
    fields.update(extra or {})
    (update_estimate if estimate else update_order)(oid, fields)


# ── Estimate → Order ──────────────────────────────────────────────────────────
def _confirm_estimate(doc: dict):
    oid = doc["order_id"]
    items = items_from_doc(doc)
    st.markdown('<div class="gold-header">✅ Confirm as order</div>', unsafe_allow_html=True)

    for i, it in enumerate(items):
        opts = it["options"]
        if len(opts) > 1:
            pick = st.radio(
                f"{it['name'] or 'Item'} — customer chose" if len(items) > 1 else "Customer chose",
                range(len(opts)), key=f"{B}opt_{oid}_{i}",
                format_func=lambda j, o=opts: f"{o[j].title} — {money(o[j].total)}")
            it["chosen"], it["option"] = pick, opts[pick]
    if len(items) > 1:
        st.caption(f"Combined total: **{money(sum(it['option'].total for it in items))}**")

    customer = st.text_input("Customer name", value=doc.get("customer", ""), key=f"{B}cust_{oid}")
    phone = st.text_input("Phone", value=doc.get("phone", ""), key=f"{B}ph_{oid}")
    due = st.date_input("Delivery date", value=None, key=f"{B}due_{oid}",
                        help="Optional — can be set later on the Orders page.")
    st.markdown("**Advance received (optional)**")
    a1, a2 = st.columns(2)
    adv = a1.number_input("Amount ₹", min_value=0.0, step=1000.0, format="%.0f", key=f"{B}adv_{oid}")
    mode = a2.selectbox("Mode", MODES, key=f"{B}advm_{oid}")

    if st.button("✅ Confirm order", type="primary", use_container_width=True, key=f"{B}conf_{oid}"):
        if not customer.strip():
            st.error("Enter the customer's name — payments are filed under it.")
            return
        chosen_titles = " + ".join(it["option"].title for it in items)
        _save_items(doc, items, {"customer": customer.strip(), "phone": phone.strip(),
                                 "chosen_option": chosen_titles}, estimate=True)
        convert_estimate_to_order(oid, due_date=due)
        init_production_pipeline(oid)
        if adv > 0:
            _record_payment(oid, customer.strip(), adv, date.today(), mode, "Advance")
        st.session_state["bill_open"] = oid
        st.success(f"{oid} is now an order." + (f" Advance {money(adv)} recorded." if adv else ""))
        st.rerun()

    st.markdown("")
    if st.button("✏️ Edit this estimate", use_container_width=True, key=f"{B}edit_{oid}"):
        st.session_state["qe_load_request"] = doc
        st.session_state["nav_request"] = "✨ Quick Estimate"
        st.rerun()


# ── Order: final figures ──────────────────────────────────────────────────────
def _final_figures(doc: dict, items: list[dict]):
    oid = doc["order_id"]
    with st.expander("⚖️ Final weights & rates (after making)"):
        st.caption("Change these if the finished piece weighs differently. The bill uses them.")
        i = 0
        if len(items) > 1:
            i = st.selectbox("Item", range(len(items)), key=f"{B}fi_{oid}",
                             format_func=lambda j: f"{j + 1}. {items[j]['name'] or 'Item'}")
        opt = items[i]["option"]
        kp = f"{B}f_{oid}_{i}_"
        c1, c2 = st.columns(2)
        k = c1.selectbox("Karat", KARAT_KEYS, index=KARAT_KEYS.index(opt.karat),
                         key=kp + "k", format_func=kt)
        w = c2.number_input("Gold weight (g)", value=float(opt.gold_weight), min_value=0.0,
                            step=0.01, format="%.3f", key=kp + "w")
        c3, c4 = st.columns(2)
        r24 = c3.number_input("24KT rate ₹/g", value=float(opt.rate_24k or
                              rupees(opt.gold_rate / purity_factor(opt.karat))),
                              min_value=0.0, step=10.0, format="%.0f", key=kp + "r")
        m = c4.number_input("Making ₹/g", value=float(opt.making_rate), min_value=0.0,
                            step=50.0, format="%.0f", key=kp + "m")
        st.caption(f"{kt(k)} rate = {money(r24)} × {purity_factor(k):.3f} = "
                   f"{money(rate_for(r24, k))}/g")
        dias = []
        for j, d in enumerate(opt.diamonds):
            d1, d2 = st.columns(2)
            ct = d1.number_input(f"{d.label} — carat", value=float(d.carat), min_value=0.0,
                                 step=0.01, format="%.3f", key=kp + f"c{j}")
            rt = d2.number_input(f"{d.label} — ₹/ct", value=float(d.rate), min_value=0.0,
                                 step=500.0, format="%.0f", key=kp + f"d{j}")
            dias.append(Diamond(d.label, ct, rt, d.pcs))
        new = Option(k, w, rate_for(r24, k), m, dias, opt.extras, r24)
        st.caption(f"New total: **{money(new.total)}** (was {money(opt.total)})")
        if st.button("💾 Save final figures", use_container_width=True, key=kp + "save"):
            items[i]["option"] = new
            _save_items(doc, items, estimate=False)
            st.success("Saved.")
            st.rerun()


# ── Order: payments + bill ────────────────────────────────────────────────────
def _order(doc: dict):
    oid = doc["order_id"]
    items = items_from_doc(doc)
    net = sum(it["option"].total for it in items)
    gst = rupees(net * GST_RATE)
    total = net + gst
    pays = _payments(oid)
    paid = sum(p["amount"] for p in pays)

    m1, m2, m3 = st.columns(3)
    m1.metric("Total", money(total))
    m2.metric("Received", money(paid))
    m3.metric("Balance", money(total - paid))
    if doc.get("chosen_option"):
        st.caption(f"Customer chose: {doc['chosen_option']}")

    _final_figures(doc, items)

    st.markdown('<div class="gold-header">💰 Payments</div>', unsafe_allow_html=True)
    for p in pays:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown(f"**{money(p['amount'])}** · {p['date']} · {p['mode']}"
                    + (f" · {p['notes']}" if p["notes"] else ""))
        if c2.button("✕", key=f"{B}pdel_{p['id']}", help="Delete this payment"):
            delete_transaction(p["id"])
            st.rerun()
    if not pays:
        st.caption("No payments yet — the bill won't show a payments section until there is one.")

    with st.form(f"{B}payform_{oid}", clear_on_submit=True, border=True):
        p1, p2 = st.columns(2)
        amt = p1.number_input("Amount ₹", min_value=0.0, step=1000.0, format="%.0f")
        mode = p2.selectbox("Mode", MODES)
        p3, p4 = st.columns(2)
        when = p3.date_input("Date", value=date.today())
        note = p4.text_input("Note", placeholder="Advance / Balance")
        if st.form_submit_button("➕ Add payment", use_container_width=True):
            if amt <= 0:
                st.error("Enter an amount.")
            else:
                _record_payment(oid, doc.get("customer") or "Customer", amt, when, mode, note)
                st.rerun()

    st.markdown('<div class="gold-header">🧾 Bill</div>', unsafe_allow_html=True)
    huids = []
    for i, it in enumerate(items):
        label = ("HUID (from the BIS hallmark — printed on the bill)" if len(items) == 1
                 else f"HUID — {i + 1}. {it['name'] or 'Item'}")
        huids.append(st.text_input(label, value=it.get("huid", ""), key=f"{B}huid_{oid}_{i}",
                                   placeholder="e.g. AB12CD").strip().upper())
    sig = repr((net, gst, huids, [(p["amount"], p["date"]) for p in pays]))
    if st.button("🧾 Generate bill PDF & WhatsApp message", type="primary",
                 use_container_width=True, key=f"{B}gen_{oid}"):
        if huids != [it.get("huid", "") for it in items]:
            for it, h in zip(items, huids):
                it["huid"] = h
            _save_items(doc, items, estimate=False)
        biz = business_profile()
        bill_no = assign_bill_no(oid, financial_year())
        fresh = get_order(oid) or doc
        when = fresh.get("bill_date") or str(date.today())
        st.session_state[f"{B}res_{oid}"] = {
            "sig": sig,
            "pdf": bill_pdf(
                brand=biz, bill_no=bill_no, when=when, order_id=oid,
                customer=doc.get("customer", ""), phone=doc.get("phone", ""),
                items=[{"name": it["name"], "line": it["line"], "option": it["option"],
                        "huid": h, "photo": get_estimate_photo(photo_key(oid, i))}
                       for i, (it, h) in enumerate(zip(items, huids))],
                gst_amount=gst, payments=pays),
            "msg": bill_message(
                business=biz["name"], bill_no=bill_no, when=when, order_id=oid,
                customer=doc.get("customer", ""),
                items=[(it["name"], it["option"], h) for it, h in zip(items, huids)],
                gst_amount=gst, payments=pays, footer=biz["message_footer"]),
            "bill_no": bill_no,
            "file": file_name("Bill", bill_no, doc.get("customer", "")),
        }
    res = st.session_state.get(f"{B}res_{oid}")
    if res and res["sig"] == sig:
        st.success(f"Bill **{res['bill_no']}** ready.")
        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Download bill PDF", res["pdf"], file_name=res["file"],
                           mime="application/pdf", use_container_width=True, key=f"{B}dl_{oid}")
        d2.link_button("💬 Open in WhatsApp", whatsapp_link(res["msg"], doc.get("phone", "")),
                       use_container_width=True)
        st.code(res["msg"], language=None, wrap_lines=True)
    elif res:
        st.info("Payments, HUIDs or figures changed — generate the bill again.")


# ── Page ──────────────────────────────────────────────────────────────────────
def render():
    st.markdown("# 🧾 Bills & Advances")
    docs = get_all_estimates() + get_all_orders()
    if not docs:
        st.info("No estimates yet — make one in ✨ Quick Estimate.")
        return

    show = st.radio("Show", ["All", "Estimates", "Orders"], horizontal=True,
                    label_visibility="collapsed", key=f"{B}filter")
    if show == "Estimates":
        docs = [d for d in docs if d.get("status") == "Estimate"]
    elif show == "Orders":
        docs = [d for d in docs if d.get("status") != "Estimate"]
    if not docs:
        st.caption("Nothing here.")
        return

    ids = [d["order_id"] for d in docs]
    want = st.session_state.pop("bill_open", None)
    if want in ids:
        st.session_state[f"{B}pick"] = want
    if st.session_state.get(f"{B}pick") not in ids:
        st.session_state[f"{B}pick"] = ids[0]
    by_id = {d["order_id"]: d for d in docs}
    oid = st.selectbox("Estimate / order (type a name or number to search)", ids,
                       key=f"{B}pick", format_func=lambda i: _label(by_id[i]))
    doc = by_id[oid]

    with st.container(border=True):
        st.markdown(f"**{doc.get('item_desc') or 'Item'}**  \n"
                    f"{doc.get('customer') or '—'} · {doc.get('phone') or 'no phone'} · "
                    f"{doc.get('status')}")
    with st.expander("Show the estimate", expanded=False):
        items = items_from_doc(doc)
        for i, it in enumerate(items, 1):
            option_card(it["option"], f"{i}. {it['name']}" if len(items) > 1 else "")
        if len(items) > 1:
            summary_card([(it["name"], it["option"]) for it in items])

    if doc.get("status") == "Estimate":
        _confirm_estimate(doc)
    else:
        _order(doc)
