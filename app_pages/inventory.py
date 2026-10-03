"""Design catalogue, inventory production, finished stock, and sales."""
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from config.settings import GOLD_PURITY
from services.cloudinary import upload_image
from services.database import (
    create_finished_inventory_item,
    create_inventory_production_order,
    get_all_designs,
    get_all_inventory_production_orders,
    get_all_vendors,
    get_inventory_items,
    get_inventory_sales,
    get_setting,
    get_stages_for_orders,
    init_production_pipeline,
    record_inventory_sale,
    sync_design_catalog,
    update_inventory_production_order,
)
from services.design_catalog import load_design_catalog
from services.pdf_generator import generate_karigar_pdf


def _logo_bytes():
    path = Path(__file__).resolve().parents[1] / "image.png"
    return path.read_bytes() if path.exists() else None


def _design_label(design):
    name = design.get("design_name") or design.get("sub_category") or design.get("category") or "Design"
    return f"{design.get('sku_id', '—')} · {name}"


def _render_catalogue():
    c1, c2 = st.columns([1, 4])
    with c1:
        if st.button("🔄 Sync Google Sheet", use_container_width=True):
            st.cache_data.clear()
            rows = load_design_catalog()
            count = sync_design_catalog(rows)
            st.success(f"Synced {count} designs.")
            st.rerun()
    with c2:
        st.caption("The Sheet remains your design master. Sync copies normalized rows into the app; it never edits the Sheet.")

    designs = get_all_designs()
    if not designs:
        st.info("No designs synced yet. Use Sync Google Sheet to import your catalogue.")
        return
    rows = [{
        "SKU": d.get("sku_id", ""),
        "Category": d.get("category", ""),
        "Sub-category": d.get("sub_category", ""),
        "Purity": d.get("default_purity", ""),
        "Priority": d.get("inventory_priority", ""),
        "Ready": "Yes" if d.get("is_production_ready") else "Needs details",
        "Missing": ", ".join(d.get("missing_fields", [])),
        "Source": d.get("source_link", ""),
    } for d in designs]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def _render_new_job(designs):
    if not designs:
        st.info("Sync at least one design before placing an inventory production order.")
        return

    st.caption("One production job creates one physical piece. Quantity is fixed at 1 for accurate piece-level stock and sales tracking.")
    design_map = {_design_label(d): d for d in designs}
    with st.form("inventory_job_form", clear_on_submit=True):
        selected_label = st.selectbox("Design SKU", list(design_map))
        selected = design_map[selected_label]
        a, b, c = st.columns(3)
        with a:
            st.number_input("Quantity", min_value=1, max_value=1, value=1, disabled=True)
            item_type = st.text_input("Item type", value=selected.get("sub_category") or selected.get("category", ""))
            purity_options = list(GOLD_PURITY)
            default_purity = selected.get("default_purity", "")
            purity_index = next((i for i, x in enumerate(purity_options) if x.lower().startswith(default_purity.lower().replace("t", ""))), 2)
            gold_purity = st.selectbox("Gold purity", purity_options, index=purity_index)
        with b:
            gold_color = st.selectbox("Gold colour", ["Yellow Gold", "White Gold", "Rose Gold"])
            approx_weight = st.number_input(
                "Approx. gold weight (g)", min_value=0.0,
                value=float(selected.get("approx_gold_weight", 0) or 0), step=0.1,
            )
            tolerance = st.text_input("Weight tolerance", value=selected.get("weight_tolerance", "±5%") or "±5%")
        with c:
            due_date = st.date_input("Required by", value=date.today() + timedelta(days=30))
            vendors = [v.get("name", "") for v in get_all_vendors() if v.get("name")]
            vendor = st.selectbox("Karigar / vendor", [""] + vendors)
            reference = st.file_uploader("Item reference image", type=["jpg", "jpeg", "png", "webp"])

        item_desc = st.text_area(
            "Item description / size / finish",
            value=" · ".join(filter(None, [selected.get("design_name"), selected.get("size_dimensions"), selected.get("finish")])),
        )
        diamond_details = st.text_area("Diamond details", value=selected.get("diamond_details", ""))
        instructions = st.text_area("Karigar instructions", value=selected.get("karigar_instructions", ""))
        submitted = st.form_submit_button("Create Inventory Production Order", use_container_width=True)

    if submitted:
        job = {
            "design_sku": selected.get("sku_id", ""),
            "production_label": f"Inventory · {selected.get('sku_id', '')}",
            "item_type": item_type,
            "item_desc": item_desc,
            "gold_purity": gold_purity,
            "gold_color": gold_color,
            "gold_weight": approx_weight,
            "weight_tolerance": tolerance,
            "due_date": str(due_date),
            "vendor": vendor,
            "diamond_details": diamond_details,
            "diamond_rows": [],
            "notes": instructions,
            "source_link": selected.get("source_link", ""),
            "target_price": float(selected.get("target_price", 0) or 0),
        }
        production_id = create_inventory_production_order(job)
        if reference:
            try:
                result = upload_image(reference.getvalue(), f"{production_id}_reference")
                update_inventory_production_order(production_id, {"item_image": result["secure_url"]})
            except Exception as exc:
                st.warning(f"Order created, but the reference image could not be uploaded: {exc}")
        init_production_pipeline(production_id)
        st.success(f"Created {production_id}. It is now visible on the Production board.")


