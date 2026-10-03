# Design Catalogue to Karigar Workflow

## Current state

The Google Sheet `inventory-designs` currently contains 23 design rows and these
columns:

```text
SKU ID, Category, Sub-Category, Design Name, Purity, Link,
Alloy Weight (g), 24K Gold Equivalent (g), Target Qty,
Total Alloy Weight (g), Total 24K Gold Equivalent (g), Target Price,
Diamond Details, Inventory Priority
```

The populated data is mainly:

- SKU IDs such as `P01`, `H01`, `R01`
- category/sub-category
- default purity
- Pinterest or Instagram inspiration link
- inventory priority

The manufacturing fields are mostly empty. Category and purity spelling also varies
(`Bracele`, `Neckalce`, `14K`, `14k`, `14kt`). The importer should normalize those
values while preserving the original sheet values for audit.

## Keep the identifiers separate

| Identifier | Example | Represents |
|---|---|---|
| Design SKU | `P01` | Reusable design/template from the sheet |
| Order ID | `ORD-261003143000` | One confirmed customer/manufacturing job |
| Finished inventory ID | `FG-2026-000001` | One physical finished piece |

Many orders can use the same design SKU. Every physical finished piece gets a unique
inventory ID. The SKU must never be used as the finished-piece ID.

Example:

```text
P01 design
  ├─ ORD-...001 for Customer A → FG-2026-000001
  └─ ORD-...002 for Customer B → FG-2026-000002
```

## Recommended source-of-truth flow

```text
Google Sheet design catalogue
  → sync normalized design into MongoDB `design_catalog`
  → select design while creating estimate
  → estimate stores design SKU and editable customer changes
  → conversion freezes a `design_snapshot` inside the order
  → generate versioned Karigar Work Pack PDF from the snapshot
  → production stages track assignment, deadlines, notes and images
  → Quality Check records actual weight/specification
  → optional finished inventory item is created
```

The order must store a snapshot. Do not render an active order directly from the live
Google Sheet: a later sheet edit would silently change an already-approved job.

## Google Sheet structure

### Tab 1: `Designs`

One row per design:

```text
SKU ID                       required, unique
Revision                     required, starts at 1
Design Status                Draft / Ready / Archived
Category                     Ring / Pendant / Earrings / ...
Sub-Category
Design Name                  customer/karigar-friendly name
Default Purity               normalized 10K / 14K / 18K / 22K
Default Gold Colour          Yellow / White / Rose
Approx Gold Weight (g)       manufacturing estimate
Weight Tolerance (+/- g)     e.g. 0.30
Size / Dimensions            ring size, chain length, pendant dimensions
Finish                       high polish, matte, rhodium, two-tone, etc.
Setting Type                 prong, bezel, pave, channel, etc.
Reference Image URL          stable Cloudinary image URL
Source Link                  Pinterest/Instagram inspiration only
CAD Required                 Yes / No
Karigar Instructions
Target Qty
Target Price
Inventory Priority           Planned / High / Hold
Last Updated
```

Do not use Pinterest/Instagram links as the production image. They can expire, require
login, change content, or fail to render in a PDF. Download/own the approved reference
image, upload it through the app to Cloudinary, and store that stable URL.

### Tab 2: `Diamond Specs`

One row per diamond group, allowing any design to have centre, side, halo and accent
stones without putting JSON or long prose in one cell:

```text
SKU ID, Group Label, Diamond Type, Shape, Sieve / Size,
Quality, PCS, Weight per Piece (ct), Total Carats, Setting Notes
```

Example:

```text
R01 | Centre Stone | Lab | Round | 1.00 ct | VVS EF | 1  | 1.000 | 1.000 | 4-prong
R01 | Halo         | Lab | Round | +6      | VS FG  | 18 | 0.010 | 0.180 | micro pave
```

### Tab 3: `Design Images` (optional)

Use when a design has multiple approved views:

```text
SKU ID, Image Type, Image URL, Caption, Sort Order
```

Image types: `REFERENCE`, `SIDE_VIEW`, `CAD`, `STONE_MAP`, `CLASP`, `FINISH`.

## MongoDB model

### `design_catalog`

Normalized copy of the sheet for fast app use:

```text
design_id / sku_id
revision
status
category, sub_category, design_name
default_purity, default_gold_color
approx_gold_weight, weight_tolerance
size_dimensions, finish, setting_type
reference_image_url, source_link
cad_required, karigar_instructions
diamond_specs[]
target_qty, target_price, inventory_priority
sheet_row, sheet_updated_at, synced_at
raw_sheet_values
```

Indexes:

- unique `(sku_id, revision)`
- `status`
- `(category, sub_category)`
- `inventory_priority`

### Order additions

