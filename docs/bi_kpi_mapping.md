# RetailPulse Phase 4 — BI KPI Mapping & DAX Specification

Every Power BI measure below maps directly to a validated `analytics` view in PostgreSQL 17 and is paired with its exact benchmark value verified against live data.

---

## 1. Page 1 & Core Financial Measures (Source: `analytics.fact_orders` / `analytics.v_order_financials`)

| KPI Name | Source View & Column | DAX Formula | Format | Verified Benchmark |
|---|---|---|---|---|
| **Total Orders** | `fact_orders[order_id]` | `DISTINCTCOUNT(fact_orders[order_id])` | `#,##0` | `99,441` |
| **Merchandise Value** | `fact_orders[merchandise_value]` | `SUM(fact_orders[merchandise_value])` | `R$ #,##0.00` | `R$ 13,591,643.70` |
| **Freight Value** | `fact_orders[freight_value]` | `SUM(fact_orders[freight_value])` | `R$ #,##0.00` | `R$ 2,251,909.54` |
| **GMV** | `fact_orders[gmv]` | `SUM(fact_orders[gmv])` | `R$ #,##0.00` | `R$ 15,843,553.24` |
| **Total Payment Value** | `fact_orders[payment_value]` | `SUM(fact_orders[payment_value])` | `R$ #,##0.00` | `R$ 16,008,872.12` |
| **Reconciliation Variance** | `fact_orders[reconciliation_variance]` | `SUM(fact_orders[reconciliation_variance])` | `+R$ #,##0.00;-R$ #,##0.00;R$ 0.00` | `+R$ 165,318.88` |
| **Significant Discrepancy Orders** | `fact_orders[has_significant_discrepancy]` | `CALCULATE(DISTINCTCOUNT(fact_orders[order_id]), fact_orders[has_significant_discrepancy] = TRUE())` | `#,##0` | `1,033` |
| **Discrepancy Orders (`ITEMLESS_WITH_PAYMENT`)** | `fact_orders[discrepancy_category]` | `CALCULATE([Total Orders], fact_orders[discrepancy_category] = "ITEMLESS_WITH_PAYMENT")` | `#,##0` | `772` (`+R$ 162,591.95`) |

> **Anti-Multiplication Guarantee:** `GMV` and `Total Payment Value` are read from `fact_orders` (1 row per `order_id`, pre-aggregated in `analytics.v_order_financials`), so `fact_order_items` and `fact_order_payments` never cross-join. When slicing by `payment_type` on `fact_order_payments`, use `SUM(fact_order_payments[payment_value])` and do not display `GMV` on the same `payment_type` axis.

---

## 2. Page 2 — Customer & Cohort Measures (Source: `analytics.fact_orders`, `analytics.v_customer_rfm`, `analytics.v_customer_cohorts`)

| KPI Name | Source View & Column | DAX Formula | Format | Verified Benchmark |
|---|---|---|---|---|
| **Unique Customers** | `fact_orders[customer_unique_id]` | `DISTINCTCOUNT(fact_orders[customer_unique_id])` | `#,##0` | `96,096` |
| **Repeat Customers** | `v_customer_rfm[is_repeat_customer]` | `CALCULATE(COUNTROWS(v_customer_rfm), v_customer_rfm[is_repeat_customer] = TRUE())` | `#,##0` | `2,997` |
| **Repeat Customer %** | `v_customer_rfm` | `DIVIDE([Repeat Customers], COUNTROWS(v_customer_rfm), 0)` | `0.00%` | `3.12%` |
| **Average Customer GMV** | `v_customer_rfm[monetary_value]` | `AVERAGE(v_customer_rfm[monetary_value])` | `R$ #,##0.00` | `R$ 164.87` |
| **Realized Customer GMV** | `v_customer_rfm[realized_gmv]` | `SUM(v_customer_rfm[realized_gmv])` | `R$ #,##0.00` | `R$ 15,735,527.03` |
| **Top 20% Customer GMV Share** | `v_customer_rfm[cumulative_revenue_share_pct]` | `CALCULATE(MAX(v_customer_rfm[cumulative_revenue_share_pct]), v_customer_rfm[revenue_rank] <= CEILING(COUNTROWS(ALL(v_customer_rfm)) * 0.20, 1)) / 100` | `0.00%` | `53.84%` |
| **Weighted Month-1 Retention** | `v_customer_cohorts` | `DIVIDE(CALCULATE(SUM(v_customer_cohorts[active_customers]), v_customer_cohorts[months_since_first_purchase] = 1), CALCULATE(SUM(v_customer_cohorts[cohort_size]), v_customer_cohorts[months_since_first_purchase] = 1), 0)` | `0.00%` | `0.48%` (`461 / 95,765`) |

