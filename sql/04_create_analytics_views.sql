-- ============================================================================
-- RetailPulse Phase 3 — Advanced SQL Analytics Layer (`analytics` Schema)
-- ============================================================================
-- Principles:
--   1. Ordinary PostgreSQL views (zero stale-cache risk; fast over indexed core).
--   2. Explicit grain on every view; zero unaggregated item-payment/review joins.
--   3. Merchandise value, freight value, GMV, and payment value stay distinct.
--   4. Multi-seller orders never attribute order-level reviews to every seller.
--   5. Delivery SLA metrics explicitly disclose denominators and exclusions.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Base Grain-Locked Fact Views
-- ----------------------------------------------------------------------------

-- Grain: 1 row per (order_id, order_item_id) [112,650 rows]
CREATE OR REPLACE VIEW analytics.fact_order_items AS
SELECT
    oi.order_id,
    oi.order_item_id,
    oi.product_id,
    oi.seller_id,
    o.customer_id,
    c.customer_unique_id,
    o.order_status,
    o.order_purchase_timestamp,
    oi.shipping_limit_date,
    oi.price AS merchandise_value,
    oi.freight_value,
    (oi.price + oi.freight_value)::NUMERIC(12, 2) AS item_gmv
FROM core.order_items oi
JOIN core.orders o ON o.order_id = oi.order_id
JOIN core.customers c ON c.customer_id = o.customer_id;

-- Grain: 1 row per (order_id, payment_sequential) [103,886 rows]
CREATE OR REPLACE VIEW analytics.fact_order_payments AS
SELECT
    op.order_id,
    op.payment_sequential,
    o.customer_id,
    c.customer_unique_id,
    o.order_status,
    o.order_purchase_timestamp,
    op.payment_type,
    op.payment_installments,
    op.payment_value
FROM core.order_payments op
JOIN core.orders o ON o.order_id = op.order_id
JOIN core.customers c ON c.customer_id = o.customer_id;

-- Grain: 1 row per (review_id, order_id) [99,224 rows]
CREATE OR REPLACE VIEW analytics.fact_order_reviews AS
WITH order_sellers AS (
    SELECT
        order_id,
        COUNT(DISTINCT seller_id) AS distinct_seller_count
    FROM core.order_items
    GROUP BY order_id
)
SELECT
    r.review_id,
    r.order_id,
    o.customer_id,
    c.customer_unique_id,
    o.order_status,
    o.order_purchase_timestamp,
    r.review_score,
    r.review_comment_title,
    r.review_comment_message,
    r.review_creation_date,
    r.review_answer_timestamp,
    r.has_answer_before_creation,
    COALESCE(os.distinct_seller_count, 0) AS order_distinct_seller_count,
    (COALESCE(os.distinct_seller_count, 0) > 1) AS is_multi_seller_order
FROM core.order_reviews r
JOIN core.orders o ON o.order_id = r.order_id
JOIN core.customers c ON c.customer_id = o.customer_id
LEFT JOIN order_sellers os ON os.order_id = r.order_id;

-- ----------------------------------------------------------------------------
-- MODULE 1 — FINANCIAL INTELLIGENCE (Grain: 1 row per order_id [99,441 rows])
-- ----------------------------------------------------------------------------

