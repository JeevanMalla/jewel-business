import streamlit as st

# ── App metadata ──────────────────────────────────────────────────────────────
PAGE_CONFIG = dict(
    page_title="Jewel Manager Pro",
    page_icon="💎",
    layout="wide",
    initial_sidebar_state="auto",   # collapsed on phones
)

# Public design-catalogue sheet. Authentication still uses the Google service
# account in Streamlit secrets; the ID itself is not a credential.
DESIGN_CATALOG_SHEET_ID = "1xPhwGCA8-P0HjEriwMrCnrzMsCHwwvyppAY3Q_eyKvs"

PRODUCTION_STAGES = [
    "Requirement Received",
    "CAD Design",
    "Customer CAD Approval",
    "STL / Wax Creation",
    "Casting",
    "Filing",
    "Stone Setting",
    "Polishing",
    "Quality Check",
    "Delivered",
]

PRODUCTION_STATUSES = ["NOT_STARTED", "IN_PROGRESS", "COMPLETED", "NEED_CHANGES"]

# Stages surfaced as Kanban columns on the Production page.
# Add more stage names here any time — the board just gets wider.
KANBAN_STAGES = ["CAD Design", "STL / Wax Creation", "Casting", "Stone Setting"]

# ── Business constants ────────────────────────────────────────────────────────
GOLD_PURITY = {
    "24K (99.9%)": 1.000,
    "22K (91.6%)": 0.916,
    "18K (75.0%)": 0.760,
    "14K (58.3%)": 0.595,
    "10k (41.7%)": 0.430,
    # PROVISIONAL — not from the studio's rate sheet. 9K is 37.5% pure; this
    # follows the same small allowance the other karats carry. Confirm it.
    "9K (37.5%)":  0.385,
}

ORDER_STATUSES = [
    "Pending",
    "In Progress",
    "Quality Check",
    "Ready for Delivery",
    "Delivered",
]

ITEM_TYPES = [
    "Bangle", "Ring", "Necklace", "Earring",
    "Bracelet", "Pendant", "Chain", "Other",
]

DIAMOND_QUALITIES = [
    "VVS EF", "VVS GH", "VS EF", "VS FG", "VS GH",
    "SI EF", "SI GH", "Custom",
]

DIAMOND_SHAPES_DEFAULT = [
    "Round", "Princess", "Oval", "Marquise",
    "Pear", "Emerald", "Cushion",
]

CERTIFICATE_TYPES = ["None", "IGI", "GIA","SGL"]
HALLMARK_TYPES    = ["HUID", "BIS", "None"]

# Single source of truth for tax. Both the on-screen totals and the PDF
# tax lines (GST, and the CGST/SGST split on invoices) are derived from
# this, so net + tax always equals gross.
# Set to 0.03 for the standard 3% on gold jewellery in India.
GST_RATE = 0.00

# ── Estimate / bill PDFs ──────────────────────────────────────────────────────
# Defaults for the footer and header. Anything filled in on the Settings page
# (business_contact_name, business_phone, business_instagram,
# business_locations) overrides these.
BRAND_DEFAULTS = {
    "wordmark": "OUVRA",
    "descriptor": "Fine Jewellery",
    # Brand book: the only sanctioned tagline; set in Montserrat Regular, gold.
    "tagline": ["For Every Moment.", "For Every You"],
    "contact_name": "Malla Jeevan Kumar",
    "phone": "+91-7702990293",
    "instagram": "https://www.instagram.com/ouvra_fine_jewellery/",
    "locations": "Hyderabad - Visakhapatnam",
}

# The three promises above the footer: (icon, line 1, line 2).
# Icons: shield, seal, diamond, heart, star, pin, person, phone, instagram.
PDF_PROMISES = [
    ("shield",  "IGI / SGL Certified",  "diamonds you can trust"),
    ("seal",    "BIS Hallmarked Gold",  "with HUID on every piece"),
    ("diamond", "Ethical Lab-Grown",    "for a brighter tomorrow"),
    ("heart",   "Fine Craftsmanship",   "in every detail"),
]

# Closing lines of the WhatsApp estimate / bill message.
MESSAGE_FOOTER = [
    "BIS hallmarked gold with HUID · IGI / SGL certified diamonds",
]

# ── Google Sheet column aliases ───────────────────────────────────────────────
# Handles slight header variations in your diamond price sheet
COL_ALIASES = {
    "sieve":  ["Seive", "Sieve", "Seive SizeMM", "Sieve Size", "SIEVE"],
    "vvs_ef": ["VVS EF (INR)", "VVS EF INR", "VVS EF", "VVSEF(INR)"],
    "vs_ef":  ["VVS VS EF", "VS EF (INR)", "VS EF INR", "VS EF", "VSEF(INR)"],
    "vs_fg":  ["VS FG (INR)", "VS FG INR", "VS FG", "VSFG(INR)"],
}

