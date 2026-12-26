-- ============================================================================
-- RetailPulse Phase 2 — Normalized 3NF Relational Schema (`core` Schema)
-- ============================================================================
-- Approved Phase 1B Decisions Implemented:
--   1. `core.geolocation_by_zip`: median coordinates after exact duplicate
--      removal + Brazil bounding-box screening, deterministic modal city/state,
--      ambiguity flags, NULL coordinates for out-of-box prefixes, and 162
--      nullable placeholder rows for referenced-but-unmapped customer/seller zips.
--   2. `core.product_categories`: all 73 observed non-null categories (71
--      translated + 2 untranslated with category_name_en = NULL).
--   3. `core.customers`: `customer_id` PK (source-record key) + non-unique
--      indexed `customer_unique_id` (persistent customer identity).
--   4. `core.order_reviews`: composite PK `(review_id, order_id)`.
--   5. Timestamps stored as TIMESTAMP WITHOUT TIME ZONE without timezone
--      assumptions, preserving anomalies via explicit quality flags.
--   6. Valid zero-value business rows retained (`freight_value = 0`,
--      `payment_value = 0`, `payment_installments = 0`, `product_weight_g = 0`,
--      `payment_type = 'not_defined'`).
-- ============================================================================

CREATE TABLE IF NOT EXISTS core.etl_runs (
    run_id BIGSERIAL PRIMARY KEY,
    raw_signature CHAR(64) NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('STARTED', 'SUCCEEDED', 'FAILED')),
    summary_json JSONB NULL,
    error_message TEXT NULL,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_core_etl_runs_status_time
    ON core.etl_runs (status, executed_at DESC);

-- 1. Product Categories (Grain: 1 row per observed Portuguese category_name_pt)
CREATE TABLE IF NOT EXISTS core.product_categories (
    category_name_pt TEXT PRIMARY KEY,
    category_name_en TEXT NULL UNIQUE,
    is_translation_missing BOOLEAN NOT NULL
);

-- 2. Geolocation by Zip Prefix (Grain: 1 row per 5-char zip_code_prefix)
CREATE TABLE IF NOT EXISTS core.geolocation_by_zip (
    zip_code_prefix CHAR(5) PRIMARY KEY CHECK (zip_code_prefix ~ '^[0-9]{5}$'),
    median_lat NUMERIC(9, 6) NULL,
    median_lng NUMERIC(9, 6) NULL,
    canonical_city TEXT NULL,
    canonical_state CHAR(2) NULL CHECK (canonical_state IS NULL OR char_length(canonical_state) = 2),
    dedup_point_count INTEGER NOT NULL DEFAULT 0 CHECK (dedup_point_count >= 0),
    bbox_valid_point_count INTEGER NOT NULL DEFAULT 0 CHECK (bbox_valid_point_count >= 0),
    out_of_bbox_point_count INTEGER NOT NULL DEFAULT 0 CHECK (out_of_bbox_point_count >= 0),
    has_city_ambiguity BOOLEAN NOT NULL,
    has_state_ambiguity BOOLEAN NOT NULL,
    is_placeholder BOOLEAN NOT NULL
);

-- 3. Customers (Grain: 1 row per order-scoped customer_id)
CREATE TABLE IF NOT EXISTS core.customers (
    customer_id TEXT PRIMARY KEY,
    customer_unique_id TEXT NOT NULL,
    customer_zip_code_prefix CHAR(5) NOT NULL
        REFERENCES core.geolocation_by_zip (zip_code_prefix)
        CHECK (customer_zip_code_prefix ~ '^[0-9]{5}$'),
    customer_city TEXT NOT NULL,
    customer_state CHAR(2) NOT NULL CHECK (char_length(customer_state) = 2)
);

