# RetailPulse Phase 1B — Data Relationships & FK Target Coverage Verification

All relationships and coverage counts below are verified against **exact source string/tuple values** in `data/raw/`.

## 1. Enforced Foreign-Key Relationships (`core` Schema)

With **Decision 1** (seeding `162` placeholder rows in `core.geolocation_by_zip`) and **Decision 2** (seeding the `2` untranslated categories in `core.product_categories`), **all 9 `core` foreign keys achieve 100.00% target coverage (0 orphan records)**:

| Child Table.Column | Parent Table.Column | Cardinality (Child : Parent) | Non-Null Child Distinct | Matched Target Distinct | Target Coverage | Unmatched / Orphan Rows |
|---|---|---|---:|---:|---:|---|
| `orders.customer_id` | `customers.customer_id` | `1:1` | 99,441 | 99,441 | **100.00%** | 0 |
| `order_items.order_id` | `orders.order_id` | `N:1` (0..21 items/order) | 98,666 | 98,666 | **100.00%** | 0 (**775** orders have 0 items) |
| `order_items.product_id` | `products.product_id` | `N:1` | 32,951 | 32,951 | **100.00%** | 0 |
| `order_items.seller_id` | `sellers.seller_id` | `N:1` | 3,095 | 3,095 | **100.00%** | 0 |
| `order_payments.order_id` | `orders.order_id` | `N:1` (0..29 rows/order) | 99,440 | 99,440 | **100.00%** | 0 (**1** order has 0 payments) |
| `order_reviews.order_id` | `orders.order_id` | `N:1` (0..3 rows/order) | 98,673 | 98,673 | **100.00%** | 0 (**768** orders have 0 reviews) |
| `products.product_category_name` | `product_categories.category_name_pt` | `N:1` (nullable FK) | 73 | 73 (71 translated + 2 untranslated) | **100.00%** | 0 non-null orphans (`610` products are `NULL`) |
| `customers.customer_zip_code_prefix` | `geolocation_by_zip.zip_code_prefix` | `N:1` | 14,994 | 14,994 (14,837 observed + 157 placeholders) | **100.00%** | 0 (`278` rows point to placeholder zips) |
| `sellers.seller_zip_code_prefix` | `geolocation_by_zip.zip_code_prefix` | `N:1` | 2,246 | 2,246 (2,239 observed + 7 placeholders) | **100.00%** | 0 (`7` rows point to placeholder zips) |

## 2. Geolocation Aggregation & Screening Summary

- **Raw $\rightarrow$ Deduplicated $\rightarrow$ Dimension:**
  - `raw.olist_geolocation_dataset`: **1,000,163** rows (`261,831` exact duplicate rows).
  - Exact deduplication: **738,332** unique rows across **19,015** `zip_code_prefix` values.
  - Bounding-box screening ($\text{lat} \in [-34.0, 5.5], \text{lng} \in [-74.5, -28.5]$): **738,305** deduplicated rows pass; **27** deduplicated rows fall outside the box (`4` prefixes — `18243`, `78131`, `83252`, `95130` — have 0 points inside the box, leaving `median_lat`/`median_lng` `NULL`).
  - Plus **162** placeholder rows (`157` customer + `7` seller prefixes, `2` shared) = **19,177** total rows in `core.geolocation_by_zip`.

## 3. Cross-Fact Coverage Gaps & Financial Join Multiplication Prevention

- **Orders without line items (`775`):** `unavailable` (603), `canceled` (164), `created` (5), `invoiced` (2), `shipped` (1).
- **Orders without payments (`1`):** `delivered` (1).
- **Orders without reviews (`768`):** `delivered` (646), `shipped` (75), `canceled` (20), `unavailable` (14), `processing` (6), `invoiced` (5), `created` (2).
- **Multi-item, multi-seller & multi-payment exposure:**
  - **9,803** orders have $>1$ item row (`order_items`); **1,278** orders span $>1$ `seller_id`.
  - **2,961** orders have $>1$ payment row (`order_payments`).
  - **275** orders have **both** $>1$ item and $>1$ payment row.
  - **547** orders have $>1$ review row; **789** `review_id` values span 2–3 orders.
- **Financial Totals & Prevention of Join Multiplication:**
  - Total Merchandise (`SUM(price)`): **13,591,643.70**
  - Total Freight (`SUM(freight_value)`): **2,251,909.54**
  - Total GMV (`SUM(price + freight_value)`): **15,843,553.24**
  - Total Payments (`SUM(payment_value)`): **16,008,872.12**
  - **260** orders exhibit `|GMV - total_payment| > 0.05` (max difference `182.81`).
  - **Mandatory Anti-Multiplication Rule:** Never join `core.order_items` directly to `core.order_payments` or `core.order_reviews` on `order_id`. All financial reconciliation and analytics queries must aggregate each fact table at `order_id` grain in separate CTEs or query grain-locked `analytics` fact views (`fact_order_items`, `fact_order_payments`, `fact_order_reviews`).
