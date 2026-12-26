# RetailPulse Phase 1A — Automated Data Quality Report

## 1. Executive Summary

- **Generated (UTC):** 2026-12-26T06:15:44Z
- **Source Directory:** `C:/Users/Sanyog singh sisodia/Projects/Retail_Pulse/data/raw` (recursive discovery)
- **Chunk Size:** 50,000 rows
- **CSV Files Inspected:** 9
- **Total Records Observed:** 1,550,922
- **Total Columns Observed:** 52
- **Total Missing Cells Observed:** 153,288
- **Total Exact Duplicate Rows Observed:** 261,831
- **Candidate Relationship Links Discovered:** 14

> **Methodological Note:** All figures below are derived strictly from read-only inspection of the source CSV files. Relationship candidates and provisional column descriptions are analytical hypotheses requiring confirmation before Phase 2 PostgreSQL modeling.

## 2. Dataset Inventory

| Dataset | Path | Size (Bytes) | Encoding | Rows | Columns | Exact Duplicates | Missing % | Candidate Unique Keys |
|---|---|---:|---|---:|---:|---:|---:|---|
| `olist_customers_dataset.csv` | `data/raw/olist_customers_dataset.csv` | 9,033,957 | `utf-8-sig` | 99,441 | 5 | 0 (0.00%) | 0.00% | customer_id |
| `olist_geolocation_dataset.csv` | `data/raw/olist_geolocation_dataset.csv` | 61,273,883 | `utf-8-sig` | 1,000,163 | 5 | 261,831 (26.18%) | 0.00% | None detected |
| `olist_order_items_dataset.csv` | `data/raw/olist_order_items_dataset.csv` | 15,438,671 | `utf-8-sig` | 112,650 | 7 | 0 (0.00%) | 0.00% | (order_id, order_item_id) (composite) |
| `olist_order_payments_dataset.csv` | `data/raw/olist_order_payments_dataset.csv` | 5,777,138 | `utf-8-sig` | 103,886 | 5 | 0 (0.00%) | 0.00% | (order_id, payment_sequential) (composite) |
| `olist_order_reviews_dataset.csv` | `data/raw/olist_order_reviews_dataset.csv` | 14,451,670 | `utf-8-sig` | 99,224 | 7 | 0 (0.00%) | 21.01% | (review_id, order_id) (composite) |
| `olist_orders_dataset.csv` | `data/raw/olist_orders_dataset.csv` | 17,654,914 | `utf-8-sig` | 99,441 | 8 | 0 (0.00%) | 0.62% | order_id, customer_id |
| `olist_products_dataset.csv` | `data/raw/olist_products_dataset.csv` | 2,379,446 | `utf-8-sig` | 32,951 | 9 | 0 (0.00%) | 0.83% | product_id |
| `olist_sellers_dataset.csv` | `data/raw/olist_sellers_dataset.csv` | 174,703 | `utf-8-sig` | 3,095 | 4 | 0 (0.00%) | 0.00% | seller_id |
| `product_category_name_translation.csv` | `data/raw/product_category_name_translation.csv` | 2,613 | `utf-8-sig` | 71 | 2 | 0 (0.00%) | 0.00% | product_category_name, product_category_name_english |

## 3. Missing-Value Analysis

| Dataset | Column | Null Count | Null % | Non-Null Count | Inferred Type |
|---|---|---:|---:|---:|---|
| `olist_order_reviews_dataset` | `review_comment_title` | 87,658 | 88.34% | 11,566 | `string` |
| `olist_order_reviews_dataset` | `review_comment_message` | 58,274 | 58.73% | 40,950 | `string` |
| `olist_orders_dataset` | `order_delivered_customer_date` | 2,965 | 2.98% | 96,476 | `timestamp` |
| `olist_products_dataset` | `product_category_name` | 610 | 1.85% | 32,341 | `string` |
| `olist_products_dataset` | `product_description_lenght` | 610 | 1.85% | 32,341 | `integer` |
| `olist_products_dataset` | `product_name_lenght` | 610 | 1.85% | 32,341 | `integer` |
| `olist_products_dataset` | `product_photos_qty` | 610 | 1.85% | 32,341 | `integer` |
| `olist_orders_dataset` | `order_delivered_carrier_date` | 1,783 | 1.79% | 97,658 | `timestamp` |
| `olist_orders_dataset` | `order_approved_at` | 160 | 0.16% | 99,281 | `timestamp` |
| `olist_products_dataset` | `product_height_cm` | 2 | 0.01% | 32,949 | `integer` |
| `olist_products_dataset` | `product_length_cm` | 2 | 0.01% | 32,949 | `integer` |
| `olist_products_dataset` | `product_weight_g` | 2 | 0.01% | 32,949 | `integer` |
| `olist_products_dataset` | `product_width_cm` | 2 | 0.01% | 32,949 | `integer` |