CREATE INDEX IF NOT EXISTS idx_core_customers_unique_id
    ON core.customers (customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_core_customers_zip
    ON core.customers (customer_zip_code_prefix);

-- 4. Sellers (Grain: 1 row per seller_id)
CREATE TABLE IF NOT EXISTS core.sellers (
    seller_id TEXT PRIMARY KEY,
    seller_zip_code_prefix CHAR(5) NOT NULL
        REFERENCES core.geolocation_by_zip (zip_code_prefix)
        CHECK (seller_zip_code_prefix ~ '^[0-9]{5}$'),
    seller_city TEXT NOT NULL,
    seller_state CHAR(2) NOT NULL CHECK (char_length(seller_state) = 2)
);

CREATE INDEX IF NOT EXISTS idx_core_sellers_zip
    ON core.sellers (seller_zip_code_prefix);

-- 5. Products (Grain: 1 row per product_id)
CREATE TABLE IF NOT EXISTS core.products (
    product_id TEXT PRIMARY KEY,
    product_category_name TEXT NULL
        REFERENCES core.product_categories (category_name_pt),
    product_name_length INTEGER NULL CHECK (product_name_length >= 0),
    product_description_length INTEGER NULL CHECK (product_description_length >= 0),
    product_photos_qty INTEGER NULL CHECK (product_photos_qty >= 0),
    product_weight_g INTEGER NULL CHECK (product_weight_g >= 0),
    product_length_cm INTEGER NULL CHECK (product_length_cm > 0),
    product_height_cm INTEGER NULL CHECK (product_height_cm > 0),
    product_width_cm INTEGER NULL CHECK (product_width_cm > 0)
);

CREATE INDEX IF NOT EXISTS idx_core_products_category
    ON core.products (product_category_name);

-- 6. Orders (Grain: 1 row per order_id; 1:1 with core.customers.customer_id)
CREATE TABLE IF NOT EXISTS core.orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL UNIQUE
        REFERENCES core.customers (customer_id),
    order_status TEXT NOT NULL CHECK (
        order_status IN (
            'delivered',
            'shipped',
            'canceled',
            'unavailable',
            'invoiced',
            'processing',
            'created',
            'approved'
        )
    ),
    order_purchase_timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    order_approved_at TIMESTAMP WITHOUT TIME ZONE NULL,
    order_delivered_carrier_date TIMESTAMP WITHOUT TIME ZONE NULL,
    order_delivered_customer_date TIMESTAMP WITHOUT TIME ZONE NULL,
    order_estimated_delivery_date TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    has_chronological_anomaly BOOLEAN NOT NULL,
    is_late_delivery BOOLEAN NOT NULL,
    is_canceled_with_delivery BOOLEAN NOT NULL,
    is_delivered_missing_timestamps BOOLEAN NOT NULL,
    is_sla_eligible BOOLEAN NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_core_orders_status
    ON core.orders (order_status);
CREATE INDEX IF NOT EXISTS idx_core_orders_purchase_ts
    ON core.orders (order_purchase_timestamp);

-- 7. Order Items (Grain: 1 row per (order_id, order_item_id))
CREATE TABLE IF NOT EXISTS core.order_items (
    order_id TEXT NOT NULL REFERENCES core.orders (order_id),
    order_item_id INTEGER NOT NULL CHECK (order_item_id >= 1),
    product_id TEXT NOT NULL REFERENCES core.products (product_id),
    seller_id TEXT NOT NULL REFERENCES core.sellers (seller_id),
    shipping_limit_date TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    price NUMERIC(12, 2) NOT NULL CHECK (price > 0),
    freight_value NUMERIC(12, 2) NOT NULL CHECK (freight_value >= 0),
    PRIMARY KEY (order_id, order_item_id)
);

CREATE INDEX IF NOT EXISTS idx_core_order_items_product_id
    ON core.order_items (product_id);
CREATE INDEX IF NOT EXISTS idx_core_order_items_seller_id
    ON core.order_items (seller_id);

-- 8. Order Payments (Grain: 1 row per (order_id, payment_sequential))
CREATE TABLE IF NOT EXISTS core.order_payments (
    order_id TEXT NOT NULL REFERENCES core.orders (order_id),
    payment_sequential INTEGER NOT NULL CHECK (payment_sequential >= 1),
    payment_type TEXT NOT NULL CHECK (
        payment_type IN ('credit_card', 'boleto', 'voucher', 'debit_card', 'not_defined')
    ),
    payment_installments INTEGER NOT NULL CHECK (payment_installments >= 0),
    payment_value NUMERIC(12, 2) NOT NULL CHECK (payment_value >= 0),
    PRIMARY KEY (order_id, payment_sequential)
);

CREATE INDEX IF NOT EXISTS idx_core_order_payments_type
    ON core.order_payments (payment_type);

-- 9. Order Reviews (Grain: 1 row per (review_id, order_id))
CREATE TABLE IF NOT EXISTS core.order_reviews (
    review_id TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES core.orders (order_id),
    review_score SMALLINT NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    review_comment_title TEXT NULL,
    review_comment_message TEXT NULL,
    review_creation_date TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    review_answer_timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    has_answer_before_creation BOOLEAN NOT NULL,
    PRIMARY KEY (review_id, order_id)
);

CREATE INDEX IF NOT EXISTS idx_core_order_reviews_review_id
    ON core.order_reviews (review_id);
CREATE INDEX IF NOT EXISTS idx_core_order_reviews_order_id
    ON core.order_reviews (order_id);
