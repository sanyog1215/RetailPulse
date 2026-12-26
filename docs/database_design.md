# RetailPulse Phase 1B — Finalized Relational Database Design (`core` Schema)

## 1. Part A — Correctness Review & Approved Modelling Decisions

All Phase 1A profiling deliverables were revalidated directly against the 9 raw CSV files using **exact string/tuple checks** (not 64-bit hashes). Four architecture decisions have been locked in for Phase 2 DDL/ETL design.

### 1.1 Exact Key & Composite Key Revalidation
- **Single-column PKs (0 nulls, 100% unique exact values):**
  - `olist_customers_dataset.customer_id`: **99,441 / 99,441** (distinct `customer_unique_id`: **96,096**)
  - `olist_orders_dataset.order_id`: **99,441 / 99,441** (`orders.customer_id`: **99,441 / 99,441**)
  - `olist_products_dataset.product_id`: **32,951 / 32,951**
  - `olist_sellers_dataset.seller_id`: **3,095 / 3,095**
  - `product_category_name_translation.product_category_name`: **71 / 71** (`product_category_name_english`: **71 / 71**)
- **Composite PKs (0 nulls, 100% unique exact tuples):**
  - `olist_order_items_dataset`: `(order_id, order_item_id)` = **112,650 / 112,650**
  - `olist_order_payments_dataset`: `(order_id, payment_sequential)` = **103,886 / 103,886**
  - `olist_order_reviews_dataset`: `(review_id, order_id)` = **99,224 / 99,224** (`review_id` alone has **98,410** distinct values across 789 multi-order reviews; `order_id` alone has **98,673** distinct values across 547 multi-review orders)

### 1.2 Source Row Volume vs Unique Business Entities
| Source CSV | Raw Rows | Core Table & Grain | Final Core Rows |
|---|---:|---|---:|
| `olist_customers_dataset` | 99,441 | `core.customers` (1 row per order-scoped `customer_id`; 96,096 persistent `customer_unique_id`) | 99,441 |
| `olist_geolocation_dataset` | 1,000,163 | `core.geolocation_by_zip` (738,332 dedup points $\rightarrow$ 19,015 observed + 162 placeholders) | 19,177 |
| `olist_orders_dataset` | 99,441 | `core.orders` (1 row per `order_id`; 775 have 0 items, 1 has 0 payments, 768 have 0 reviews) | 99,441 |
| `olist_order_items_dataset` | 112,650 | `core.order_items` (1 row per `(order_id, order_item_id)`; 98,666 orders) | 112,650 |
| `olist_order_payments_dataset` | 103,886 | `core.order_payments` (1 row per `(order_id, payment_sequential)`; 99,440 orders) | 103,886 |
| `olist_order_reviews_dataset` | 99,224 | `core.order_reviews` (1 row per `(review_id, order_id)`; 98,673 orders) | 99,224 |
| `olist_products_dataset` | 32,951 | `core.products` (1 row per `product_id`; 610 have `NULL` category) | 32,951 |
| `olist_sellers_dataset` | 3,095 | `core.sellers` (1 row per `seller_id`) | 3,095 |
| `product_category_name_translation` | 71 | `core.product_categories` (71 translated + 2 untranslated observed categories) | 73 |

### 1.3 Bounding-Box Screening vs Actual Geographic Boundary Validation
Phase 1A's generic IQR check flagged `168,220` latitude and `41,205` longitude values because Southeast Brazil (`SP`/`RJ`/`MG`) dominates density, making valid northern/northeastern coordinates appear as statistical IQR outliers.
- **Exact duplicate removal first:** `1,000,163` raw rows deduplicate to **738,332** unique coordinate-city-state rows across **19,015** `zip_code_prefix` values.
- **Rectangular bounding-box screening** ($\text{lat} \in [-34.0, 5.5]$, $\text{lng} \in [-74.5, -28.5]$, covering mainland Brazil and Atlantic islands):
  - **738,305 of 738,332** deduplicated rows (**99.9963%**) pass rectangular bounding-box screening (pre-dedup: `1,000,132 / 1,000,163`).
  - **27** deduplicated rows (**31** pre-dedup rows) fall outside the box (erroneous geocodes in Portugal, Spain, Canary Islands, Philippines, North America, Argentina).
  - **4** observed zip prefixes (`18243`, `78131`, `83252`, `95130`) have **zero** coordinates inside the Brazil bounding box, so their `median_lat` and `median_lng` remain `NULL` while preserving their `canonical_city` / `canonical_state`.