```text
design_sku
design_revision
design_snapshot {...}
customer_changes
production_pack_version
production_pack_generated_at
karigar_acknowledged_at
actual_gold_weight
actual_diamond_rows[]
```

`design_snapshot` contains the approved design and manufacturing specifications at
the moment of order conversion.

## Estimate and order screens

### Estimate

1. Search/select a design by SKU, category or name.
2. Show the stable reference image.
3. Prefill category, purity, colour, approximate gold weight and diamond groups.
4. Allow customer-specific edits such as ring size, gold colour or stone quality.
5. Store the selected SKU and all edits on the estimate.
6. Do not create inventory or production records yet.

### Convert to Order

1. Require delivery date.
2. Validate that purity, colour, approximate weight, dimensions and diamond details
   are complete.
3. Copy the current normalized design plus customer changes into `design_snapshot`.
4. Initialize production stages.
5. Generate Production Pack version 1.

## Karigar Work Pack PDF

The PDF should be technical and contain **no selling prices, costs, GST or customer
phone number**.

### Header

- Order ID
- Design SKU and revision
- Work-pack version and generated date/time
- due date
- assigned karigar/vendor
- item/category
- QR code or short reference to the order when a secure URL exists

### Main visual

- large approved item/reference image
- CAD image when available
- clear captions: `REFERENCE — DO NOT SCALE`, `APPROVED CAD`, etc.

### Gold specification

- purity
- colour
- approximate gold weight
- permitted tolerance
- size/dimensions
- finish

The word **approximate** must be explicit. Quality Check records actual weight later.

### Diamond specification

Structured rows for every diamond group:

```text
Group | Type | Shape | Sieve/Size | Quality | PCS | Wt/PC | Total CT | Setting
```

### Instructions and approvals

- setting/assembly instructions
- clasp/lock requirements
- engraving
- rhodium/plating/finish
- customer-specific changes
- CAD approval date/version
- karigar acknowledgement/signature
- QC actual gold weight and actual diamond count/carats

### Change control

Every regenerated pack increments `production_pack_version`. The PDF must show:

```text
VERSION 2 — supersedes all previous work packs
```

Production history logs the reason, user and timestamp. This prevents a karigar from
working from an old WhatsApp PDF after a customer change.

## Tracking in the existing 10-stage pipeline

The current pipeline already provides the foundation:

1. Requirement Received — design selected and specifications complete
2. CAD Design — CAD uploaded, version recorded
3. Customer CAD Approval — approval date and approved CAD frozen
4. STL / Wax Creation — stage image and weight/notes
5. Casting — issued gold and casting return recorded
6. Filing — progress photo/notes
7. Stone Setting — actual stones issued/used recorded
8. Polishing — finish confirmed
9. Quality Check — actual weights/specifications and deviations recorded
10. Delivered — finished inventory/SOLD status and customer delivery

Add stage gates rather than relying only on status:

- cannot start CAD until production specs are complete
- cannot move past Customer CAD Approval without an approved CAD image/version
- cannot finish Stone Setting without actual stone usage
- cannot complete Quality Check without actual gold weight and QC result

The jeweller may retain an authorized override, but every override needs a reason in
`production_events`.

## Implementation phases

### Phase 1 — Design catalogue sync

- add `design_catalog` collection and indexes
- read the supplied sheet with the existing Google service account
- normalize category and purity spellings
- report duplicate/missing SKUs and incomplete manufacturing fields
- add manual **Sync Designs** button; do not sync on every Streamlit rerun
- add Design Library page with search/filter/cards

### Phase 2 — Create estimate from design

- design selector on New Estimation
- prefill item/purity/colour/weight/diamond rows
- stable image upload/selection
- preserve customer-specific overrides
- save `design_sku` and `design_revision`

### Phase 3 — Versioned Karigar Work Pack

- freeze `design_snapshot` at conversion
- create detailed, price-free PDF
- add assigned karigar, pack version and acknowledgement
- attach PDF metadata/history to the order

### Phase 4 — Production gates and actuals

- required fields per stage
- actual metal/stone usage
- change-request/version workflow
- QC variance report: approximate vs actual
- create finished inventory ID after QC when applicable

## Immediate sheet cleanup before automation

1. Rename `Sheet1` to `Designs`.
2. Correct category spellings (`Bracele` → `Bracelet`, `Neckalce` → `Necklace`).
3. Normalize purity to `10K`, `14K`, `18K`, `22K`.
4. Fill Design Name for every SKU.
5. Add stable Reference Image URL; keep inspiration URL separately as Source Link.
6. Fill approximate gold weight and tolerance.
7. Add the `Diamond Specs` tab and enter one row per stone group.
8. Mark a design `Ready` only when the production specification is complete.

Until those values are populated, the app can import the catalogue and links, but it
must label the design **Incomplete** and require manual order specifications before
conversion.