## 4. Duplicate & Identifier Uniqueness Analysis

- **Full-row duplicate detection method:** Exact full-row 64-bit hash comparison across all chunks (`exact_full_row_hash_64bit`).

### Identifier-Like Columns with Repeated Values

| Dataset | Column | Non-Null Rows | Distinct Values | Duplicate Non-Nulls | Uniqueness % | Top Value (%) |
|---|---|---:|---:|---:|---:|---|
| `olist_geolocation_dataset` | `geolocation_zip_code_prefix` | 1,000,163 | 19,015 | 981,148 | 1.90% | `24220` (0.11%) |
| `olist_order_items_dataset` | `order_item_id` | 112,650 | 21 | 112,629 | 0.02% | `1` (87.59%) |
| `olist_order_items_dataset` | `seller_id` | 112,650 | 3,095 | 109,555 | 2.75% | `6560211a19b47992c3666cc44a7e94c0` (1.80%) |
| `olist_customers_dataset` | `customer_zip_code_prefix` | 99,441 | 14,994 | 84,447 | 15.08% | `22790` (0.14%) |
| `olist_order_items_dataset` | `product_id` | 112,650 | 32,951 | 79,699 | 29.25% | `aca2eb7d00ea1a7b8ebd4e68314663af` (0.47%) |
| `olist_order_items_dataset` | `order_id` | 112,650 | 98,666 | 13,984 | 87.59% | N/A (>50k distinct) |
| `olist_order_payments_dataset` | `order_id` | 103,886 | 99,440 | 4,446 | 95.72% | N/A (>50k distinct) |
| `olist_customers_dataset` | `customer_unique_id` | 99,441 | 96,096 | 3,345 | 96.64% | N/A (>50k distinct) |
| `olist_sellers_dataset` | `seller_zip_code_prefix` | 3,095 | 2,246 | 849 | 72.57% | `14940` (1.58%) |
| `olist_order_reviews_dataset` | `review_id` | 99,224 | 98,410 | 814 | 99.18% | N/A (>50k distinct) |
| `olist_order_reviews_dataset` | `order_id` | 99,224 | 98,673 | 551 | 99.44% | N/A (>50k distinct) |

## 5. Key & Relationship Findings (Candidates vs Hypotheses)

Relationships targeting a validated unique key are marked `CANDIDATE`; shared non-unique columns (e.g. many-to-many reference codes) are marked `HYPOTHESIS` and cannot serve directly as SQL `FOREIGN KEY` constraints without deduplication.

