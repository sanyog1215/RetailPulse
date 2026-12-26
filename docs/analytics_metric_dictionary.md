# RetailPulse Phase 3 — Analytics Metric Dictionary

All metrics below are implemented as ordinary views in the `analytics` schema ([sql/04_create_analytics_views.sql](../sql/04_create_analytics_views.sql)) over `core` 3NF tables.

## 1. Financial Metrics (`fact_order_items`, `fact_order_payments`, `v_order_financials`)

| Metric | View / Grain | SQL Definition | Business Notes |
|---|---|---|---|
| `merchandise_value` | `fact_order_items` / `v_order_financials` (`order_id`) | `SUM(core.order_items.price)` | Product price excluding freight; `0.00` for itemless orders. |
| `freight_value` | `fact_order_items` / `v_order_financials` (`order_id`) | `SUM(core.order_items.freight_value)` | Shipping fee charged on line items (`0.00` retained). |
| `gmv` (`item_gmv`) | `v_order_financials` (`order_id`) | `merchandise_value + freight_value` | Gross Merchandise Value at order/item grain; never conflated with `payment_value`. |
| `payment_value` | `fact_order_payments` / `v_order_financials` (`order_id`) | `SUM(core.order_payments.payment_value)` | Total tendered across payment rows (`order_payments` aggregated independently). |
| `reconciliation_variance` | `v_order_financials` (`order_id`) | `payment_value - gmv` | Positive = payment exceeds GMV; never forced to zero. |
| `has_significant_discrepancy` | `v_order_financials` (`order_id`) | `ABS(reconciliation_variance) > 0.05` | Flags the `1,033` orders with >5-cent variance; categorized in `discrepancy_category`. |

## 2. Customer & Cohort Metrics (`v_customer_rfm`, `v_customer_cohorts`)

| Metric | View / Grain | SQL Definition | Business Notes |
|---|---|---|---|
| `reference_date` | `v_customer_rfm` (`customer_unique_id`) | `MAX(order_purchase_timestamp)::DATE` (`2018-10-17`) | Anchored to dataset horizon rather than wall-clock date. |
| `recency_days` | `v_customer_rfm` | `reference_date - MAX(order_purchase_timestamp)::DATE` | Lower = more recent buyer (`r_score` 5 is most recent quintile). |
| `frequency` | `v_customer_rfm` | `COUNT(order_id)` per `customer_unique_id` | Discrete `f_score`: `1->1`, `2->3`, `3->4`, `4+->5` to avoid arbitrary NTILE ties on 96.88% 1-order buyers. |
| `monetary_value` | `v_customer_rfm` | `SUM(gmv)` across all placed orders | `realized_gmv` (excluding `canceled`/`unavailable`) is exposed alongside. |
| `is_repeat_customer` | `v_customer_rfm` | `frequency >= 2` | Identifies the `2,997` (`3.12%`) repeat persistent customers. |
| `cumulative_revenue_share_pct` | `v_customer_rfm` | Running `SUM(monetary_value) OVER (ORDER BY monetary_value DESC) * 100 / TOTAL` | Measures customer Pareto concentration (top 20% = `53.84%`). |
| `cohort_month` | `v_customer_cohorts` (`cohort_month, offset`) | `DATE_TRUNC('month', MIN(order_purchase_timestamp))::DATE` | First purchase month per `customer_unique_id`. |
| `retention_rate_pct` | `v_customer_cohorts` | `COUNT(DISTINCT active_customers) * 100.0 / cohort_size` | Cohort size = Month 0 unique customers in that cohort. |

## 3. Product, Category & Seller Metrics (`v_product_performance`, `v_category_performance`, `v_seller_performance`)

| Metric | View / Grain | SQL Definition | Business Notes |
|---|---|---|---|
| `order_item_count` | `v_product_performance` / `v_category_performance` / `v_seller_performance` | `COUNT(*)` over `core.order_items` | Line-item unit count; avoids payment/review join inflation. |
| `merchandise_share_pct` | `v_category_performance` (`category_key`) | `category_merchandise * 100.0 / SUM(merchandise_value) OVER ()` | `'Uncategorized'` (`610` products) and `2` untranslated categories kept explicit. |
| `cancellation_rate_pct` | `v_seller_performance` (`seller_id`) | `canceled_order_count * 100.0 / NULLIF(distinct_order_count, 0)` | Calculated over distinct orders fulfilled by the seller. |
| `single_seller_avg_review_score` | `v_seller_performance` (`seller_id`) | `AVG(review_score)` where `order_seller_count = 1` | Multi-seller order reviews are **never** attributed to individual sellers (`multi_seller_exposed_reviews` tracks exposure). |

## 4. Delivery & SLA Metrics (`fact_orders`, `v_delivery_performance_by_state`)

| Metric | View / Grain | SQL Definition | Business Notes |
|---|---|---|---|
| `sla_eligible_orders` | `fact_orders` / `v_delivery_performance_by_state` | `COUNT(*) FILTER (WHERE is_sla_eligible)` | Excludes non-delivered, missing-timestamp, and chronologically anomalous orders (`95,097` of `99,441`). |
| `sla_coverage_pct` | `v_delivery_performance_by_state` (`customer_state`) | `sla_eligible_orders * 100.0 / total_orders` | Discloses denominator coverage per state (`95.63%` overall). |
| `late_delivery_rate_pct` | `v_delivery_performance_by_state` | `COUNT(*) FILTER (WHERE is_sla_eligible AND is_late_delivery) * 100.0 / NULLIF(sla_eligible_orders, 0)` | Denominator is strictly `sla_eligible_orders` (`8.19%` overall). |
| `actual_delivery_days` | `fact_orders` / `v_delivery_performance_by_state` | `EXTRACT(EPOCH FROM (delivered - purchase)) / 86400.0` (SLA-eligible only) | Preserves naive `TIMESTAMP WITHOUT TIME ZONE` wall-clock differences. |
| `delivery_variance_days` | `fact_orders` / `v_delivery_performance_by_state` | `actual_delivery_days - estimated_delivery_days` (SLA-eligible only) | Negative = early delivery; positive = late delivery. |