CREATE OR REPLACE VIEW analytics.v_order_financials AS
WITH item_agg AS (
    SELECT
        order_id,
        COUNT(*) AS item_count,
        COUNT(DISTINCT seller_id) AS distinct_seller_count,
        SUM(price)::NUMERIC(12, 2) AS merchandise_value,
        SUM(freight_value)::NUMERIC(12, 2) AS freight_value,
        SUM(price + freight_value)::NUMERIC(12, 2) AS gmv
    FROM core.order_items
    GROUP BY order_id
),
pay_agg AS (
    SELECT
        order_id,
        COUNT(*) AS payment_row_count,
        SUM(payment_value)::NUMERIC(12, 2) AS payment_value,
        BOOL_OR(payment_type = 'voucher') AS has_voucher_payment,
        BOOL_OR(payment_type = 'not_defined') AS has_not_defined_payment
    FROM core.order_payments
    GROUP BY order_id
),
combined AS (
    SELECT
        o.order_id,
        o.customer_id,
        c.customer_unique_id,
        o.order_status,
        o.order_purchase_timestamp,
        COALESCE(i.item_count, 0) AS item_count,
        COALESCE(i.distinct_seller_count, 0) AS distinct_seller_count,
        (COALESCE(i.distinct_seller_count, 0) > 1) AS is_multi_seller_order,
        COALESCE(p.payment_row_count, 0) AS payment_row_count,
        COALESCE(p.has_voucher_payment, FALSE) AS has_voucher_payment,
        COALESCE(p.has_not_defined_payment, FALSE) AS has_not_defined_payment,
        COALESCE(i.merchandise_value, 0.00)::NUMERIC(12, 2) AS merchandise_value,
        COALESCE(i.freight_value, 0.00)::NUMERIC(12, 2) AS freight_value,
        COALESCE(i.gmv, 0.00)::NUMERIC(12, 2) AS gmv,
        COALESCE(p.payment_value, 0.00)::NUMERIC(12, 2) AS payment_value,
        (COALESCE(p.payment_value, 0.00) - COALESCE(i.gmv, 0.00))::NUMERIC(12, 2) AS reconciliation_variance
    FROM core.orders o
    JOIN core.customers c ON c.customer_id = o.customer_id
    LEFT JOIN item_agg i ON i.order_id = o.order_id
    LEFT JOIN pay_agg p ON p.order_id = o.order_id
)
SELECT
    *,
    ABS(reconciliation_variance)::NUMERIC(12, 2) AS abs_reconciliation_variance,
    (ABS(reconciliation_variance) > 0.05) AS has_significant_discrepancy,
    CASE
        WHEN ABS(reconciliation_variance) <= 0.05 THEN 'MATCHED'
        WHEN item_count = 0 AND payment_row_count > 0 THEN 'ITEMLESS_WITH_PAYMENT'
        WHEN item_count > 0 AND payment_row_count = 0 THEN 'PAYMENTLESS_WITH_ITEMS'
        WHEN reconciliation_variance > 0.05 THEN 'PAYMENT_EXCEEDS_GMV'
        ELSE 'GMV_EXCEEDS_PAYMENT'
    END AS discrepancy_category
FROM combined;

-- Grain: 1 row per order_id [99,441 rows] (combines order delivery + financials)
CREATE OR REPLACE VIEW analytics.fact_orders AS
SELECT
    vf.order_id,
    vf.customer_id,
    vf.customer_unique_id,
    c.customer_zip_code_prefix,
    c.customer_city,
    c.customer_state,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    o.has_chronological_anomaly,
    o.is_late_delivery,
    o.is_canceled_with_delivery,
    o.is_delivered_missing_timestamps,
    o.is_sla_eligible,
    CASE
        WHEN o.is_sla_eligible
        THEN ROUND((EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400.0)::NUMERIC, 2)
        ELSE NULL
    END AS actual_delivery_days,
    CASE
        WHEN o.is_sla_eligible
        THEN ROUND((EXTRACT(EPOCH FROM (o.order_estimated_delivery_date - o.order_purchase_timestamp)) / 86400.0)::NUMERIC, 2)
        ELSE NULL
    END AS estimated_delivery_days,
    CASE
        WHEN o.is_sla_eligible
        THEN ROUND((EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_estimated_delivery_date)) / 86400.0)::NUMERIC, 2)
        ELSE NULL
    END AS delivery_variance_days,
    vf.item_count,
    vf.distinct_seller_count,
    vf.is_multi_seller_order,
    vf.payment_row_count,
    vf.merchandise_value,
    vf.freight_value,
    vf.gmv,
    vf.payment_value,
    vf.reconciliation_variance,
    vf.has_significant_discrepancy,
    vf.discrepancy_category
FROM core.orders o
JOIN core.customers c ON c.customer_id = o.customer_id
JOIN analytics.v_order_financials vf ON vf.order_id = o.order_id;

-- ----------------------------------------------------------------------------
-- MODULE 2 — CUSTOMER INTELLIGENCE (Grain: 1 row per customer_unique_id [96,096])
-- Reference date = MAX(order_purchase_timestamp)::DATE across core.orders (2018-10-17).
-- Monetary value = SUM(gmv) across all placed orders (with realized_gmv also exposed).
-- ----------------------------------------------------------------------------

