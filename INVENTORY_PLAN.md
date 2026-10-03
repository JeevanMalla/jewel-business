# Inventory Management Plan

## Core decision

Do **not** create an estimate to create inventory.

- An **estimate** is a customer quotation. It may never become an order.
- An **order** is a confirmed customer job and keeps its existing `ORD-...` ID.
- An **inventory item** is a physical asset owned or held by the business and gets
  its own inventory ID.

An estimate should be created once for each customer quotation. When accepted, it
converts into an order. Inventory is reserved only at conversion; a quote must not
reduce available stock.

The Google Sheet `SKU ID` is a **design SKU**, not an inventory ID. A design such as
`P01` can be manufactured many times. Each resulting physical piece gets its own
`FG-...` inventory ID and may link back to `P01` through `design_sku`.

## Recommended IDs

Use an atomic MongoDB counter, not timestamps, so two users cannot generate the
same ID.

| Asset | Example ID | Meaning |
|---|---|---|
| Finished jewellery | `FG-2026-000001` | One serialized physical piece |
| Gold lot | `GL-2026-000001` | One purchase/refining lot |
| Diamond parcel | `DP-2026-000001` | One shape/quality/sieve parcel |
| Coloured-stone parcel | `SP-2026-000001` | One stone parcel |

Keep `order_id` and `inventory_id` separate. A finished item may contain
`source_order_id`, and an order may reference the inventory/material records it
reserved or consumed.

## Inventory types

### 1. Raw materials

**Gold lots**

- inventory ID
- purchase date and supplier
- purity and colour
- gross grams
- fine-gold grams (`gross_grams × purity_factor`)
- current available grams
- cost per gram and total cost
- location (vault, vendor, workshop)
- status (available, reserved, issued, consumed, closed)

Track both physical grams and 24K-equivalent/fine grams. Never replace one with
the other.

**Diamond parcels**

- inventory ID
- type (natural/lab)
- shape, quality and sieve
- pieces and carats received
- pieces and carats available
- cost per carat and total cost
- supplier, certificate/parcel reference and location

### 2. Finished jewellery

- inventory ID / SKU
- source order ID (optional for ready stock)
- item type and description
- gold purity, colour and actual final weight
- actual diamond groups, pieces and carats
- item/CAD/final photographs
- actual cost, selling price and margin
- location
- status: `IN_STOCK`, `RESERVED`, `SOLD`, `RETURNED`, `REPAIR`, `SCRAPPED`
- created date and sold date

Finished jewellery uses **specific identification**: every physical piece has its
own ID and cost. Do not average finished-item costs.

## Collections

### `inventory_items`

Current state of raw lots, parcels and finished pieces. Key fields:

```text
inventory_id, inventory_type, status, location,
source_order_id, supplier, received_at,
gold {...}, diamonds [...], item {...},
quantity_received, quantity_available,
total_cost, selling_price, images [...]
```

Unique index: `inventory_id`.

### `inventory_movements`

Append-only audit ledger. Inventory quantity must change through a movement, never
through an unlogged direct edit.

```text
movement_id, inventory_id, movement_type,
order_id, vendor, date, user, reason,
gold_grams, fine_gold_grams, diamond_pcs, diamond_carats,
unit_cost, total_cost, from_location, to_location
```

Movement types:

- `PURCHASE_IN`
- `RESERVE_FOR_ORDER`
- `RELEASE_RESERVATION`
- `ISSUE_TO_VENDOR`
- `RETURN_FROM_VENDOR`
- `CONSUME_IN_PRODUCTION`
- `FINISHED_GOOD_IN`
- `SALE_OUT`
- `CUSTOMER_RETURN`
- `ADJUSTMENT_IN` / `ADJUSTMENT_OUT`

Indexes: `(inventory_id, date)`, `(order_id, date)`, `(movement_type, date)`.

### `inventory_reservations`

One row per material reservation for an order:

```text
reservation_id, order_id, inventory_id,
reserved_grams / reserved_carats / reserved_pcs,
status, created_at, released_at
```

Unique compound index on `(order_id, inventory_id, status)` where appropriate.

### `counters`

