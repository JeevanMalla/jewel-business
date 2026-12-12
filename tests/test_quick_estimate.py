"""
Run:  python -m pytest tests -q
The studio's own sample quotes are locked here, line for line.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.quick_estimate import (  # noqa: E402
    Diamond, build_options, comparison_rows, convert_weight, diamond_from_pieces,
    estimate_message, financial_year, inr, option_from_doc, option_to_doc_fields,
    qty, rate_for, whatsapp_link,
)


def test_24k_rate_gives_the_studio_karat_rates():
    assert rate_for(13900, "18K") == 10564
    assert rate_for(13000, "18K") == 9880
    assert rate_for(13000, "14K") == 7735


def test_halo_ring_example():
    [o] = build_options("18K", 3, 13900, 1500, [
        Diamond("Centre Diamond", 1, 17000), Diamond("Side Diamonds", 0.40, 13000)])
    assert [(l.label, l.amount) for l in o.lines] == [
        ("Gold (18KT)", 31692), ("Making Charges", 4500),
        ("Centre Diamond", 17000), ("Side Diamonds", 5200)]
    assert o.gold_total == 36192 and o.diamond_total == 22200
    assert o.diamond_carat == 1.4
    assert o.total == 58392


def test_18k_vs_14k_example():
    a, b = build_options("18K", 2.5, 13000, 1500, [Diamond("Diamond", 0.49, 15000)],
                         compare=["14K"])
    assert a.total == 35800
    assert b.gold_rate == 7735
    assert b.gold_weight == 2.13            # 2.5 × 0.85 = 2.125 -> 2.13
    # With the 2.1 g the studio used, the sheet's figures reappear
    _, b2 = build_options("18K", 2.5, 13000, 1500, [Diamond("Diamond", 0.49, 15000)],
                          compare=["14K"], weight_overrides={"14K": 2.1})
    assert b2.gold_line.amount == 16244     # 16,243.5 rounded half-up
    assert b2.making_line.amount == 3150
    assert b2.total == 26744


def test_comparison_table():
    opts = build_options("18K", 2.5, 13000, 1500, [Diamond("Diamond", 0.49, 15000)],
                         compare=["14K", "10K", "22K"])
    rows = comparison_rows(opts)
    assert [r["karat"] for r in rows] == ["22K", "18K", "14K", "10K"]
    base = next(r for r in rows if r["is_base"])
    assert base["diff"] == 0 and base["total"] == 35800
    assert all(r["diamonds"] == 7350 for r in rows)
    r10 = rows[-1]
    assert r10["weight"] == 1.9 and r10["rate"] == 5590
    assert r10["diff"] == r10["total"] - 35800 < 0


def test_diamond_by_pieces():
    d = diamond_from_pieces("Side Diamonds", 20, 0.02, 13000)
    assert d.carat == 0.4 and d.line().amount == 5200
    assert d.detail == "20 pcs × 0.02 ct"


def test_weight_ratios_are_the_spec_sheet_ones():
    assert convert_weight(10, "18K", "14K") == 8.5
    assert convert_weight(10, "18K", "10K") == 7.6


def test_formatting():
    assert inr(143512) == "1,43,512"
    assert qty(3.0) == "3" and qty(0.40) == "0.4" and qty(0.49) == "0.49"


def test_message_has_gold_then_diamonds():
    [o] = build_options("18K", 3, 13900, 1500, [
        Diamond("Centre Diamond", 1, 17000), diamond_from_pieces("Side Diamonds", 20, 0.02, 13000)])
    msg = estimate_message(business="OUVRA", estimate_id="EST-26-0001",
                           when=date(2026, 12, 3), customer="Priya",
                           items=[("Halo ring", [o])])
    assert msg.index("*GOLD · 18KT*") < msg.index("*DIAMONDS*")
    assert "Gold (18KT)\n3 g × ₹10,564 = ₹31,692" in msg
    assert "Side Diamonds (20 pcs × 0.02 ct)\n0.4 ct × ₹13,000 = ₹5,200" in msg
    assert "Diamonds total (1.4 ct): ₹22,200" in msg
    assert "*TOTAL: ₹58,392*" in msg
    assert "24KT ₹13,900/g" in msg
    assert "margin" not in msg.lower() and "cost" not in msg.lower()


def test_doc_round_trip():
    [o] = build_options("14K", 2.1, 13000, 1500, [diamond_from_pieces("Melee", 10, 0.049, 15000)])
    doc = {**option_to_doc_fields(o), "source": "quick"}
    assert doc["gross_amount"] == o.total and doc["gold_rate_24k"] == 13000
    back = option_from_doc(doc)
    assert back.total == o.total and back.karat == "14K" and back.diamonds[0].pcs == 10


def test_old_doc_recovers_24k_basis():
    doc = {"gold_purity": "18K (75.0%)", "gold_weight": 3, "gold_price_gram": 10564}
    assert option_from_doc(doc).rate_24k == 13900


def test_full_builder_doc_keeps_cert_and_hallmark():
    doc = {"gold_purity": "18K (75.0%)", "gold_weight": 2, "gold_price_gram": 10000,
           "making_per_gram": 1500, "cert_cost": 1000, "cert_type": "IGI",
           "hallmark_value": 110,
           "diamond_rows": [{"label": "Centre", "shape": "Oval", "quality": "VS EF",
                             "tcw": 1, "price_per_ct": 20000, "pcs": 1}]}
    o = option_from_doc(doc)
    assert o.total == 20000 + 20000 + 3000 + 1000 + 110
    assert o.diamond_lines[0].label == "Centre (Oval, VS EF)"


def test_whatsapp_link_and_fy():
    assert whatsapp_link("hi", "98765 43210").startswith("https://wa.me/919876543210?text=hi")
    assert financial_year(date(2026, 12, 3)) == "26-27"
    assert financial_year(date(2027, 3, 31)) == "26-27"
    assert financial_year(date(2027, 4, 1)) == "27-28"


def test_bill_message_has_huid_and_footer():
    from services.quick_estimate import bill_message
    [o] = build_options("18K", 3, 13900, 1500, [Diamond("Centre Diamond", 1, 17000)])
    msg = bill_message(business="OUVRA", bill_no="INV/26-27/0001", when=date(2026, 12, 3),
                       order_id="EST-26-0001", customer="Priya", items=[("Ring", o, "AB12CD")],
                       gst_amount=0, payments=[{"amount": 20000, "date": "2026-12-01", "mode": "UPI"}],
                       footer=["BIS hallmarked gold with HUID",
                                              "Instagram: https://www.instagram.com/ouvra_fine_jewellery/"])
    assert "HUID: AB12CD" in msg
    assert f"*Balance due: ₹{inr(o.total - 20000)}*" in msg
    assert msg.endswith("Instagram: https://www.instagram.com/ouvra_fine_jewellery/")


def test_bill_without_payments_has_no_payment_lines():
    from services.quick_estimate import bill_message
    [o] = build_options("18K", 3, 13900, 1500, [])
    msg = bill_message(business="OUVRA", bill_no="B1", when=date(2026, 12, 3), order_id="E1",
                       customer="", items=[("Band", o, "")], gst_amount=0, payments=[])
    assert "Paid" not in msg and "Balance" not in msg and "Fully paid" not in msg


def test_two_items_combined_total():
    from services.quick_estimate import (combined_fields, items_from_doc,
                                         options_from_snapshot)
    ring = {"karat": "18K", "weight": 3, "making": 1500, "compare": ["14K"],
            "diamonds": [{"label": "Centre", "mode": "Total weight", "carat": 1, "rate": 17000},
                         {"label": "Side", "mode": "Per stone", "pcs": 20, "each": 0.02,
                          "rate": 13000}]}
    studs = {"karat": "14K", "weight": 1.2, "making": 1500, "compare": [],
             "diamonds": [{"label": "Studs", "mode": "Per stone", "pcs": 2, "each": 0.5,
                           "rate": 16000}]}
    r_opts = options_from_snapshot(ring, 13900)
    s_opts = options_from_snapshot(studs, 13900)
    assert r_opts[0].total == 58392 and len(r_opts) == 2
    assert s_opts[0].diamond_total == 16000
    msg = estimate_message(business="OUVRA", estimate_id="E", when=date(2026, 12, 3),
                           customer="", items=[("Halo ring", r_opts), ("Studs", s_opts)])
    combined = r_opts[0].total + s_opts[0].total
    assert f"*COMBINED TOTAL: ₹{inr(combined)}*" in msg
    assert "*1. Halo ring*" in msg and "*2. Studs*" in msg
    f = combined_fields([r_opts[0], s_opts[0]])
    assert f["gross_amount"] == combined and f["gold_purity"] == "18K (75.0%)"
    doc = {**f, "items": [
        {"name": "Halo ring", "options": [option_to_doc_fields(o) | {"karat": o.karat}
                                          for o in r_opts], "chosen": 1},
        {"name": "Studs", "options": [option_to_doc_fields(s_opts[0])], "chosen": 0}]}
    items = items_from_doc(doc)
    assert [i["option"].karat for i in items] == ["14K", "14K"]
    assert items[0]["option"].total == r_opts[1].total


def test_legacy_single_doc_reads_as_one_item():
    from services.quick_estimate import items_from_doc
    doc = {"item_desc": "Band", "gold_purity": "18K (75.0%)", "gold_weight": 3,
           "gold_price_gram": 10564, "making_per_gram": 1500}
    [it] = items_from_doc(doc)
    assert it["name"] == "Band" and it["option"].total == 31692 + 4500