- **Important distinction — Screening vs True Geographic Boundary Validation:** Rectangular bounding-box screening is a coarse sanity filter, **not** true geographic boundary validation. Points inside the rectangle can still lie in neighboring South American countries (e.g., Paraguay, Uruguay, Bolivia, Peru, Colombia, Argentina) or the Atlantic Ocean, or disagree with the row's `geolocation_state` polygon. True polygon/state-boundary validation requires external IBGE/natural-earth shapefiles and is explicitly deferred.

### 1.4 Ambiguity, Category Gaps, and Preserved Quality Issues
- **Postal prefix ambiguity (post-deduplication):** `8,556` zip prefixes have $>1$ city spelling (diacritics vs ASCII), and `8` zip prefixes (`02116`, `04011`, `21550`, `23056`, `72915`, `78557`, `79750`, `80630`) have 1 stray state row alongside 12–179 dominant state rows.
- **Unmapped postal prefixes:** `157` customer zip prefixes (`278` rows) and `7` seller zip prefixes (`7` rows), with `2` shared, yield **162** unique referenced-but-unmapped postal prefixes seeded as nullable placeholder rows in `core.geolocation_by_zip`.
- **Unmapped & missing product categories:** `2` non-null categories (`'pc_gamer'`: 3 products / 9 items; `'portateis_cozinha_e_preparadores_de_alimentos'`: 10 products / 15 items) lack translations and are seeded with `category_name_en = NULL`; `610` products (`1,603` items) have `product_category_name = NULL`.
- **Preserved source anomalies:** Leading-zero zip codes (`CHAR(5)`), workflow timestamp inversions (`orders.has_chronological_anomaly`), `delivered` orders missing timestamps (14 approved, 2 carrier, 8 delivered), 6 `canceled` orders with delivery timestamps, and zero-value edge cases (`freight_value = 0`, `payment_value = 0`, `payment_installments = 0`, `product_weight_g = 0`).

---

## 2. Approved Architecture Layers