---

## 3. Page 3 — Product & Seller Measures (Source: `analytics.fact_order_items`, `analytics.v_product_performance`, `analytics.v_category_performance`, `analytics.v_seller_performance`)

| KPI Name | Source View & Column | DAX Formula | Format | Verified Benchmark |
|---|---|---|---|---|
| **Item Merchandise Value** | `fact_order_items[merchandise_value]` | `SUM(fact_order_items[merchandise_value])` | `R$ #,##0.00` | `R$ 13,591,643.70` |
| **Units / Order Items Sold** | `fact_order_items` | `COUNTROWS(fact_order_items)` | `#,##0` | `112,650` |
| **Active Sellers** | `v_seller_performance[seller_id]` | `DISTINCTCOUNT(v_seller_performance[seller_id])` | `#,##0` | `3,095` |
| **Seller Cancellation Rate (Unweighted Avg)** | `v_seller_performance[cancellation_rate_pct]` | `AVERAGE(v_seller_performance[cancellation_rate_pct]) / 100` | `0.00%` | `2.35%` |
| **Platform Order Cancellation Rate (Order-Weighted)** | `fact_orders[order_status]` | `DIVIDE(CALCULATE([Total Orders], fact_orders[order_status] = "canceled"), [Total Orders], 0)` | `0.00%` | `0.63%` (`625 / 99,441`) |
| **Seller Late Delivery Rate (Unweighted Avg)** | `v_seller_performance[late_delivery_rate_pct]` | `CALCULATE(AVERAGE(v_seller_performance[late_delivery_rate_pct]), v_seller_performance[sla_eligible_order_count] > 0) / 100` | `0.00%` | `8.50%` |
| **Platform Late Delivery Rate (Order-Weighted)** | `fact_orders` | `[SLA-Eligible Late Delivery Rate]` | `0.00%` | `8.19%` (`7,793 / 95,097`) |
| **Seller Single-Seller Avg Review (Unweighted)** | `v_seller_performance[single_seller_avg_review_score]` | `CALCULATE(AVERAGE(v_seller_performance[single_seller_avg_review_score]), v_seller_performance[single_seller_review_count] > 0)` | `0.00` | `4.04` |
| **Platform Single-Seller Avg Review (Order-Weighted)** | `fact_order_reviews` | `CALCULATE(AVERAGE(fact_order_reviews[review_score]), fact_order_reviews[order_distinct_seller_count] = 1)` | `0.00` | `4.12` |

---

## 4. Page 4 — Delivery & Logistics Measures (Source: `analytics.fact_orders`, `analytics.v_delivery_performance_by_state`)

| KPI Name | Source View & Column | DAX Formula | Format | Verified Benchmark |
|---|---|---|---|---|
| **SLA-Eligible Orders** | `fact_orders[is_sla_eligible]` | `CALCULATE([Total Orders], fact_orders[is_sla_eligible] = TRUE())` | `#,##0` | `95,097` |
| **SLA-Excluded Orders** | `fact_orders[is_sla_eligible]` | `CALCULATE([Total Orders], fact_orders[is_sla_eligible] = FALSE())` | `#,##0` | `4,344` |
| **SLA Coverage %** | `fact_orders` | `DIVIDE([SLA-Eligible Orders], [Total Orders], 0)` | `0.00%` | `95.63%` |
| **Late SLA-Eligible Orders** | `fact_orders` | `CALCULATE([Total Orders], fact_orders[is_sla_eligible] = TRUE(), fact_orders[is_late_delivery] = TRUE())` | `#,##0` | `7,793` |
| **SLA-Eligible Late Delivery Rate** | `fact_orders` | `DIVIDE([Late SLA-Eligible Orders], [SLA-Eligible Orders], 0)` | `0.00%` | `8.19%` |
| **Avg Actual Delivery Days (Order-Weighted)** | `fact_orders[actual_delivery_days]` | `CALCULATE(AVERAGE(fact_orders[actual_delivery_days]), fact_orders[is_sla_eligible] = TRUE())` | `0.00` | `12.62` |
| **Avg Estimated Delivery Days (Order-Weighted)** | `fact_orders[estimated_delivery_days]` | `CALCULATE(AVERAGE(fact_orders[estimated_delivery_days]), fact_orders[is_sla_eligible] = TRUE())` | `0.00` | `23.75` |
| **Avg Delivery Variance Days** | `fact_orders[delivery_variance_days]` | `CALCULATE(AVERAGE(fact_orders[delivery_variance_days]), fact_orders[is_sla_eligible] = TRUE())` | `+0.00;-0.00;0.00` | `-11.13` |
