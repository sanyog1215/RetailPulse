# RetailPulse Phase 2 — ETL Execution & Reconciliation Report

- **Executed (UTC):** 2026-12-26T06:43:07Z
- **Source Directory:** `C:/Users/Sanyog singh sisodia/Projects/Retail_Pulse/data/raw`
- **Aggregate Raw Signature (SHA-256):** `0f54c260fe4e727641728384f2fe27d2e68247618c69a12f5211d9def518c1d3`
- **Core Transformation Status:** `SKIPPED_UNCHANGED`

## 1. Raw Layer Ingestion & Reconciliation

| Dataset | Source File | Source Rows | Raw Rows | Status | Source SHA-256 (Prefix) |
|---|---|---:|---:|---|---|
| `raw.olist_customers_dataset` | `olist_customers_dataset.csv` | 99,441 | 99,441 | `SKIPPED_UNCHANGED` | `983a422239e1712d...` |
| `raw.olist_geolocation_dataset` | `olist_geolocation_dataset.csv` | 1,000,163 | 1,000,163 | `SKIPPED_UNCHANGED` | `b514f6fc991b9566...` |
| `raw.olist_order_items_dataset` | `olist_order_items_dataset.csv` | 112,650 | 112,650 | `SKIPPED_UNCHANGED` | `0bc4d068c4fe38cb...` |
| `raw.olist_order_payments_dataset` | `olist_order_payments_dataset.csv` | 103,886 | 103,886 | `SKIPPED_UNCHANGED` | `4f713964f2815dbb...` |
| `raw.olist_order_reviews_dataset` | `olist_order_reviews_dataset.csv` | 99,224 | 99,224 | `SKIPPED_UNCHANGED` | `012b61c7593e34f5...` |
| `raw.olist_orders_dataset` | `olist_orders_dataset.csv` | 99,441 | 99,441 | `SKIPPED_UNCHANGED` | `8df58ef3d2d7e994...` |
| `raw.olist_products_dataset` | `olist_products_dataset.csv` | 32,951 | 32,951 | `SKIPPED_UNCHANGED` | `3e6569628a17fbc7...` |
| `raw.olist_sellers_dataset` | `olist_sellers_dataset.csv` | 3,095 | 3,095 | `SKIPPED_UNCHANGED` | `1f643d2b950373b8...` |
| `raw.product_category_name_translation` | `product_category_name_translation.csv` | 71 | 71 | `SKIPPED_UNCHANGED` | `a81f0d1f27b27e72...` |

## 2. Core Layer Table Row Counts

| Core Table | Row Count | Grain |
|---|---:|---|
| `core.product_categories` | 73 | 1 row per observed Portuguese category (71 translated + 2 untranslated) |
| `core.geolocation_by_zip` | 19,177 | 1 row per 5-char zip_code_prefix (19,015 observed + 162 placeholders) |
| `core.customers` | 99,441 | 1 row per order-scoped customer_id (96,096 persistent customer_unique_id) |
| `core.sellers` | 3,095 | 1 row per seller_id |
| `core.products` | 32,951 | 1 row per product_id (nullable category FK) |
| `core.orders` | 99,441 | 1 row per order_id (1:1 with customers) |
| `core.order_items` | 112,650 | 1 row per (order_id, order_item_id) |
| `core.order_payments` | 103,886 | 1 row per (order_id, payment_sequential) |
| `core.order_reviews` | 99,224 | 1 row per (review_id, order_id) |

## 3. Geolocation, Categories & Customer Identity Checks

- **Geolocation deduplication & screening:** `1,000,163` raw rows -> `738,332` deduplicated rows -> `738,305` bounding-box-valid points and `27` out-of-box points.
- **Geolocation dimension coverage:** `19,177` total prefixes (`19,015` observed + `162` placeholders; `4` prefixes with NULL coordinates; `8,555` city ambiguities; `8` state ambiguities).
- **Product categories:** `73` total categories (`2` untranslated with `category_name_en = NULL`), `610` products with `NULL` category.
- **Customer & review identities:** `99,441` `customer_id` rows vs `96,096` distinct `customer_unique_id`; `99,224` review rows across `98,410` distinct `review_id`s and `98,673` distinct `order_id`s.

## 4. Lifecycle Flags, Retained Zeros & Grain-Safe Financial Parity

- **Order lifecycle flags:** `96,478` delivered orders; `95,097` SLA-eligible orders (`delivered`, non-null delivery date, no chronological anomaly); `1,382` chronological anomalies; `7,827` late deliveries; `6` canceled orders with delivery timestamps; `23` delivered orders missing timestamps.
- **Retained zero / `not_defined` records:** `freight_value=0` (383), `payment_value=0` (9), `payment_installments=0` (2), `payment_type='not_defined'` (3), `product_weight_g=0` (4).
- **Financial totals (aggregated at `order_id` grain, zero M x N join multiplication):** Merchandise=`13591643.70`, Freight=`2251909.54`, GMV=`15843553.24`, Payments=`16008872.12` (`1033` orders have `|GMV - payment| > 0.05`).
