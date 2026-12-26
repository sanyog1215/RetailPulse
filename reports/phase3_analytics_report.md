# RetailPulse Phase 3 — Advanced SQL Analytics Report

## 1. Executive Summary

Implemented 11 grain-locked PostgreSQL views in the `analytics` schema ([sql/04_create_analytics_views.sql](../sql/04_create_analytics_views.sql)) over the validated `core` 3NF tables without modifying any `raw` or `core` data:

- **Financial Parity:** Total Merchandise (`13,591,643.70`), Freight (`2,251,909.54`), GMV (`15,843,553.24`), and Payments (`16,008,872.12`) reconcile 100% with `core`, with zero $M \times N$ join multiplication.
- **Discrepancy Root Cause:** All **1,033** significant variances (`|payment - GMV| > 0.05`, net `+165,318.88`) are preserved transparently; **772** (`162,591.95`) are itemless orders (`unavailable`/`canceled`) with recorded payments, **241** (`+3,069.65`) have payments exceeding GMV, **19** (`-198.63`) have GMV exceeding payments, and **1** `delivered` order (`bfbd0f9bdef84302105ad712db648a6c`) has items (`143.46`) without payment rows.
- **Customer Retention & Concentration:** Across **96,096** persistent `customer_unique_id` buyers, repeat purchasing is **3.12%** (**2,997** buyers), weighted Month-1 cohort retention is **0.48%**, and the top **20%** of buyers generate **53.84%** of GMV (top 10% generate **38.52%**).
- **Delivery SLA Coverage:** **95,097** of **99,441** orders (**95.63%**) are SLA-eligible (`delivered`, valid timestamps, no chronological inversion); **7,793** SLA-eligible orders (**8.19%**) arrived late.

---

## 2. Deployed `analytics` Views & Grains

| View | Grain | Row Count | Purpose |
|---|---|---:|---|
| `analytics.fact_orders` | `order_id` | 99,441 | Order-level delivery + financials + quality flags |
| `analytics.fact_order_items` | `(order_id, order_item_id)` | 112,650 | Item-level merchandise, freight, GMV |
| `analytics.fact_order_payments` | `(order_id, payment_sequential)` | 103,886 | Payment tender breakdown |
| `analytics.fact_order_reviews` | `(review_id, order_id)` | 99,224 | Review scores with multi-seller exposure flag |
| `analytics.v_order_financials` | `order_id` | 99,441 | Module 1 financial reconciliation & variance classification |
| `analytics.v_customer_rfm` | `customer_unique_id` | 96,096 | Module 2 RFM scores, segments, concentration |
| `analytics.v_customer_cohorts` | `(cohort_month, months_since_first_purchase)` | — | Module 3 monthly cohort retention & cumulative GMV |
| `analytics.v_product_performance` | `product_id` | 32,951 | Module 4 product sales & category mapping |
| `analytics.v_category_performance` | `category_key` | 74 | Module 4 category contribution & Pareto concentration |
| `analytics.v_seller_performance` | `seller_id` | 3,095 | Module 5 seller fulfillment, cancellations, single-seller ratings |
| `analytics.v_delivery_performance_by_state` | `customer_state` | 27 | Module 6 state-level delivery SLA, exclusions, anomalies |

---

## 3. Module Findings

### Module 1 — Financial Intelligence (`analytics.v_order_financials`)
- **Totals across `99,441` orders:** Merchandise = **13,591,643.70**, Freight = **2,251,909.54**, GMV = **15,843,553.24**, Payments = **16,008,872.12**, Net Variance = **+165,318.88**.
- **Breakdown of the `1,033` significant discrepancies (`|variance| > 0.05`):**

| Discrepancy Category | Orders | Total GMV | Total Payment | Net Variance |
|---|---:|---:|---:|---:|
| `MATCHED` (`<= 0.05`) | 98,408 | 15,814,920.12 | 15,814,919.49 | -0.63 |
| `ITEMLESS_WITH_PAYMENT` | 772 | 0.00 | 162,591.95 | +162,591.95 |
| `PAYMENT_EXCEEDS_GMV` | 241 | 25,939.73 | 29,009.38 | +3,069.65 |
| `GMV_EXCEEDS_PAYMENT` | 19 | 2,549.93 | 2,351.30 | -198.63 |
| `PAYMENTLESS_WITH_ITEMS` | 1 | 143.46 | 0.00 | -143.46 |

By `order_status`, discrepancies concentrate in `unavailable` (`603` orders, `+124,339.02`), `delivered` (`257` orders, `+2,688.64`), `canceled` (`163` orders, `+37,369.88`), `created` (`5`, `+688.10`), `shipped` (`3`, `+84.64`), and `invoiced` (`2`, `+149.23`). GMV and payments are **never forced to balance**.

### Module 2 — Customer Intelligence (`analytics.v_customer_rfm`)
- **Reference Date:** `2018-10-17` (`MAX(order_purchase_timestamp)::DATE` in `core.orders`).
- **Monetary Definition:** `SUM(gmv)` across all placed orders (`15,843,553.24`; `realized_gmv` excluding `canceled`/`unavailable` = `15,735,527.03` is exposed alongside).
- **Frequency & Retention:** `93,099` one-time buyers (`96.88%`), `2,997` repeat buyers (`3.12%`); average frequency `1.0348`, average recency `288.11` days, average monetary value `164.87`.
- **Concentration:** Top **10%** of customers account for **38.52%** of GMV; Top **20%** account for **53.84%** of GMV.
- **RFM Segments:**