CREATE OR REPLACE VIEW analytics.v_customer_rfm AS
WITH ref_horizon AS (
    SELECT MAX(order_purchase_timestamp)::DATE AS reference_date
    FROM core.orders
),
cust_agg AS (
    SELECT
        vf.customer_unique_id,
        MIN(vf.order_purchase_timestamp) AS first_purchase_timestamp,
        MAX(vf.order_purchase_timestamp) AS last_purchase_timestamp,
        COUNT(*) AS frequency,
        COUNT(*) FILTER (WHERE vf.order_status NOT IN ('canceled', 'unavailable')) AS realized_order_count,
        SUM(vf.merchandise_value)::NUMERIC(14, 2) AS total_merchandise_value,
        SUM(vf.freight_value)::NUMERIC(14, 2) AS total_freight_value,
        SUM(vf.gmv)::NUMERIC(14, 2) AS monetary_value,
        COALESCE(SUM(vf.gmv) FILTER (WHERE vf.order_status NOT IN ('canceled', 'unavailable')), 0.00)::NUMERIC(14, 2) AS realized_gmv,
        SUM(vf.payment_value)::NUMERIC(14, 2) AS total_payment_value
    FROM analytics.v_order_financials vf
    GROUP BY vf.customer_unique_id
),
scored AS (
    SELECT
        ca.*,
        rh.reference_date,
        (rh.reference_date - ca.last_purchase_timestamp::DATE) AS recency_days,
        (ca.frequency >= 2) AS is_repeat_customer,
        -- Higher r_score = more recent (smaller recency_days)
        NTILE(5) OVER (ORDER BY (rh.reference_date - ca.last_purchase_timestamp::DATE) DESC, ca.customer_unique_id ASC) AS r_score,
        -- Discrete frequency tiers prevent arbitrary NTILE tie-splitting across 96.88% 1-order customers
        CASE
            WHEN ca.frequency = 1 THEN 1
            WHEN ca.frequency = 2 THEN 3
            WHEN ca.frequency = 3 THEN 4
            ELSE 5
        END AS f_score,
        NTILE(5) OVER (ORDER BY ca.monetary_value ASC, ca.customer_unique_id ASC) AS m_score,
        ROW_NUMBER() OVER (ORDER BY ca.monetary_value DESC, ca.customer_unique_id ASC) AS revenue_rank,
        ROUND(
            (ca.monetary_value * 100.0 / NULLIF(SUM(ca.monetary_value) OVER (), 0))::NUMERIC,
            6
        ) AS revenue_share_pct,
        ROUND(
            (SUM(ca.monetary_value) OVER (ORDER BY ca.monetary_value DESC, ca.customer_unique_id ASC)
             * 100.0 / NULLIF(SUM(ca.monetary_value) OVER (), 0))::NUMERIC,
            4
        ) AS cumulative_revenue_share_pct
    FROM cust_agg ca
    CROSS JOIN ref_horizon rh
)
SELECT
    *,
    (r_score * 100 + f_score * 10 + m_score) AS rfm_cell,
    CASE
        WHEN frequency >= 2 AND r_score >= 4 AND m_score >= 4 THEN 'Champions (Repeat High-Value)'
        WHEN frequency >= 2 AND r_score >= 3 THEN 'Loyal Repeat Buyers'
        WHEN frequency >= 2 THEN 'At-Risk Repeat Buyers'
        WHEN r_score >= 4 AND m_score >= 4 THEN 'Recent High-Spend One-Time'
        WHEN r_score >= 4 THEN 'Recent One-Time Buyers'
        WHEN r_score = 3 THEN 'Mid-Recency One-Time'
        ELSE 'Dormant One-Time Buyers'
    END AS rfm_segment
FROM scored;

-- ----------------------------------------------------------------------------
-- MODULE 3 — COHORT ANALYSIS (Grain: (cohort_month, months_since_first_purchase))
-- ----------------------------------------------------------------------------