| Type | Status | Cardinality | Child (`table.col`) | Target (`table.col`) | Overlap % | Orphan Distinct | Orphan Rows |
|---|---|---|---|---|---:|---:|---:|
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `1:1` | `olist_customers_dataset.customer_id` | `olist_orders_dataset.customer_id` | 100.00% (99,441/99,441) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `N:1` | `olist_order_items_dataset.order_id` | `olist_orders_dataset.order_id` | 100.00% (98,666/98,666) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `N:1` | `olist_order_items_dataset.product_id` | `olist_products_dataset.product_id` | 100.00% (32,951/32,951) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `N:1` | `olist_order_items_dataset.seller_id` | `olist_sellers_dataset.seller_id` | 100.00% (3,095/3,095) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `N:1` | `olist_order_payments_dataset.order_id` | `olist_orders_dataset.order_id` | 100.00% (99,440/99,440) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `N:1` | `olist_order_reviews_dataset.order_id` | `olist_orders_dataset.order_id` | 100.00% (98,673/98,673) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (0 orphans) | `1:1` | `olist_orders_dataset.customer_id` | `olist_customers_dataset.customer_id` | 100.00% (99,441/99,441) | 0 | 0 (0.00%) |
| `FOREIGN_KEY_CANDIDATE` | CANDIDATE (with orphans) | `N:1` | `olist_products_dataset.product_category_name` | `product_category_name_translation.product_category_name` | 97.26% (71/73) | 2 | 13 (0.04%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_order_items_dataset.order_id` | `olist_order_payments_dataset.order_id` | 100.00% (98,665/98,666) | 1 | 3 (0.00%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_order_reviews_dataset.order_id` | `olist_order_payments_dataset.order_id` | 100.00% (98,672/98,673) | 1 | 1 (0.00%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_sellers_dataset.seller_zip_code_prefix` | `olist_geolocation_dataset.geolocation_zip_code_prefix` | 99.69% (2,239/2,246) | 7 | 7 (0.23%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_order_items_dataset.order_id` | `olist_order_reviews_dataset.order_id` | 99.24% (97,917/98,666) | 749 | 942 (0.84%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_customers_dataset.customer_zip_code_prefix` | `olist_geolocation_dataset.geolocation_zip_code_prefix` | 98.95% (14,837/14,994) | 157 | 278 (0.28%) |
| `SHARED_NON_UNIQUE_REFERENCE` | HYPOTHESIS (target not unique) | `N:M` | `olist_sellers_dataset.seller_zip_code_prefix` | `olist_customers_dataset.customer_zip_code_prefix` | 96.26% (2,162/2,246) | 84 | 91 (2.94%) |

## 6. Date, Timestamp & Chronological Sequence Analysis

Source timestamps are evaluated as-is without inventing local timezone offsets.

| Dataset | Column | Valid | Invalid | Missing | Future | Pre-1970 | Mixed Formats | Observed Min .. Max |
|---|---|---:|---:|---:|---:|---:|---|---|
| `olist_order_items_dataset` | `shipping_limit_date` | 112,650 | 0 | 0 | 0 | 0 | False | 2016-09-19T00:15:34+00:00 .. 2020-04-09T22:35:08+00:00 |
| `olist_order_reviews_dataset` | `review_creation_date` | 99,224 | 0 | 0 | 0 | 0 | False | 2016-10-02T00:00:00+00:00 .. 2018-08-31T00:00:00+00:00 |
| `olist_order_reviews_dataset` | `review_answer_timestamp` | 99,224 | 0 | 0 | 0 | 0 | False | 2016-10-07T18:32:28+00:00 .. 2018-10-29T12:27:35+00:00 |
| `olist_orders_dataset` | `order_purchase_timestamp` | 99,441 | 0 | 0 | 0 | 0 | False | 2016-09-04T21:15:19+00:00 .. 2018-10-17T17:30:18+00:00 |
| `olist_orders_dataset` | `order_approved_at` | 99,281 | 0 | 160 | 0 | 0 | False | 2016-09-15T12:16:38+00:00 .. 2018-09-03T17:40:06+00:00 |
| `olist_orders_dataset` | `order_delivered_carrier_date` | 97,658 | 0 | 1,783 | 0 | 0 | False | 2016-10-08T10:34:01+00:00 .. 2018-09-11T19:48:28+00:00 |
| `olist_orders_dataset` | `order_delivered_customer_date` | 96,476 | 0 | 2,965 | 0 | 0 | False | 2016-10-11T13:46:32+00:00 .. 2018-10-17T13:22:46+00:00 |
| `olist_orders_dataset` | `order_estimated_delivery_date` | 99,441 | 0 | 0 | 0 | 0 | False | 2016-09-30T00:00:00+00:00 .. 2018-11-12T00:00:00+00:00 |

### Chronological Sequence Inversions

| Dataset | Expected Earlier Column | Expected Later Column | Both Valid Rows | Inversions (`earlier > later`) | Inversion % |
|---|---|---|---:|---:|---:|
| `olist_orders_dataset` | `order_purchase_timestamp` | `order_delivered_carrier_date` | 97,658 | 166 | 0.1700% |
| `olist_orders_dataset` | `order_approved_at` | `order_delivered_carrier_date` | 97,644 | 1,359 | 1.3918% |
| `olist_orders_dataset` | `order_approved_at` | `order_delivered_customer_date` | 96,462 | 61 | 0.0632% |
| `olist_orders_dataset` | `order_approved_at` | `order_estimated_delivery_date` | 99,281 | 12 | 0.0121% |
| `olist_orders_dataset` | `order_delivered_carrier_date` | `order_delivered_customer_date` | 96,475 | 23 | 0.0238% |
| `olist_orders_dataset` | `order_delivered_carrier_date` | `order_estimated_delivery_date` | 97,658 | 473 | 0.4843% |
| `olist_orders_dataset` | `order_delivered_customer_date` | `order_estimated_delivery_date` | 96,476 | 7,827 | 8.1129% |

## 7. Numeric, Text & Encoding Quality Findings

### Numeric Range, Outlier & Code Formatting Observations

> Note: IQR outliers and zero/negative values may reflect valid business events (e.g., high-value orders, free items, or negative latitudes/longitudes) rather than errors.

| Dataset | Column | Type | Min .. Max | Mean | Negatives | Zeros | IQR Outliers | Invalid | Leading Zeros |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `olist_customers_dataset` | `customer_zip_code_prefix` | `integer` | 1003 .. 99990 | 35,137.4746 | 0 | 0 | 0 | 0 | 23,995 |
| `olist_geolocation_dataset` | `geolocation_zip_code_prefix` | `integer` | 1001 .. 99990 | 36,574.1665 | 0 | 0 | 0 | 0 | 245,733 |
| `olist_geolocation_dataset` | `geolocation_lat` | `float` | -36.6054 .. 45.0659 | -21.1762 | 998,827 | 0 | 168,220 | 0 | 0 |
| `olist_geolocation_dataset` | `geolocation_lng` | `float` | -101.467 .. 121.105 | -46.3905 | 1,000,160 | 0 | 41,205 | 0 | 0 |
| `olist_order_items_dataset` | `order_item_id` | `integer` | 1 .. 21 | 1.1978 | 0 | 0 | 13,984 | 0 | 0 |
| `olist_order_items_dataset` | `price` | `float` | 0.85 .. 6735 | 120.6537 | 0 | 0 | 8,423 | 0 | 0 |
| `olist_order_items_dataset` | `freight_value` | `float` | 0 .. 409.68 | 19.9903 | 0 | 383 | 12,134 | 0 | 0 |
| `olist_order_payments_dataset` | `payment_sequential` | `integer` | 1 .. 29 | 1.0927 | 0 | 0 | 4,526 | 0 | 0 |
| `olist_order_payments_dataset` | `payment_installments` | `integer` | 0 .. 24 | 2.8533 | 0 | 2 | 6,313 | 0 | 0 |
| `olist_order_payments_dataset` | `payment_value` | `float` | 0 .. 13664.1 | 154.1004 | 0 | 9 | 7,991 | 0 | 0 |
| `olist_order_reviews_dataset` | `review_score` | `integer` | 1 .. 5 | 4.0864 | 0 | 0 | 14,575 | 0 | 0 |
| `olist_order_reviews_dataset` | `review_comment_title` | `string` |  ..  | — | 0 | 0 | 0 | 0 | 4 |
| `olist_order_reviews_dataset` | `review_comment_message` | `string` |  ..  | — | 0 | 0 | 0 | 0 | 2 |
| `olist_products_dataset` | `product_name_lenght` | `integer` | 5 .. 76 | 48.4769 | 0 | 0 | 290 | 0 | 0 |
| `olist_products_dataset` | `product_description_lenght` | `integer` | 4 .. 3992 | 771.4953 | 0 | 0 | 2,078 | 0 | 0 |
| `olist_products_dataset` | `product_photos_qty` | `integer` | 1 .. 20 | 2.1890 | 0 | 0 | 849 | 0 | 0 |
| `olist_products_dataset` | `product_weight_g` | `integer` | 0 .. 40425 | 2,276.4725 | 0 | 4 | 4,551 | 0 | 0 |
| `olist_products_dataset` | `product_length_cm` | `integer` | 7 .. 105 | 30.8151 | 0 | 0 | 1,380 | 0 | 0 |
| `olist_products_dataset` | `product_height_cm` | `integer` | 2 .. 105 | 16.9377 | 0 | 0 | 1,892 | 0 | 0 |
| `olist_products_dataset` | `product_width_cm` | `integer` | 6 .. 118 | 23.1967 | 0 | 0 | 912 | 0 | 0 |
| `olist_sellers_dataset` | `seller_zip_code_prefix` | `integer` | 1001 .. 99730 | 32,291.0595 | 0 | 0 | 0 | 0 | 1,027 |
| `olist_sellers_dataset` | `seller_city` | `string` |  ..  | — | 0 | 0 | 0 | 0 | 1 |

### Text & Encoding Observations

| Dataset | Column | Whitespace Padding | Embedded Newlines | Replacement Chars | Case Variants | Non-ASCII Cells |
|---|---|---:|---:|---:|---:|---:|
| `olist_geolocation_dataset` | `geolocation_city` | 1 | 0 | 0 | 0 | 73,442 |
| `olist_order_reviews_dataset` | `review_comment_title` | 1,996 | 0 | 0 | 0 | 2,636 |
| `olist_order_reviews_dataset` | `review_comment_message` | 9,424 | 2,710 | 0 | 0 | 22,658 |

## 8. Important Limitations & Recommended Next Steps

### Limitations
- Distinct value tracking uses deterministic 64-bit hashes per run (`hash_pandas_object`); hash collisions are negligible at this scale but theoretically non-zero.
- Top-value and case-variation tracking are bounded to columns with <= 50,000 / <= 500 distinct values respectively to preserve streaming memory efficiency.
- Relationship discovery is heuristic (column-name similarity + value overlap) and requires domain review before enforcing SQL foreign keys.
- Naive timestamps do not carry an explicit UTC offset; source timezone semantics are not assumed.

### Recommended Next Steps (Phase 1B / Phase 2)
1. Review `reports/relationship_candidates.csv` to confirm true PK/FK constraints vs non-unique reference tables (such as geolocation zip prefixes).
2. Decide handling rules for orphan rows, null business attributes, chronological sequence inversions, and leading-zero codes (store as `TEXT`, not `INTEGER`).
3. Design the `raw` staging DDL (lossless string/typed ingestion) and `core` 3NF relational schema with explicit grain separation.