def _render_jobs():
    designs = get_all_designs()
    with st.expander("➕ Place inventory production order", expanded=not get_all_inventory_production_orders()):
        _render_new_job(designs)

    jobs = get_all_inventory_production_orders()
    if not jobs:
        return
    stages = get_stages_for_orders([j["production_order_id"] for j in jobs])
    business_name = get_setting("business_name", "OVURA FINE JEWELLERY")
    for job in jobs:
        pid = job["production_order_id"]
        job_stages = stages.get(pid, [])
        current = next((s for s in job_stages if s.get("status") != "COMPLETED"), None)
        stage_name = current.get("stage_name") if current else "Production complete"
        with st.expander(f"{pid} · {job.get('design_sku', '')} · {stage_name}"):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Quantity", 1)
            c2.metric("Purity", job.get("gold_purity", "—"))
            c3.metric("Approx. weight", f"{float(job.get('gold_weight', 0) or 0):.3f} g")
            c4.metric("Status", job.get("status", ""))
            st.write(job.get("item_desc", ""))
            x1, x2 = st.columns(2)
            with x1:
                pdf = generate_karigar_pdf(job, business_name, _logo_bytes())
                st.download_button("Download Karigar PDF", pdf, f"{pid}_karigar.pdf", "application/pdf", key=f"pdf_{pid}")
            with x2:
                if st.button("Open Production", key=f"production_{pid}", use_container_width=True):
                    st.session_state["production_open_order"] = pid
                    st.session_state["nav_request"] = "🏭 Production"
                    st.rerun()


def _render_stock_sales():
    jobs = get_all_inventory_production_orders()
    stages = get_stages_for_orders([j["production_order_id"] for j in jobs])
    completed = [
        j for j in jobs
        if stages.get(j["production_order_id"])
        and all(s.get("status") == "COMPLETED" for s in stages[j["production_order_id"]])
        and not j.get("finished_inventory_id")
    ]
    if completed:
        st.markdown("### Receive completed pieces into stock")
        for job in completed:
            pid = job["production_order_id"]
            with st.form(f"receive_{pid}"):
                st.markdown(f"**{pid} · {job.get('design_sku', '')}**")
                a, b, c, d = st.columns(4)
                actual = a.number_input("Actual gold weight (g)", min_value=0.001, value=max(float(job.get("gold_weight", 0) or 0), 0.001), step=0.1, key=f"actual_{pid}")
                cost = b.number_input("Total production cost (₹)", min_value=0.0, value=0.0, step=1000.0, key=f"cost_{pid}")
                price = c.number_input("Selling price (₹)", min_value=0.0, value=float(job.get("target_price", 0) or 0), step=1000.0, key=f"sell_{pid}")
                if d.form_submit_button("Create Finished Item", use_container_width=True):
                    iid = create_finished_inventory_item(pid, actual, cost, price)
                    st.success(f"Created {iid} and added it to stock.")
                    st.rerun()

    items = get_inventory_items()
    sales = get_inventory_sales()
    in_stock = [i for i in items if i.get("status") == "IN_STOCK"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("In stock", len(in_stock))
    m2.metric("Sold", len([i for i in items if i.get("status") == "SOLD"]))
    m3.metric("Sales value", f"₹{sum(float(s.get('sale_amount', 0) or 0) for s in sales):,.0f}")
    m4.metric("Gross profit", f"₹{sum(float(s.get('gross_profit', 0) or 0) for s in sales):,.0f}")

    if items:
        st.dataframe(pd.DataFrame([{
            "Inventory ID": i.get("inventory_id", ""), "SKU": i.get("design_sku", ""),
            "Item": i.get("item_type", ""), "Weight (g)": i.get("actual_gold_weight", 0),
            "Cost (₹)": i.get("total_cost", 0), "Price (₹)": i.get("selling_price", 0),
            "Status": i.get("status", ""),
        } for i in items]), use_container_width=True, hide_index=True)

    if in_stock:
        st.markdown("### Record a sale")
        stock_map = {f"{i['inventory_id']} · {i.get('design_sku', '')}": i for i in in_stock}
        with st.form("inventory_sale"):
            label = st.selectbox("Finished item", list(stock_map))
            item = stock_map[label]
            a, b = st.columns(2)
            customer = a.text_input("Customer name")
            phone = b.text_input("Customer phone")
            c, d = st.columns(2)
            amount = c.number_input("Sale amount (₹)", min_value=0.0, value=float(item.get("selling_price", 0) or 0), step=1000.0)
            sold_on = d.date_input("Sale date", value=date.today())
            if st.form_submit_button("Mark Sold", use_container_width=True):
                record_inventory_sale(item["inventory_id"], customer, phone, amount, sold_on)
                st.success(f"Sale recorded for {item['inventory_id']}.")
                st.rerun()

    if sales:
        with st.expander("Sales history"):
            st.dataframe(pd.DataFrame([{
                "Date": s.get("sale_date", ""), "Inventory ID": s.get("inventory_id", ""),
                "SKU": s.get("design_sku", ""), "Customer": s.get("customer_name", ""),
                "Revenue (₹)": s.get("sale_amount", 0), "Cost (₹)": s.get("cost_amount", 0),
                "Gross profit (₹)": s.get("gross_profit", 0),
            } for s in sales]), use_container_width=True, hide_index=True)


def render():
    st.markdown("# 💍 Inventory")
    st.caption("Design catalogue → production order → finished piece → sale")
    catalogue, jobs, stock = st.tabs(["Design Catalogue", "Production Orders", "Stock & Sales"])
    with catalogue:
        _render_catalogue()
    with jobs:
        _render_jobs()
    with stock:
        _render_stock_sales()