- **`raw` schema (`sql/01_create_raw_tables.sql`):** Lossless 1:1 landing of the 9 source CSV files (`TEXT` identifiers/zips, original column names including source typos, `_source_filename`, `_source_sha256`, `_source_row_number`, `_ingested_at` metadata, plus `raw.ingestion_runs` audit manifest).
- **`core` schema (`sql/02_create_core_tables.sql`, `sql/03_transform_raw_to_core.sql`):** Normalized PostgreSQL 17 **3NF** model with **100% FK target coverage**, explicit quality/lifecycle flags, and `core.etl_runs` audit tracking. Note: `BTRIM(geolocation_city)` during `core` transformation resolves 1 trailing-whitespace city variant, reducing `has_city_ambiguity` prefixes from `8,556` (raw untrimmed) to `8,555`.
- **`analytics` schema (Phase 4):** Separate grain-locked fact views/marts (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`) preventing $M \times N$ join multiplication.

---

## 3. Normalized PostgreSQL 3NF Model (`core` Schema)

> **Timestamp Policy:** All timestamps use `TIMESTAMP WITHOUT TIME ZONE` to preserve source wall-clock values without assuming UTC/BRT offsets.

### 3.1 `core.product_categories`
- **Grain:** 1 row per observed non-null Portuguese `category_name_pt` (`73` rows = `71` translated + `2` untranslated).
- **Primary Key:** `PRIMARY KEY (category_name_pt)`
- **Foreign Keys:** None
- **Candidate Unique Constraints:** `UNIQUE (category_name_en)` (multiple `NULL`s permitted in PostgreSQL)
- **Nullable Columns:** `category_name_en`
- **Relationships & Cardinality:** `1:N` optional parent to `core.products`.
- **Columns & Types:**
  - `category_name_pt TEXT NOT NULL` — PK
  - `category_name_en TEXT NULL` — `NULL` when unavailable (never invented)
  - `is_translation_missing BOOLEAN NOT NULL` — `TRUE` for the 2 untranslated categories

### 3.2 `core.geolocation_by_zip`
- **Grain:** 1 row per distinct 5-character `zip_code_prefix` (`19,177` rows = `19,015` observed prefixes aggregated after exact deduplication + `162` placeholder rows for referenced-but-unmapped customer/seller prefixes).
- **Primary Key:** `PRIMARY KEY (zip_code_prefix)`
- **Foreign Keys:** None
- **Candidate Unique Constraints:** `zip_code_prefix` (PK)
- **Nullable Columns:** `median_lat`, `median_lng`, `canonical_city`, `canonical_state` (`NULL` for the `162` placeholder rows; `median_lat` and `median_lng` also `NULL` for the `4` observed prefixes with zero bounding-box-valid coordinates)
- **Relationships & Cardinality:** `1:N` parent to `core.customers` and `core.sellers` (**100% FK target coverage**).
- **Columns & Types:**
  - `zip_code_prefix CHAR(5) NOT NULL` — PK (`CHECK (zip_code_prefix ~ '^[0-9]{5}$')`)
  - `median_lat NUMERIC(9,6) NULL` — Median latitude across deduplicated, bounding-box-valid points (`NULL` if placeholder or `bbox_valid_point_count = 0`)
  - `median_lng NUMERIC(9,6) NULL` — Median longitude across deduplicated, bounding-box-valid points
  - `canonical_city TEXT NULL` — Deterministic modal city on deduplicated rows (`ORDER BY count DESC, city ASC`)
  - `canonical_state CHAR(2) NULL` — Deterministic modal state on deduplicated rows (`ORDER BY count DESC, state ASC`)
  - `dedup_point_count INTEGER NOT NULL DEFAULT 0` — Count of exact-deduplicated geolocation rows
  - `bbox_valid_point_count INTEGER NOT NULL DEFAULT 0` — Deduplicated points inside Brazil bounding box
  - `out_of_bbox_point_count INTEGER NOT NULL DEFAULT 0` — Deduplicated points excluded by bounding box
  - `has_city_ambiguity BOOLEAN NOT NULL` — `TRUE` when $>1$ city spelling existed (`8,556` prefixes)
  - `has_state_ambiguity BOOLEAN NOT NULL` — `TRUE` when $>1$ state existed (`8` prefixes)
  - `is_placeholder BOOLEAN NOT NULL` — `TRUE` for the `162` unmapped customer/seller prefixes

### 3.3 `core.customers`
- **Grain:** 1 row per order-scoped `customer_id` (`99,441` rows).
- **Primary Key:** `PRIMARY KEY (customer_id)` (preserves source-record key)
- **Foreign Keys:** `FOREIGN KEY (customer_zip_code_prefix) REFERENCES core.geolocation_by_zip(zip_code_prefix)` (100% enforced via the `162` placeholder rows)
- **Candidate Unique Constraints:** None beyond `customer_id`; `customer_unique_id` (`96,096` distinct) has a non-unique `INDEX` as persistent customer identity
- **Nullable Columns:** None
- **Relationships & Cardinality:** `1:1` with `core.orders` (on `customer_id`); `N:1` with `core.geolocation_by_zip`.
- **Columns & Types:**
  - `customer_id TEXT NOT NULL` — PK (source-record key)
  - `customer_unique_id TEXT NOT NULL` — Persistent customer identity (`INDEX`)
  - `customer_zip_code_prefix CHAR(5) NOT NULL` — FK (`CHECK (customer_zip_code_prefix ~ '^[0-9]{5}$')`)
  - `customer_city TEXT NOT NULL`
  - `customer_state CHAR(2) NOT NULL`

### 3.4 `core.sellers`
- **Grain:** 1 row per unique `seller_id` (`3,095` rows).
- **Primary Key:** `PRIMARY KEY (seller_id)`
- **Foreign Keys:** `FOREIGN KEY (seller_zip_code_prefix) REFERENCES core.geolocation_by_zip(zip_code_prefix)` (100% enforced)
- **Candidate Unique Constraints:** None beyond `seller_id`
- **Nullable Columns:** None
- **Relationships & Cardinality:** `1:N` parent to `core.order_items`; `N:1` with `core.geolocation_by_zip`.
- **Columns & Types:**
  - `seller_id TEXT NOT NULL` — PK
  - `seller_zip_code_prefix CHAR(5) NOT NULL` — FK (`CHECK (seller_zip_code_prefix ~ '^[0-9]{5}$')`)
  - `seller_city TEXT NOT NULL`
  - `seller_state CHAR(2) NOT NULL`

### 3.5 `core.products`
- **Grain:** 1 row per unique `product_id` (`32,951` rows).
- **Primary Key:** `PRIMARY KEY (product_id)`
- **Foreign Keys:** `FOREIGN KEY (product_category_name) REFERENCES core.product_categories(category_name_pt)` (nullable FK; 100% coverage for all non-null values)
- **Candidate Unique Constraints:** None beyond `product_id`
- **Nullable Columns:** `product_category_name` (610), `product_name_length` (610), `product_description_length` (610), `product_photos_qty` (610), `product_weight_g` (2), `product_length_cm` (2), `product_height_cm` (2), `product_width_cm` (2)
- **Relationships & Cardinality:** `N:1` optional child of `core.product_categories`; `1:N` parent to `core.order_items`.
- **Columns & Types:**
  - `product_id TEXT NOT NULL` — PK
  - `product_category_name TEXT NULL` — FK to `core.product_categories`
  - `product_name_length INTEGER NULL` — `CHECK (product_name_length >= 0)` (source: `product_name_lenght`)
  - `product_description_length INTEGER NULL` — `CHECK (product_description_length >= 0)` (source: `product_description_lenght`)
  - `product_photos_qty INTEGER NULL` — `CHECK (product_photos_qty >= 0)`
  - `product_weight_g INTEGER NULL` — `CHECK (product_weight_g >= 0)`
  - `product_length_cm INTEGER NULL` — `CHECK (product_length_cm > 0)`
  - `product_height_cm INTEGER NULL` — `CHECK (product_height_cm > 0)`
  - `product_width_cm INTEGER NULL` — `CHECK (product_width_cm > 0)`

### 3.6 `core.orders`
- **Grain:** 1 row per unique `order_id` (`99,441` rows).
- **Primary Key:** `PRIMARY KEY (order_id)`
- **Foreign Keys:** `FOREIGN KEY (customer_id) REFERENCES core.customers(customer_id)`
- **Candidate Unique Constraints:** `UNIQUE (customer_id)` (`1:1` per order)
- **Nullable Columns:** `order_approved_at` (160), `order_delivered_carrier_date` (1,783), `order_delivered_customer_date` (2,965)
- **Relationships & Cardinality:** `1:1` with `core.customers`; `1:N` parent to `core.order_items` (0..N), `core.order_payments` (0..N), `core.order_reviews` (0..N).
- **Columns & Types:**
  - `order_id TEXT NOT NULL` — PK
  - `customer_id TEXT NOT NULL` — UK, FK
  - `order_status TEXT NOT NULL` — `CHECK (order_status IN ('delivered','shipped','canceled','unavailable','invoiced','processing','created','approved'))`
  - `order_purchase_timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL`
  - `order_approved_at TIMESTAMP WITHOUT TIME ZONE NULL`
  - `order_delivered_carrier_date TIMESTAMP WITHOUT TIME ZONE NULL`
  - `order_delivered_customer_date TIMESTAMP WITHOUT TIME ZONE NULL`
  - `order_estimated_delivery_date TIMESTAMP WITHOUT TIME ZONE NOT NULL`
  - `has_chronological_anomaly BOOLEAN NOT NULL` — `TRUE` if any workflow timestamp inversion exists (1,382 orders)
  - `is_late_delivery BOOLEAN NOT NULL` — `TRUE` when `order_delivered_customer_date > order_estimated_delivery_date` (7,827 orders)
  - `is_canceled_with_delivery BOOLEAN NOT NULL` — `TRUE` when `order_status = 'canceled'` and delivery date is non-null (6 orders)
  - `is_delivered_missing_timestamps BOOLEAN NOT NULL` — `TRUE` when `order_status = 'delivered'` and any lifecycle timestamp is `NULL` (23 orders)
  - `is_sla_eligible BOOLEAN NOT NULL` — `TRUE` when `order_status = 'delivered'`, delivery date is non-null, and `NOT has_chronological_anomaly` (95,097 orders)

### 3.7 `core.order_items`
- **Grain:** 1 row per order line item `(order_id, order_item_id)` (`112,650` rows).
- **Primary Key:** `PRIMARY KEY (order_id, order_item_id)`
- **Foreign Keys:** `order_id` $\rightarrow$ `core.orders(order_id)`, `product_id` $\rightarrow$ `core.products(product_id)`, `seller_id` $\rightarrow$ `core.sellers(seller_id)`
- **Candidate Unique Constraints:** None beyond PK
- **Nullable Columns:** None
- **Relationships & Cardinality:** `N:1` child of `core.orders`, `core.products`, and `core.sellers`.
- **Columns & Types:**
  - `order_id TEXT NOT NULL` — PK, FK
  - `order_item_id INTEGER NOT NULL` — PK (`CHECK (order_item_id >= 1)`)
  - `product_id TEXT NOT NULL` — FK
  - `seller_id TEXT NOT NULL` — FK
  - `shipping_limit_date TIMESTAMP WITHOUT TIME ZONE NOT NULL`
  - `price NUMERIC(12,2) NOT NULL` — `CHECK (price > 0)`
  - `freight_value NUMERIC(12,2) NOT NULL` — `CHECK (freight_value >= 0)`

### 3.8 `core.order_payments`
- **Grain:** 1 row per payment tender sequence `(order_id, payment_sequential)` (`103,886` rows).
- **Primary Key:** `PRIMARY KEY (order_id, payment_sequential)`
- **Foreign Keys:** `FOREIGN KEY (order_id) REFERENCES core.orders(order_id)`
- **Candidate Unique Constraints:** None beyond PK
- **Nullable Columns:** None
- **Relationships & Cardinality:** `N:1` child of `core.orders`.
- **Columns & Types:**
  - `order_id TEXT NOT NULL` — PK, FK
  - `payment_sequential INTEGER NOT NULL` — PK (`CHECK (payment_sequential >= 1)`)
  - `payment_type TEXT NOT NULL` — `CHECK (payment_type IN ('credit_card','boleto','voucher','debit_card','not_defined'))`
  - `payment_installments INTEGER NOT NULL` — `CHECK (payment_installments >= 0)`
  - `payment_value NUMERIC(12,2) NOT NULL` — `CHECK (payment_value >= 0)`

### 3.9 `core.order_reviews`
- **Grain:** 1 row per `(review_id, order_id)` (`99,224` rows).
- **Primary Key:** `PRIMARY KEY (review_id, order_id)`
- **Foreign Keys:** `FOREIGN KEY (order_id) REFERENCES core.orders(order_id)`
- **Candidate Unique Constraints:** None beyond PK (`review_id` is indexed non-uniquely)
- **Nullable Columns:** `review_comment_title` (87,658), `review_comment_message` (58,274)
- **Relationships & Cardinality:** `N:1` child of `core.orders`.
- **Columns & Types:**
  - `review_id TEXT NOT NULL` — PK (`INDEX`)
  - `order_id TEXT NOT NULL` — PK, FK
  - `review_score SMALLINT NOT NULL` — `CHECK (review_score BETWEEN 1 AND 5)`
  - `review_comment_title TEXT NULL`
  - `review_comment_message TEXT NULL`
  - `review_creation_date TIMESTAMP WITHOUT TIME ZONE NOT NULL`
  - `review_answer_timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL`
  - `has_answer_before_creation BOOLEAN NOT NULL` — `TRUE` when `review_answer_timestamp < review_creation_date` (0 observed rows)
