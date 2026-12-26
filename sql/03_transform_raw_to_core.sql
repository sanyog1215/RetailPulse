-- ============================================================================
-- RetailPulse Phase 2 — Idempotent SQL Transformations (`raw` -> `core`)
-- ============================================================================
-- Notes:
--   - Executed inside an explicit transaction by `retailpulse.etl`.
--   - Uses `ON CONFLICT DO NOTHING` on immutable primary keys so repeated runs
--     on unchanged `raw` data never duplicate or overwrite existing rows.
-- ============================================================================

-- 1. Product Categories (71 translated + 2 observed untranslated categories)
INSERT INTO core.product_categories (
    category_name_pt,
    category_name_en,
    is_translation_missing
)
SELECT
    BTRIM(product_category_name) AS category_name_pt,
    NULLIF(BTRIM(product_category_name_english), '') AS category_name_en,
    (NULLIF(BTRIM(product_category_name_english), '') IS NULL) AS is_translation_missing
FROM raw.product_category_name_translation
WHERE NULLIF(BTRIM(product_category_name), '') IS NOT NULL
ON CONFLICT (category_name_pt) DO NOTHING;

INSERT INTO core.product_categories (
    category_name_pt,
    category_name_en,
    is_translation_missing
)
SELECT DISTINCT
    BTRIM(p.product_category_name) AS category_name_pt,
    NULL::TEXT AS category_name_en,
    TRUE AS is_translation_missing
FROM raw.olist_products_dataset p
WHERE NULLIF(BTRIM(p.product_category_name), '') IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM core.product_categories pc
      WHERE pc.category_name_pt = BTRIM(p.product_category_name)
  )
ON CONFLICT (category_name_pt) DO NOTHING;

-- 2. Geolocation by Zip Prefix
--    Step 2a: Exact duplicate removal, Brazil bounding-box screening,
--             median coordinates, and deterministic modal city/state.
WITH dedup_geo AS (
    SELECT DISTINCT
        BTRIM(geolocation_zip_code_prefix) AS zip_code_prefix,
        geolocation_lat::DOUBLE PRECISION AS lat,
        geolocation_lng::DOUBLE PRECISION AS lng,
        BTRIM(geolocation_city) AS city,
        BTRIM(geolocation_state) AS state
    FROM raw.olist_geolocation_dataset
),
screened_geo AS (
    SELECT
        zip_code_prefix,
        lat,
        lng,
        city,
        state,
        (lat BETWEEN -34.0 AND 5.5 AND lng BETWEEN -74.5 AND -28.5) AS in_bbox
    FROM dedup_geo
),
city_ranks AS (
    SELECT
        zip_code_prefix,
        city,
        ROW_NUMBER() OVER (
            PARTITION BY zip_code_prefix
            ORDER BY COUNT(*) DESC, city ASC
        ) AS rn
    FROM dedup_geo
    GROUP BY zip_code_prefix, city
),
state_ranks AS (
    SELECT
        zip_code_prefix,
        state,
        ROW_NUMBER() OVER (
            PARTITION BY zip_code_prefix
            ORDER BY COUNT(*) DESC, state ASC
        ) AS rn
    FROM dedup_geo
    GROUP BY zip_code_prefix, state
),
agg_geo AS (
    SELECT
        s.zip_code_prefix::CHAR(5) AS zip_code_prefix,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY s.lat) FILTER (WHERE s.in_bbox))::NUMERIC,
            6
        )::NUMERIC(9, 6) AS median_lat,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY s.lng) FILTER (WHERE s.in_bbox))::NUMERIC,
            6
        )::NUMERIC(9, 6) AS median_lng,
        COUNT(*)::INTEGER AS dedup_point_count,
        COUNT(*) FILTER (WHERE s.in_bbox)::INTEGER AS bbox_valid_point_count,
        COUNT(*) FILTER (WHERE NOT s.in_bbox)::INTEGER AS out_of_bbox_point_count,
        (COUNT(DISTINCT s.city) > 1) AS has_city_ambiguity,
        (COUNT(DISTINCT s.state) > 1) AS has_state_ambiguity
    FROM screened_geo s
    GROUP BY s.zip_code_prefix
)
INSERT INTO core.geolocation_by_zip (
    zip_code_prefix,
    median_lat,
    median_lng,
    canonical_city,
    canonical_state,
    dedup_point_count,
    bbox_valid_point_count,
    out_of_bbox_point_count,
    has_city_ambiguity,
    has_state_ambiguity,
    is_placeholder
)
SELECT
    a.zip_code_prefix,
    a.median_lat,
    a.median_lng,
    cr.city AS canonical_city,
    sr.state::CHAR(2) AS canonical_state,
    a.dedup_point_count,
    a.bbox_valid_point_count,
    a.out_of_bbox_point_count,
    a.has_city_ambiguity,
    a.has_state_ambiguity,
    FALSE AS is_placeholder