Atomic sequences used by `find_one_and_update($inc)` for `FG`, `GL`, `DP` and
`SP` IDs. This avoids the collision risk of timestamp-only IDs.

## Business flows

### Customer made-to-order

```text
Estimate (no stock impact)
  → Convert to Order
  → Reserve required gold/diamonds
  → Issue selected lots/parcels to vendor
  → Record unused material/scrap returned
  → Quality Check records actual final weights
  → Create finished-good ID (FG-...)
  → Delivery posts SALE_OUT and marks the piece SOLD
```

If a made-to-order piece is delivered immediately, it may exist as a finished item
only briefly. The ID remains useful for certificates, repairs, returns and lifetime
customer history.

### Ready-stock jewellery

```text
Add Finished Item (no estimate required)
  → FG ID generated
  → status IN_STOCK
  → optionally attach it to a customer estimate
  → conversion reserves it
  → delivery marks it SOLD
```

### Cancelled order

- release every open reservation
- return issued-but-unused material to available stock
- keep movement history
- do not delete inventory movements

### Order deletion

Deleting an order removes operational records belonging to that order, but once
inventory exists, historical inventory movements should normally be **reversed**, not
deleted. Therefore inventory should introduce order cancellation/voiding and restrict
deletion after stock movement has occurred.

## Screens

### Inventory Dashboard

- available fine gold by purity/colour
- diamond carats and pieces by shape/quality/sieve
- finished pieces in stock and their value
- reserved stock
- stock currently with vendors
- low-stock and negative-stock alerts

### Receive Stock

- receive gold lot, diamond parcel or finished item
- supplier, invoice/reference and cost
- upload photos/certificates
- print inventory label/QR code

### Stock Register

- search by inventory ID, order ID, supplier or specification
- filters for type, status, location and age
- item detail with an append-only movement timeline

### Order Material Allocation

- show required vs reserved vs issued vs consumed
- choose which lot/parcel supplies the order
- prevent reservation above available stock

### Stocktake / Adjustment

- count actual stock
- adjustment requires reason and user
- report expected vs actual variance

## Delivery roadmap

### Phase 1 — Finished goods register (lowest risk)

1. Add `counters`, `inventory_items` and `inventory_movements` database APIs.
2. Generate collision-safe `FG-YYYY-NNNNNN` IDs.
3. Add an Inventory page with Add / View / Edit Location / Mark Sold.
4. At Quality Check or Delivered, offer **Create Finished Item from Order**.
5. Copy actual item specification and images; do not copy estimate cost blindly.
6. Add search by inventory ID and source order ID.

This gives useful serialized item history without changing gold or diamond accounting.

### Phase 2 — Raw gold and diamond stock

1. Receive gold lots and diamond parcels.
2. Add append-only movement posting and available-balance calculations.
3. Show raw-stock dashboard and low-stock alerts.
4. Import opening balances through explicit `OPENING_BALANCE` movements.
5. Add stocktake and adjustments with audit reasons.

### Phase 3 — Order reservations

1. On estimate conversion, suggest material reservations; do not auto-select lots.
2. Prevent over-reservation with an atomic conditional update/transaction.
3. Release reservations on cancellation.
4. Display required, reserved and shortage quantities in Orders and Production.

### Phase 4 — Production consumption and costing

1. Issue reserved material to vendors.
2. Record material returned, scrap and actual consumption.
3. Create the finished item at Quality Check from actual values.
4. Calculate actual order cost from inventory movements.
5. Reconcile the existing vendor ledger with stock movements without double-counting.

## Rules that protect data quality

- Estimates never create, reserve or consume inventory.
- Every physical finished piece gets one inventory ID.
- Every quantity change creates a movement row.
- Never allow negative available stock without an explicit authorized override.
- Never delete movement history; reverse mistakes with an opposite movement.
- Costs are internal and must never appear on customer PDFs.
- Gold balances retain both actual grams and fine-gold equivalent.
- Order cancellation and deletion are different operations once inventory is active.

## Recommended first implementation

Start with **Phase 1: Finished goods register**. It is immediately useful for ready
stock, repairs and customer history, and it does not risk changing existing gold,
diamond, vendor or P&L calculations. After the team is comfortable scanning and
maintaining finished-item IDs, add raw materials and reservations.