# ── Global CSS ────────────────────────────────────────────────────────────────
def apply_global_css():
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

    /* ── Sidebar ── */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
    }
    [data-testid="stSidebar"] * { color: white !important; }

    /* ── Sidebar form fields ──────────────────────────────────────────────
       The blanket `color: white` above also hits <input>, which keeps a light
       background — that is what made Gold ₹/gram and Diamond ₹/carat render
       white-on-white and unreadable.

       These fields are deliberately given an explicit WHITE background with
       DARK text rather than white text on a dark field. A dark field only
       stays readable while the sidebar gradient above also applies; if a
       Streamlit upgrade changes the sidebar markup, or the gradient is
       overridden by a theme, white-on-dark silently becomes white-on-white
       again. Dark text on an explicitly white field is readable on ANY
       background, so this cannot regress the same way.

       Selectors cover both the BaseWeb markup and the newer React Aria
       number input (data-testid="stNumberInputField"). */
    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] textarea,
    [data-testid="stSidebar"] [data-testid="stNumberInputField"],
    [data-testid="stSidebar"] [data-baseweb="base-input"],
    [data-testid="stSidebar"] [data-baseweb="input"],
    [data-testid="stSidebar"] [data-baseweb="select"] > div,
    [data-testid="stSidebar"] [data-testid="stNumberInputContainer"] {
        background-color: #ffffff !important;
        background-image: none !important;
        color: #1a1a2e !important;
        -webkit-text-fill-color: #1a1a2e !important;
        caret-color: #1a1a2e !important;
        border-radius: 8px !important;
    }
    /* One border on the outer field only, so the nested wrappers don't stack. */
    [data-testid="stSidebar"] [data-baseweb="input"],
    [data-testid="stSidebar"] [data-testid="stNumberInputContainer"],
    [data-testid="stSidebar"] [data-baseweb="select"] > div {
        border: 1px solid rgba(0,0,0,0.15) !important;
    }
    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] [data-testid="stNumberInputField"],
    [data-testid="stSidebar"] [data-baseweb="base-input"] {
        border: none !important;
    }
    [data-testid="stSidebar"] [data-baseweb="input"]:focus-within,
    [data-testid="stSidebar"] [data-testid="stNumberInputContainer"]:focus-within {
        border-color: #d4a843 !important;
        box-shadow: 0 0 0 1px #d4a843 !important;
    }
    [data-testid="stSidebar"] input::placeholder { color: #8a8a99 !important; }
    /* number_input +/- steppers sit on the same white field */
    [data-testid="stSidebar"] [data-testid="stNumberInputStepUp"],
    [data-testid="stSidebar"] [data-testid="stNumberInputStepDown"] {
        background-color: #f0f0f4 !important;
        color: #1a1a2e !important;
        border: none !important;
    }
    [data-testid="stSidebar"] [data-testid="stNumberInputStepUp"] svg,
    [data-testid="stSidebar"] [data-testid="stNumberInputStepDown"] svg {
        fill: #1a1a2e !important;
    }
    /* Sidebar buttons use the gold gradient — keep their label dark. */
    [data-testid="stSidebar"] .stButton button,
    [data-testid="stSidebar"] .stButton button * {
        color: #1a1a2e !important;
        -webkit-text-fill-color: #1a1a2e !important;
    }

    /* ── Cards ── */
    .metric-card {
        background: white;
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 2px 12px rgba(0,0,0,0.08);
        border-left: 4px solid #d4a843;
        margin-bottom: 12px;
    }
    .metric-card h3 {
        margin: 0; font-size: 12px; color: #888;
        font-weight: 500; text-transform: uppercase; letter-spacing: 0.5px;
    }
    .metric-card h2 { margin: 4px 0 0; font-size: 26px; color: #1a1a2e; font-weight: 700; }

    /* ── Section headers ── */
    .gold-header {
        background: linear-gradient(135deg, #d4a843, #f0c060);
        color: white !important;
        padding: 6px 16px; border-radius: 8px;
        font-weight: 600; display: inline-block;
        margin-bottom: 14px; font-size: 14px;
    }

    /* ── Total box ── */
    .total-box {
        background: linear-gradient(135deg, #1a1a2e, #0f3460);
        color: white; padding: 24px; border-radius: 12px;
        text-align: center; margin-top: 16px;
    }
    .total-box h1 { margin: 0; font-size: 40px; color: #d4a843 !important; }
    .total-box p  { margin: 6px 0 0; color: #aaa; font-size: 13px; }

    /* ── Image labels ── */
    .img-label {
        font-size: 11px; color: #888; text-align: center;
        margin-top: 4px; font-weight: 500;
        text-transform: uppercase; letter-spacing: 0.4px;
    }

    /* ── Buttons ── */
    .stButton button {
        background: linear-gradient(135deg, #d4a843, #f0c060) !important;
        color: #1a1a2e !important; font-weight: 600 !important;
        border: none !important; border-radius: 8px !important;
    }

    /* ── Tabs ── */
    .stTabs [data-baseweb="tab"] { font-weight: 500; }
    .stTabs [aria-selected="true"] {
        color: #d4a843 !important;
        border-bottom-color: #d4a843 !important;
    }

    /* ── Price source badge ── */
    .price-badge-sheet  { background:#d4edda; color:#155724; padding:3px 10px; border-radius:20px; font-size:12px; font-weight:600; }
    .price-badge-manual { background:#fff3cd; color:#856404; padding:3px 10px; border-radius:20px; font-size:12px; font-weight:600; }
    /* ── Quick Estimate cards ── */
    .qe-card { background:#fff; border:1px solid #e6dcc8; border-radius:14px;
               padding:14px 16px; margin:10px 0; box-shadow:0 2px 10px rgba(16,35,33,.06); }
    .qe-head { font-weight:600; color:#102321; font-size:13px; letter-spacing:.4px;
               text-transform:uppercase; margin-bottom:6px; }
    .qe-row  { display:flex; justify-content:space-between; gap:12px; padding:7px 0;
               border-bottom:1px solid #f0e9da; font-size:15px; color:#1f2421; }
    .qe-row small { display:block; color:#6b726e; font-size:12.5px; margin-top:1px; }
    .qe-row b { white-space:nowrap; font-weight:600; }
    .qe-total { display:flex; justify-content:space-between; align-items:center;
                background:#102321; color:#fbf8f1; border-radius:10px;
                padding:10px 14px; margin-top:10px; font-size:14px; }
    .qe-total b { color:#d9bf8c; font-size:21px; }
    .qe-sect { margin:12px 0 2px; font-size:12px; font-weight:700; color:#be9553;
               letter-spacing:.6px; text-transform:uppercase; }
    .qe-sub  { display:flex; justify-content:space-between; padding:7px 10px; margin-top:2px;
               background:#fbf8f1; border-top:1px solid #be9553; border-radius:0 0 8px 8px;
               font-size:14px; font-weight:600; color:#102321; }
    .qe-sub small { color:#6b726e; font-weight:500; margin-left:6px; }
    table.qe-cmp { width:100%; border-collapse:collapse; font-size:14px; }
    table.qe-cmp th { font-size:11px; color:#6b726e; font-weight:600; text-align:right;
                      padding:4px 4px 6px; border-bottom:1px solid #102321; }
    table.qe-cmp td { text-align:right; padding:8px 4px; border-bottom:1px solid #f0e9da;
                      white-space:nowrap; }
    table.qe-cmp th:first-child, table.qe-cmp td:first-child { text-align:left; }
    table.qe-cmp tr.qe-base td { background:#f3ecdd; font-weight:600; color:#102321; }
    .qe-note { font-size:12px; color:#6b726e; margin-top:8px; }
    .qe-itemhead { font-size:13px; font-weight:700; color:#be9553; letter-spacing:.6px;
                   text-transform:uppercase; margin:6px 0 2px; }
    /* "Remove" on a diamond card: a quiet text link, not a gold button */
    [class*="st-key-qe_del_"] button {
        background: none !important; color: #9b3b2e !important; border: none !important;
        box-shadow: none !important; padding: 0 !important; min-height: 0 !important;
        font-size: 13px !important; font-weight: 500 !important; text-decoration: underline;
    }

    /* ── Phones ── */
    @media (max-width: 640px) {
        .block-container { padding: 3.2rem 0.85rem 5rem !important; }
        h1 { font-size: 1.55rem !important; }
        .stButton button, .stDownloadButton button, .stLinkButton a,
        .stFormSubmitButton button { min-height: 48px; font-size: 16px !important; }
        /* 16px stops iPhone Safari zooming in on every field you tap */
        input, textarea, [data-baseweb="select"] * { font-size: 16px !important; }
        .total-box h1 { font-size: 30px; }
        .gold-header { font-size: 13px; }
        [data-testid="stMetricValue"] { font-size: 1.25rem; }
        table.qe-cmp { font-size: 12.5px; }
        table.qe-cmp td, table.qe-cmp th { padding-left: 2px; padding-right: 2px; }
    }
    </style>
    """, unsafe_allow_html=True)