CREATE OR REPLACE VIEW analytics.v_customer_cohorts AS
WITH customer_cohorts AS (
    SELECT
        customer_unique_id,
        DATE_TRUNC('month', MIN(order_purchase_timestamp))::DATE AS cohort_month
    FROM core.customers c
    JOIN core.orders o ON o.customer_id = c.customer_id
    GROUP BY customer_unique_id
),
cohort_sizes AS (
    SELECT
        cohort_month,
        COUNT(*) AS cohort_size
    FROM customer_cohorts
    GROUP BY cohort_month
),
order_periods AS (
    SELECT
        cc.cohort_month,
        DATE_TRUNC('month', vf.order_purchase_timestamp)::DATE AS order_month,
        (
            (EXTRACT(YEAR FROM DATE_TRUNC('month', vf.order_purchase_timestamp))::INTEGER
             - EXTRACT(YEAR FROM cc.cohort_month)::INTEGER) * 12
            + (EXTRACT(MONTH FROM DATE_TRUNC('month', vf.order_purchase_timestamp))::INTEGER
               - EXTRACT(MONTH FROM cc.cohort_month)::INTEGER)
        ) AS months_since_first_purchase,
        vf.customer_unique_id,
        vf.order_id,
        vf.gmv
    FROM analytics.v_order_financials vf
    JOIN customer_cohorts cc ON cc.customer_unique_id = vf.customer_unique_id
)
SELECT
    op.cohort_month,
    op.order_month,
    op.months_since_first_purchase,
    cs.cohort_size,
    COUNT(DISTINCT op.customer_unique_id) AS active_customers,
    COUNT(op.order_id) AS orders_in_period,
    SUM(op.gmv)::NUMERIC(14, 2) AS period_gmv,
    ROUND(
        (COUNT(DISTINCT op.customer_unique_id) * 100.0 / NULLIF(cs.cohort_size, 0))::NUMERIC,
        2
    ) AS retention_rate_pct,
    SUM(SUM(op.gmv)) OVER (
        PARTITION BY op.cohort_month
        ORDER BY op.months_since_first_purchase
    )::NUMERIC(14, 2) AS cumulative_cohort_gmv
FROM order_periods op
JOIN cohort_sizes cs ON cs.cohort_month = op.cohort_month
GROUP BY op.cohort_month, op.order_month, op.months_since_first_purchase, cs.cohort_size;

-- ----------------------------------------------------------------------------
-- MODULE 4 — PRODUCT & CATEGORY INTELLIGENCE (Item-level grain aggregation)
-- ----------------------------------------------------------------------------

-- Grain: 1 row per product_id [32,951 rows]
CREATE OR REPLACE VIEW analytics.v_product_performance AS
WITH item_product_agg AS (
    SELECT
        oi.product_id,
        COUNT(*) AS order_item_count,
        COUNT(DISTINCT oi.order_id) AS distinct_order_count,
        COUNT(DISTINCT oi.seller_id) AS distinct_seller_count,
        SUM(oi.price)::NUMERIC(14, 2) AS merchandise_value,
        SUM(oi.freight_value)::NUMERIC(14, 2) AS freight_value,
        SUM(oi.price + oi.freight_value)::NUMERIC(14, 2) AS gmv,
        ROUND(AVG(oi.price)::NUMERIC, 2) AS avg_unit_price
    FROM core.order_items oi
    GROUP BY oi.product_id
)
SELECT
    p.product_id,
    p.product_category_name,
    COALESCE(p.product_category_name, 'Uncategorized') AS category_key,
    pc.category_name_en,
    COALESCE(
        pc.category_name_en,
        CASE
            WHEN p.product_category_name IS NULL THEN 'Uncategorized'
            ELSE 'Untranslated (' || p.product_category_name || ')'
        END
    ) AS category_display_name,
    COALESCE(pc.is_translation_missing, TRUE) AS is_translation_missing,
    COALESCE(ipa.order_item_count, 0) AS order_item_count,
    COALESCE(ipa.distinct_order_count, 0) AS distinct_order_count,
    COALESCE(ipa.distinct_seller_count, 0) AS distinct_seller_count,
    COALESCE(ipa.merchandise_value, 0.00)::NUMERIC(14, 2) AS merchandise_value,
    COALESCE(ipa.freight_value, 0.00)::NUMERIC(14, 2) AS freight_value,
    COALESCE(ipa.gmv, 0.00)::NUMERIC(14, 2) AS gmv,
    ipa.avg_unit_price
FROM core.products p
LEFT JOIN core.product_categories pc ON pc.category_name_pt = p.product_category_name
LEFT JOIN item_product_agg ipa ON ipa.product_id = p.product_id;