FROM agg_geo a
JOIN city_ranks cr
  ON cr.zip_code_prefix = a.zip_code_prefix AND cr.rn = 1
JOIN state_ranks sr
  ON sr.zip_code_prefix = a.zip_code_prefix AND sr.rn = 1
ON CONFLICT (zip_code_prefix) DO NOTHING;

--    Step 2b: Placeholder records for referenced-but-unmapped customer/seller zips
WITH referenced_zips AS (
    SELECT BTRIM(customer_zip_code_prefix) AS zip_code_prefix
    FROM raw.olist_customers_dataset
    UNION
    SELECT BTRIM(seller_zip_code_prefix) AS zip_code_prefix
    FROM raw.olist_sellers_dataset
)
INSERT INTO core.geolocation_by_zip (
    zip_code_prefix,
    median_lat,
    median_lng,
    canonical_city,
    canonical_state,
    dedup_point_count,
    bbox_valid_point_count,
    out_of_bbox_point_count,
    has_city_ambiguity,
    has_state_ambiguity,
    is_placeholder
)
SELECT
    rz.zip_code_prefix::CHAR(5),
    NULL,
    NULL,
    NULL,
    NULL,
    0,
    0,
    0,
    FALSE,
    FALSE,
    TRUE
FROM referenced_zips rz
WHERE NOT EXISTS (
    SELECT 1
    FROM core.geolocation_by_zip gz
    WHERE gz.zip_code_prefix = rz.zip_code_prefix::CHAR(5)
)
ON CONFLICT (zip_code_prefix) DO NOTHING;

-- 3. Customers
INSERT INTO core.customers (
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
)
SELECT
    BTRIM(customer_id),
    BTRIM(customer_unique_id),
    BTRIM(customer_zip_code_prefix)::CHAR(5),
    BTRIM(customer_city),
    BTRIM(customer_state)::CHAR(2)
FROM raw.olist_customers_dataset
ON CONFLICT (customer_id) DO NOTHING;

-- 4. Sellers
INSERT INTO core.sellers (
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
)
SELECT
    BTRIM(seller_id),
    BTRIM(seller_zip_code_prefix)::CHAR(5),
    BTRIM(seller_city),
    BTRIM(seller_state)::CHAR(2)
FROM raw.olist_sellers_dataset
ON CONFLICT (seller_id) DO NOTHING;

-- 5. Products (preserving source typos product_name_lenght/product_description_lenght in mapping)
INSERT INTO core.products (
    product_id,
    product_category_name,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
)
SELECT
    BTRIM(product_id),
    NULLIF(BTRIM(product_category_name), ''),
    NULLIF(BTRIM(product_name_lenght), '')::INTEGER,
    NULLIF(BTRIM(product_description_lenght), '')::INTEGER,
    NULLIF(BTRIM(product_photos_qty), '')::INTEGER,
    NULLIF(BTRIM(product_weight_g), '')::INTEGER,
    NULLIF(BTRIM(product_length_cm), '')::INTEGER,
    NULLIF(BTRIM(product_height_cm), '')::INTEGER,
    NULLIF(BTRIM(product_width_cm), '')::INTEGER
FROM raw.olist_products_dataset
ON CONFLICT (product_id) DO NOTHING;

