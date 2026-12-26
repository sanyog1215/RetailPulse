-- ============================================================================
-- RetailPulse Phase 2 — Raw Staging Layer DDL (`raw` Schema)
-- ============================================================================
-- Design Principles:
--   1. Preserve exact original CSV column names (including source spellings
--      such as `product_name_lenght` and `product_description_lenght`).
--   2. Store all source columns as TEXT to preserve leading zeros, raw
--      formatting, and original duplicates without silent coercion.
--   3. Track ingestion audit metadata on every row and in `raw.ingestion_runs`
--      for reproducible, idempotent, version-safe ingestion.
-- ============================================================================

CREATE TABLE IF NOT EXISTS raw.ingestion_runs (
    run_id BIGSERIAL PRIMARY KEY,
    dataset_name TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    source_sha256 CHAR(64) NOT NULL,
    expected_row_count BIGINT NOT NULL CHECK (expected_row_count >= 0),
    rows_ingested BIGINT NOT NULL CHECK (rows_ingested >= 0),
    status TEXT NOT NULL CHECK (status IN ('STARTED', 'SUCCEEDED', 'FAILED')),
    error_message TEXT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_raw_ingestion_runs_dataset_status
    ON raw.ingestion_runs (dataset_name, status, ingested_at DESC);

CREATE TABLE IF NOT EXISTS raw.olist_customers_dataset (
    customer_id TEXT,
    customer_unique_id TEXT,
    customer_zip_code_prefix TEXT,
    customer_city TEXT,
    customer_state TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_geolocation_dataset (
    geolocation_zip_code_prefix TEXT,
    geolocation_lat TEXT,
    geolocation_lng TEXT,
    geolocation_city TEXT,
    geolocation_state TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_order_items_dataset (
    order_id TEXT,
    order_item_id TEXT,
    product_id TEXT,
    seller_id TEXT,
    shipping_limit_date TEXT,
    price TEXT,
    freight_value TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_order_payments_dataset (
    order_id TEXT,
    payment_sequential TEXT,
    payment_type TEXT,
    payment_installments TEXT,
    payment_value TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_order_reviews_dataset (
    review_id TEXT,
    order_id TEXT,
    review_score TEXT,
    review_comment_title TEXT,
    review_comment_message TEXT,
    review_creation_date TEXT,
    review_answer_timestamp TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_orders_dataset (
    order_id TEXT,
    customer_id TEXT,
    order_status TEXT,
    order_purchase_timestamp TEXT,
    order_approved_at TEXT,
    order_delivered_carrier_date TEXT,
    order_delivered_customer_date TEXT,
    order_estimated_delivery_date TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_products_dataset (
    product_id TEXT,
    product_category_name TEXT,
    product_name_lenght TEXT,
    product_description_lenght TEXT,
    product_photos_qty TEXT,
    product_weight_g TEXT,
    product_length_cm TEXT,
    product_height_cm TEXT,
    product_width_cm TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.olist_sellers_dataset (
    seller_id TEXT,
    seller_zip_code_prefix TEXT,
    seller_city TEXT,
    seller_state TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);

CREATE TABLE IF NOT EXISTS raw.product_category_name_translation (
    product_category_name TEXT,
    product_category_name_english TEXT,
    _source_filename TEXT NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _source_row_number BIGINT NOT NULL,
    _ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (_source_sha256, _source_row_number)
);