-- Grain: 1 row per category_key (73 observed categories + 'Uncategorized' = 74 rows)
CREATE OR REPLACE VIEW analytics.v_category_performance AS
WITH cat_agg AS (
    SELECT
        category_key,
        MAX(category_name_en) AS category_name_en,
        MAX(category_display_name) AS category_display_name,
        BOOL_OR(is_translation_missing) AS has_missing_translation,
        COUNT(*) AS product_count,
        SUM(order_item_count) AS order_item_count,
        SUM(merchandise_value)::NUMERIC(14, 2) AS merchandise_value,
        SUM(freight_value)::NUMERIC(14, 2) AS freight_value,
        SUM(gmv)::NUMERIC(14, 2) AS gmv
    FROM analytics.v_product_performance
    GROUP BY category_key
),
cat_orders AS (
    SELECT
        COALESCE(p.product_category_name, 'Uncategorized') AS category_key,
        COUNT(DISTINCT oi.order_id) AS distinct_order_count
    FROM core.order_items oi
    JOIN core.products p ON p.product_id = oi.product_id
    GROUP BY COALESCE(p.product_category_name, 'Uncategorized')
)
SELECT
    ca.category_key,
    ca.category_name_en,
    ca.category_display_name,
    ca.has_missing_translation,
    ca.product_count,
    ca.order_item_count,
    COALESCE(co.distinct_order_count, 0) AS distinct_order_count,
    ca.merchandise_value,
    ca.freight_value,
    ca.gmv,
    ROW_NUMBER() OVER (ORDER BY ca.merchandise_value DESC, ca.category_key ASC) AS revenue_rank,
    ROUND(
        (ca.merchandise_value * 100.0 / NULLIF(SUM(ca.merchandise_value) OVER (), 0))::NUMERIC,
        2
    ) AS merchandise_share_pct,
    ROUND(
        (SUM(ca.merchandise_value) OVER (ORDER BY ca.merchandise_value DESC, ca.category_key ASC)
         * 100.0 / NULLIF(SUM(ca.merchandise_value) OVER (), 0))::NUMERIC,
        2
    ) AS cumulative_merchandise_share_pct
FROM cat_agg ca
LEFT JOIN cat_orders co ON co.category_key = ca.category_key;

-- ----------------------------------------------------------------------------
-- MODULE 5 — SELLER INTELLIGENCE (Grain: 1 row per seller_id [3,095 rows])
-- Order-level reviews are restricted strictly to single-seller orders so
-- multi-seller orders never distort seller ratings.
-- ----------------------------------------------------------------------------

CREATE OR REPLACE VIEW analytics.v_seller_performance AS
WITH order_seller_counts AS (
    SELECT
        order_id,
        COUNT(DISTINCT seller_id) AS order_seller_count
    FROM core.order_items
    GROUP BY order_id
),
seller_order_grain AS (
    SELECT DISTINCT
        oi.seller_id,
        oi.order_id,
        osc.order_seller_count,
        o.order_status,
        o.is_sla_eligible,
        o.is_late_delivery
    FROM core.order_items oi
    JOIN core.orders o ON o.order_id = oi.order_id
    JOIN order_seller_counts osc ON osc.order_id = oi.order_id
),
seller_order_metrics AS (
    SELECT
        seller_id,
        COUNT(*) AS distinct_order_count,
        COUNT(*) FILTER (WHERE order_seller_count = 1) AS single_seller_order_count,
        COUNT(*) FILTER (WHERE order_seller_count > 1) AS multi_seller_order_count,
        COUNT(*) FILTER (WHERE order_status = 'canceled') AS canceled_order_count,
        COUNT(*) FILTER (WHERE is_sla_eligible) AS sla_eligible_order_count,
        COUNT(*) FILTER (WHERE is_sla_eligible AND is_late_delivery) AS late_delivery_order_count
    FROM seller_order_grain
    GROUP BY seller_id
),
seller_item_metrics AS (
    SELECT
        oi.seller_id,
        COUNT(*) AS order_item_count,
        COUNT(DISTINCT oi.product_id) AS distinct_product_count,
        SUM(oi.price)::NUMERIC(14, 2) AS merchandise_value,
        SUM(oi.freight_value)::NUMERIC(14, 2) AS freight_value,
        SUM(oi.price + oi.freight_value)::NUMERIC(14, 2) AS item_gmv
    FROM core.order_items oi
    GROUP BY oi.seller_id
),
single_seller_reviews AS (
    SELECT
        sog.seller_id,
        COUNT(*) AS single_seller_review_count,
        ROUND(AVG(r.review_score)::NUMERIC, 2) AS single_seller_avg_review_score
    FROM seller_order_grain sog
    JOIN core.order_reviews r ON r.order_id = sog.order_id
    WHERE sog.order_seller_count = 1
    GROUP BY sog.seller_id
),
multi_seller_review_exposure AS (
    SELECT
        sog.seller_id,
        COUNT(*) AS multi_seller_exposed_reviews
    FROM seller_order_grain sog
    JOIN core.order_reviews r ON r.order_id = sog.order_id
    WHERE sog.order_seller_count > 1
    GROUP BY sog.seller_id
)
SELECT
    s.seller_id,
    s.seller_zip_code_prefix,
    s.seller_city,
    s.seller_state,
    COALESCE(sim.order_item_count, 0) AS order_item_count,
    COALESCE(som.distinct_order_count, 0) AS distinct_order_count,
    COALESCE(sim.distinct_product_count, 0) AS distinct_product_count,
    COALESCE(som.single_seller_order_count, 0) AS single_seller_order_count,
    COALESCE(som.multi_seller_order_count, 0) AS multi_seller_order_count,
    COALESCE(sim.merchandise_value, 0.00)::NUMERIC(14, 2) AS merchandise_value,
    COALESCE(sim.freight_value, 0.00)::NUMERIC(14, 2) AS freight_value,
    COALESCE(sim.item_gmv, 0.00)::NUMERIC(14, 2) AS item_gmv,
    COALESCE(som.canceled_order_count, 0) AS canceled_order_count,
    ROUND(
        (COALESCE(som.canceled_order_count, 0) * 100.0 / NULLIF(som.distinct_order_count, 0))::NUMERIC,
        2
    ) AS cancellation_rate_pct,
    COALESCE(som.sla_eligible_order_count, 0) AS sla_eligible_order_count,
    COALESCE(som.late_delivery_order_count, 0) AS late_delivery_order_count,
    ROUND(
        (COALESCE(som.late_delivery_order_count, 0) * 100.0 / NULLIF(som.sla_eligible_order_count, 0))::NUMERIC,
        2
    ) AS late_delivery_rate_pct,
    COALESCE(ssr.single_seller_review_count, 0) AS single_seller_review_count,
    ssr.single_seller_avg_review_score,
    COALESCE(msre.multi_seller_exposed_reviews, 0) AS multi_seller_exposed_reviews