| RFM Segment | Customers | Share % | Total GMV | Avg GMV |
|---|---:|---:|---:|---:|
| Dormant One-Time Buyers | 37,384 | 38.90% | 6,010,585.39 | 160.78 |
| Recent High-Spend One-Time | 14,875 | 15.48% | 4,498,296.63 | 302.41 |
| Mid-Recency One-Time | 18,582 | 19.34% | 2,800,925.98 | 150.73 |
| Recent One-Time Buyers | 22,258 | 23.16% | 1,611,702.75 | 72.41 |
| Champions (Repeat High-Value) | 1,051 | 1.09% | 391,900.45 | 372.88 |
| At-Risk Repeat Buyers | 1,055 | 1.10% | 313,141.01 | 296.82 |
| Loyal Repeat Buyers | 891 | 0.93% | 217,001.03 | 243.55 |

### Module 3 — Cohort Analysis (`analytics.v_customer_cohorts`)
- **25 monthly cohorts** (`2016-09` through `2018-10`), `0..20` month offsets, `96,096` customers at Month 0.
- **Weighted Month-1 retention:** `461 / 95,765 = 0.48%` (unweighted mean `5.22%` is skewed upward by tiny 2016 early cohorts; across major cohorts with $\ge 1,000$ buyers, M1 retention ranges `0.11% – 0.72%`, M3 `0.03% – 0.53%`, M6 `0.09% – 0.41%`).
- **Peak cohort:** `2017-11` (`7,304` first-time buyers, `1,161,028.82` Month-0 GMV).

### Module 4 — Product & Category Intelligence (`analytics.v_product_performance`, `analytics.v_category_performance`)
- **32,951** products across **74** category keys (`112,650` items, `13,591,643.70` merchandise value).
- **Top 5 Categories:** `health_beauty` (`9.26%`, `1,258,681.34`), `watches_gifts` (`8.87%`, `1,205,005.68`), `bed_bath_table` (`7.63%`, `1,036,988.68`), `sports_leisure` (`7.27%`, `988,048.97`), `computers_accessories` (`6.71%`, `911,954.32`). Top **10** categories represent **62.36%** of merchandise value.
- **Unmapped / Missing Categories:** `'Uncategorized'` (`610` products, `1,603` items, `179,535.28` / `1.32%`), `'portateis_cozinha_e_preparadores_de_alimentos'` (`10` products, `15` items, `3,968.53`), `'pc_gamer'` (`3` products, `9` items, `1,545.95`).

### Module 5 — Seller Intelligence (`analytics.v_seller_performance`)
- **3,095** active sellers fulfilling `112,650` items (`13,591,643.70` merchandise value).
- **Multi-seller Attribution Safeguard:** `825` sellers fulfilled multi-seller orders, and `17` sellers participated *only* in multi-seller orders (`single_seller_avg_review_score = NULL` rather than attributing shared order reviews).
- **Averages across sellers:** `2.35%` cancellation rate, `8.50%` SLA late-delivery rate, `4.04` single-seller average review score.

### Module 6 — Delivery Intelligence (`analytics.v_delivery_performance_by_state`)
- **Denominators & Exclusions:** Out of `99,441` total orders, `96,478` are `delivered`, and **`95,097` (`95.63%`) are SLA-eligible**. **`4,344` orders are excluded** from SLA lead-time & late-rate denominators (`2,963` non-delivered, `1,382` chronological anomalies, `23` delivered missing timestamps, `6` canceled with delivery timestamps, with overlaps).
- **SLA Performance:** `7,793` of `95,097` SLA-eligible orders (**8.19%**) delivered late (the remaining `34` raw late orders are excluded due to chronological anomalies).
- **State Highlights:** `SP` (`41,746` orders, `5.96%` late, `8.80` avg actual vs `19.15` avg estimated days) outperforms `RJ` (`12,852` orders, `13.59%` late, `15.38` actual days) and `BA` (`3,380` orders, `14.08%` late, `19.38` actual days).

---

## 4. `EXPLAIN (ANALYZE, BUFFERS)` Performance Summary

Ordinary PostgreSQL views executed well within interactive latency without needing materialized views:

| Query Target | Planning Time | Execution Time | Materialization Needed? |
|---|---:|---:|---|
| `analytics.v_order_financials` (grouped) | 0.486 ms | 431.908 ms | No |
| `analytics.v_customer_rfm` (segments) | 1.178 ms | 722.071 ms | No |
| `analytics.v_customer_cohorts` (full) | 0.644 ms | 798.435 ms | No |
| `analytics.v_category_performance` (full) | 0.774 ms | 458.184 ms | No |
| `analytics.v_seller_performance` (top 20) | 1.087 ms | 1,013.943 ms | No |
| `analytics.v_delivery_performance_by_state` (full) | 0.496 ms | 160.052 ms | No |
