"""Read and normalize the inventory design catalogue from Google Sheets."""
from __future__ import annotations

from datetime import datetime

import gspread
import streamlit as st
from google.oauth2.service_account import Credentials

from config.settings import DESIGN_CATALOG_SHEET_ID


_CATEGORY_FIXES = {
    "bracele": "Bracelet",
    "neckalce": "Necklace",
}


def _text(value) -> str:
    return str(value or "").strip()


def _number(value, default=0.0) -> float:
    try:
        return float(str(value).replace(",", "").strip() or default)
    except (TypeError, ValueError):
        return float(default)


def _purity(value: str) -> str:
    raw = _text(value).upper().replace("KT", "K")
    return raw if raw in {"10K", "14K", "18K", "22K", "24K"} else raw


def _category(value: str) -> str:
    raw = _text(value)
    return _CATEGORY_FIXES.get(raw.lower(), raw.title())


@st.cache_resource
def _client():
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"],
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    return gspread.authorize(creds)


@st.cache_data(ttl=600)
def load_design_catalog(sheet_id: str = DESIGN_CATALOG_SHEET_ID) -> list[dict]:
    """Return normalized design rows; never mutates the source sheet."""
    sheet = _client().open_by_key(sheet_id)
    worksheet = sheet.worksheet("Designs") if "Designs" in [w.title for w in sheet.worksheets()] else sheet.sheet1
    records = worksheet.get_all_records(expected_headers=[])
    designs = []
    seen = set()

    for row_number, row in enumerate(records, start=2):
        sku = _text(row.get("SKU ID"))
        if not sku or sku in seen:
            continue
        seen.add(sku)
        design = {
            "sku_id": sku,
            "revision": int(_number(row.get("Revision"), 1)),
            "design_status": _text(row.get("Design Status")) or "DRAFT",
            "category": _category(row.get("Category")),
            "sub_category": _text(row.get("Sub-Category")),
            "design_name": _text(row.get("Design Name")),
            "default_purity": _purity(row.get("Purity")),
            "default_gold_color": _text(row.get("Gold Colour")) or "Yellow Gold",
            "source_link": _text(row.get("Link") or row.get("Source Link")),
            "reference_image_url": _text(row.get("Reference Image URL")),
            "approx_gold_weight": _number(row.get("Alloy Weight (g)")),
            "fine_gold_weight": _number(row.get("24K Gold Equivalent (g)")),
            "weight_tolerance": _number(row.get("Weight Tolerance (+/- g)")),
            "target_qty": max(1, int(_number(row.get("Target Qty"), 1))),
            "target_price": _number(row.get("Target Price (₹)")),
            "diamond_details": _text(row.get("Diamond Details")),
            "inventory_priority": _text(row.get("Inventory Priority")) or "Planned",
            "size_dimensions": _text(row.get("Size / Dimensions")),
            "finish": _text(row.get("Finish")),
            "setting_type": _text(row.get("Setting Type")),
            "karigar_instructions": _text(row.get("Karigar Instructions")),
            "sheet_row": row_number,
            "synced_at": datetime.now(),
            "raw_sheet_values": dict(row),
        }
        required = {
            "design_name": design["design_name"],
            "approx_gold_weight": design["approx_gold_weight"],
            "reference_image_url": design["reference_image_url"],
            "diamond_details": design["diamond_details"],
        }
        design["missing_fields"] = [name for name, value in required.items() if not value]
        design["is_production_ready"] = not design["missing_fields"]
        designs.append(design)

    return designs