FROM core.sellers s
LEFT JOIN seller_item_metrics sim ON sim.seller_id = s.seller_id
LEFT JOIN seller_order_metrics som ON som.seller_id = s.seller_id
LEFT JOIN single_seller_reviews ssr ON ssr.seller_id = s.seller_id
LEFT JOIN multi_seller_review_exposure msre ON msre.seller_id = s.seller_id;

-- ----------------------------------------------------------------------------
-- MODULE 6 — DELIVERY INTELLIGENCE (Grain: 1 row per customer_state [27 rows])
-- Explicitly discloses denominators, SLA-eligible subset, and excluded orders.
-- ----------------------------------------------------------------------------

CREATE OR REPLACE VIEW analytics.v_delivery_performance_by_state AS
SELECT
    fo.customer_state,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (WHERE fo.order_status = 'delivered') AS delivered_orders,
    COUNT(*) FILTER (WHERE fo.is_sla_eligible) AS sla_eligible_orders,
    COUNT(*) FILTER (WHERE NOT fo.is_sla_eligible) AS sla_excluded_orders,
    COUNT(*) FILTER (WHERE fo.has_chronological_anomaly) AS chronological_anomaly_orders,
    COUNT(*) FILTER (WHERE fo.is_delivered_missing_timestamps) AS delivered_missing_ts_orders,
    COUNT(*) FILTER (WHERE fo.is_canceled_with_delivery) AS canceled_with_delivery_orders,
    COUNT(*) FILTER (WHERE fo.is_sla_eligible AND fo.is_late_delivery) AS late_delivery_orders,
    ROUND(
        (COUNT(*) FILTER (WHERE fo.is_sla_eligible) * 100.0 / NULLIF(COUNT(*), 0))::NUMERIC,
        2
    ) AS sla_coverage_pct,
    ROUND(
        (COUNT(*) FILTER (WHERE fo.is_sla_eligible AND fo.is_late_delivery) * 100.0
         / NULLIF(COUNT(*) FILTER (WHERE fo.is_sla_eligible), 0))::NUMERIC,
        2
    ) AS late_delivery_rate_pct,
    ROUND(AVG(fo.actual_delivery_days) FILTER (WHERE fo.is_sla_eligible)::NUMERIC, 2) AS avg_actual_delivery_days,
    ROUND(AVG(fo.estimated_delivery_days) FILTER (WHERE fo.is_sla_eligible)::NUMERIC, 2) AS avg_estimated_delivery_days,
    ROUND(AVG(fo.delivery_variance_days) FILTER (WHERE fo.is_sla_eligible)::NUMERIC, 2) AS avg_delivery_variance_days
FROM analytics.fact_orders fo
GROUP BY fo.customer_state;