-- 6. Orders (preserving naive TIMESTAMP WITHOUT TIME ZONE + explicit quality flags)
WITH typed_orders AS (
    SELECT
        BTRIM(order_id) AS order_id,
        BTRIM(customer_id) AS customer_id,
        BTRIM(order_status) AS order_status,
        BTRIM(order_purchase_timestamp)::TIMESTAMP WITHOUT TIME ZONE AS purchase_ts,
        NULLIF(BTRIM(order_approved_at), '')::TIMESTAMP WITHOUT TIME ZONE AS approved_ts,
        NULLIF(BTRIM(order_delivered_carrier_date), '')::TIMESTAMP WITHOUT TIME ZONE AS carrier_ts,
        NULLIF(BTRIM(order_delivered_customer_date), '')::TIMESTAMP WITHOUT TIME ZONE AS delivered_ts,
        BTRIM(order_estimated_delivery_date)::TIMESTAMP WITHOUT TIME ZONE AS estimated_ts
    FROM raw.olist_orders_dataset
),
flagged_orders AS (
    SELECT
        order_id,
        customer_id,
        order_status,
        purchase_ts,
        approved_ts,
        carrier_ts,
        delivered_ts,
        estimated_ts,
        (
            (approved_ts IS NOT NULL AND purchase_ts > approved_ts)
            OR (carrier_ts IS NOT NULL AND purchase_ts > carrier_ts)
            OR (delivered_ts IS NOT NULL AND purchase_ts > delivered_ts)
            OR (approved_ts IS NOT NULL AND carrier_ts IS NOT NULL AND approved_ts > carrier_ts)
            OR (approved_ts IS NOT NULL AND delivered_ts IS NOT NULL AND approved_ts > delivered_ts)
            OR (carrier_ts IS NOT NULL AND delivered_ts IS NOT NULL AND carrier_ts > delivered_ts)
        ) AS has_chronological_anomaly,
        (delivered_ts IS NOT NULL AND delivered_ts > estimated_ts) AS is_late_delivery,
        (order_status = 'canceled' AND delivered_ts IS NOT NULL) AS is_canceled_with_delivery,
        (
            order_status = 'delivered'
            AND (approved_ts IS NULL OR carrier_ts IS NULL OR delivered_ts IS NULL)
        ) AS is_delivered_missing_timestamps
    FROM typed_orders
)
INSERT INTO core.orders (
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp,
    order_approved_at,
    order_delivered_carrier_date,
    order_delivered_customer_date,
    order_estimated_delivery_date,
    has_chronological_anomaly,
    is_late_delivery,
    is_canceled_with_delivery,
    is_delivered_missing_timestamps,
    is_sla_eligible
)
SELECT
    order_id,
    customer_id,
    order_status,
    purchase_ts,
    approved_ts,
    carrier_ts,
    delivered_ts,
    estimated_ts,
    has_chronological_anomaly,
    is_late_delivery,
    is_canceled_with_delivery,
    is_delivered_missing_timestamps,
    (
        order_status = 'delivered'
        AND delivered_ts IS NOT NULL
        AND NOT has_chronological_anomaly
    ) AS is_sla_eligible
FROM flagged_orders
ON CONFLICT (order_id) DO NOTHING;

-- 7. Order Items
INSERT INTO core.order_items (
    order_id,
    order_item_id,
    product_id,
    seller_id,
    shipping_limit_date,
    price,
    freight_value
)
SELECT
    BTRIM(order_id),
    BTRIM(order_item_id)::INTEGER,
    BTRIM(product_id),
    BTRIM(seller_id),
    BTRIM(shipping_limit_date)::TIMESTAMP WITHOUT TIME ZONE,
    BTRIM(price)::NUMERIC(12, 2),
    BTRIM(freight_value)::NUMERIC(12, 2)
FROM raw.olist_order_items_dataset
ON CONFLICT (order_id, order_item_id) DO NOTHING;

-- 8. Order Payments
INSERT INTO core.order_payments (
    order_id,
    payment_sequential,
    payment_type,
    payment_installments,
    payment_value
)
SELECT
    BTRIM(order_id),
    BTRIM(payment_sequential)::INTEGER,
    BTRIM(payment_type),
    BTRIM(payment_installments)::INTEGER,
    BTRIM(payment_value)::NUMERIC(12, 2)
FROM raw.olist_order_payments_dataset
ON CONFLICT (order_id, payment_sequential) DO NOTHING;

-- 9. Order Reviews
INSERT INTO core.order_reviews (
    review_id,
    order_id,
    review_score,
    review_comment_title,
    review_comment_message,
    review_creation_date,
    review_answer_timestamp,
    has_answer_before_creation
)
SELECT
    BTRIM(review_id),
    BTRIM(order_id),
    BTRIM(review_score)::SMALLINT,
    NULLIF(review_comment_title, ''),
    NULLIF(review_comment_message, ''),
    BTRIM(review_creation_date)::TIMESTAMP WITHOUT TIME ZONE,
    BTRIM(review_answer_timestamp)::TIMESTAMP WITHOUT TIME ZONE,
    (
        BTRIM(review_answer_timestamp)::TIMESTAMP WITHOUT TIME ZONE
        < BTRIM(review_creation_date)::TIMESTAMP WITHOUT TIME ZONE
    ) AS has_answer_before_creation
FROM raw.olist_order_reviews_dataset
ON CONFLICT (review_id, order_id) DO NOTHING;
