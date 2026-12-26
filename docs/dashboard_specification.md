# RetailPulse Phase 4 — 4-Page Executive BI Dashboard Specification

## 1. Visual Design System & Standards

- **Canvas:** 16:9 (`1280 × 720 px`), 16 px outer margins, 12 px card gutters, flat light-neutral background (`#F8FAFC`) with crisp white visual cards (`#FFFFFF`) and subtle 1 px borders (`#E2E8F0`).
- **Typography:** `Segoe UI` (Power BI native enterprise font):
  - Page Title: 20 pt Semibold (`#0F172A`)
  - Section / Visual Title: 12 pt Semibold (`#1E293B`)
  - KPI Hero Value: 24 pt Bold (`#0F172A`)
  - KPI Label / Sub-caption: 9.5 pt Regular (`#475569`)
- **Restrained Color Palette:**
  - Primary Brand / Volume: Deep Navy `#1B365D`
  - Secondary / Comparison: Slate Blue `#2E6F95`
  - Positive / Matched / On-Time: Teal `#0F766E`
  - Warning / Partial / Review Flag: Amber `#D97706`
  - Risk / Discrepancy / Late SLA: Muted Crimson `#B91C1C`
  - Neutral / Excluded / Context: Slate `#64748B`
- **Formatting Rules:**
  - Currency (Brazilian Real source values; no FX conversion invented): `R$ #,##0.00` (or `R$ #,##0.0M` on macro hero cards with exact `R$ #,##0.00` tooltip)
  - Counts: `#,##0`
  - Percentages: `0.00%`
  - Dates: `YYYY-MM-DD` (monthly axis: `YYYY-MM`)
- **Global Header Slicers (Consistent across Pages 1, 3, 4):**
  - Purchase Month (`DimDate[MonthLabel]`), Order Status (`fact_orders[order_status]`), Customer State (`fact_orders[customer_state]`).

---

## 2. Page 1 — Executive Overview

**Primary Question:** *What is RetailPulse's scale, financial reconciliation integrity, customer repeat rate, and delivery SLA health over time?*

### Row 1 — 6 KPI Cards
1. **GMV (Merchandise + Freight):** `R$ 15,843,553.24` *(Subtitle: `Merchandise R$ 13.59M + Freight R$ 2.25M — Not Net Revenue`)*
2. **Total Payments:** `R$ 16,008,872.12` *(Subtitle: `Across 103,886 payment tenders`)*
3. **Reconciliation Variance (`Payments - GMV`):** `+R$ 165,318.88` *(Subtitle: `1,033 orders > R$ 0.05 gap`)*
4. **Total Orders / Unique Buyers:** `99,441 Orders` *(Subtitle: `96,096 persistent customer_unique_id`)*
5. **Repeat Customer Rate:** `3.12%` *(Subtitle: `2,997 repeat buyers (>=2 orders)`)*
6. **SLA-Eligible Late Rate:** `8.19%` *(Subtitle: `7,793 late / 95,097 eligible (95.63% SLA coverage)`)*

### Row 2 — Core Trends & Financial Integrity
- **Visual 1.1 (Combo Line & Column Chart — 65% width):** *Monthly Business Trend (`2016-09` to `2018-10`)*
  - Bars: `GMV` (`#1B365D`) and `Payment Value` (`#2E6F95`); Line (secondary axis): `Total Orders`.
  - **Required Annotation:** Subtitle/footnote disclosing that `2018-09` (`16` orders) and `2018-10` (`4` orders) are partial trailing months (`0` SLA-eligible orders).
- **Visual 1.2 (Horizontal Bar Chart + Summary Callout — 35% width):** *1,033 Financial Discrepancy Breakdown (`|Variance| > R$ 0.05`)*
  - Categories (`discrepancy_category` excluding `MATCHED`):
    - `ITEMLESS_WITH_PAYMENT`: `772` orders (`+R$ 162,591.95` — primarily `unavailable` [603] & `canceled` [163])
    - `PAYMENT_EXCEEDS_GMV`: `241` orders (`+R$ 3,069.65`)
    - `GMV_EXCEEDS_PAYMENT`: `19` orders (`-R$ 198.63`)
    - `PAYMENTLESS_WITH_ITEMS`: `1` delivered order (`-R$ 143.46`)
  - **Rule:** Never force GMV and payments to balance; keep variance transparent.

### Row 3 — Monthly SLA & Order Status Context
- **Visual 1.3 (Line Chart — 55% width):** *Monthly SLA-Eligible Late Delivery Rate %* (annotated peak: `2018-03` at `21.37%` [`1,496 / 7,001`] and `2018-02` at `16.02%` [`1,048 / 6,543`]).
- **Visual 1.4 (Table — 45% width):** *Order Status Summary* (`order_status`, Orders, % of Total, GMV, Payment Value).

---

## 3. Page 2 — Customer Intelligence

**Primary Question:** *How is the customer base segmented by RFM behavior, how concentrated is GMV, and how well do monthly cohorts retain?*

*(Note: RFM & Cohort tables use `customer_unique_id` anchored to dataset horizon `2018-10-17`.)*

### Row 1 — 4 KPI Cards
1. **Persistent Customers:** `96,096`
2. **One-Time vs Repeat Split:** `96.88% vs 3.12%` (`93,099` vs `2,997`)
3. **Top 20% Customer GMV Share:** `53.84%` *(Top 10% = `38.52%`)*
4. **Weighted Month-1 Cohort Retention:** `0.48%` (`461 / 95,765` M1-observable buyers)

### Row 2 — RFM Segmentation & Pareto Concentration
- **Visual 2.1 (Stacked Bar / Horizontal Bar + Table — 50% width):** *RFM Segment Breakdown (`v_customer_rfm`)*
  - Bars/Metrics: Customers, Share %, Total GMV, Avg GMV (`Champions` lead at `R$ 372.88` avg; `Dormant One-Time Buyers` represent `38.90%` of buyers / `R$ 6.01M`).
  - Footnote disclosing `reference_date = 2018-10-17` and discrete `f_score` (`1->1, 2->3, 3->4, 4+->5`) to avoid `NTILE` tie artifacts across 1-order buyers.
- **Visual 2.2 (Line Chart — 50% width):** *Customer Pareto Curve (`v_customer_rfm`)*
  - X-axis: Customer Percentile Bucket (deciles of `revenue_rank`); Y-axis: `Cumulative GMV Share %` (`38.52%` at 10%, `53.84%` at 20%).

### Row 3 — Monthly Cohort Retention Heatmap
- **Visual 2.3 (Matrix Heatmap — 100% width):** *Monthly Acquisition Cohorts (`v_customer_cohorts`)*
  - Rows: `cohort_month` (`2016-09` through `2018-10`), `cohort_size`
  - Columns: `months_since_first_purchase` (`0..20`)
  - Values: `retention_rate_pct` with conditional teal shading (`0%` to `1%` scale for Month `1+`, excluding Month 0 `100%` from color saturation so repeat differences remain legible).
  - **Required Observation Limitation Banner:** Recent cohorts (`2018-06` onward) have truncated observation windows (`< 5` months before `2018-10-17`), and `2016-09`/`2016-12` have tiny denominators (`4` and `1` customers) causing volatile percentages.

---

## 4. Page 3 — Product & Seller Performance

**Primary Question:** *Which categories and products drive merchandise value, and how do unweighted seller averages differ from platform order-weighted performance?*

### Row 1 — 4 KPI Cards (Explicit Unweighted vs Weighted Distinction)
1. **Total Merchandise Value:** `R$ 13,591,643.70` *(112,650 items across 32,951 products)*
2. **Top 10 Categories Share:** `62.36%` (`74` category keys incl. `Uncategorized`)
3. **Cancellation Rate — Unweighted Seller Avg vs Platform Order-Weighted:** `2.35% (Seller Avg)` vs `0.63% (Platform Orders)`
4. **Late Delivery Rate — Unweighted Seller Avg vs Platform Order-Weighted:** `8.50% (Seller Avg)` vs `8.19% (Platform SLA-Eligible)`

### Row 2 — Category Pareto & Top Products
- **Visual 3.1 (Combo Bar + Line Chart — 55% width):** *Top 15 Categories Merchandise Value & Cumulative Share (`v_category_performance`)*
  - Displays English label with explicit `'Uncategorized'` (`1.32%` / `R$ 179,535.28`) and untranslated Portuguese categories kept visible when filtered.
- **Visual 3.2 (Table — 45% width):** *Top 20 Products by Merchandise Value (`v_product_performance`)*
  - Columns: `product_id`, `category_display_name`, `order_item_count`, `distinct_order_count`, `merchandise_value`, `avg_unit_price`.

### Row 3 — Seller Performance & Multi-Seller Attribution Safeguard
- **Visual 3.3 (Scatter Plot — 50% width):** *Seller Scale vs SLA Late Delivery Rate (`v_seller_performance`)*
  - X-axis: `distinct_order_count` (log scale or slicer `>= 10` orders); Y-axis: `late_delivery_rate_pct`; Bubble size: `merchandise_value`.
- **Visual 3.4 (Table + Methodology Note — 50% width):** *Top Sellers & Review Attribution Policy*
  - Columns: `seller_id`, `seller_state`, `distinct_order_count`, `merchandise_value`, `cancellation_rate_pct`, `late_delivery_rate_pct`, `single_seller_avg_review_score`, `multi_seller_exposed_reviews`.
  - **Callout:** Platform single-seller review average is `4.12` (unweighted seller avg `4.04`); `17` sellers fulfilled *only* multi-seller orders and intentionally display blank single-seller ratings.

---

## 5. Page 4 — Delivery & Logistics

**Primary Question:** *Where do delivery delays occur across states, and how do chronological anomalies and missing timestamps affect SLA coverage?*

### Row 1 — 5 KPI Cards
1. **SLA-Eligible Orders:** `95,097` (`95.63%` of `99,441` total orders)
2. **SLA-Excluded Orders:** `4,344` (`4.37%` — mutually exclusive breakdown shown below)
3. **Avg Actual Delivery Time:** `12.62 days` *(over `95,097` SLA-eligible orders)*
4. **Avg Estimated Delivery Time:** `23.75 days` *(avg variance: `-11.13 days` early)*
5. **Eligible Late Delivery Rate:** `8.19%` (`7,793 / 95,097` SLA-eligible orders)

### Row 2 — State-Level Delivery Comparison
- **Visual 4.1 (Filled Map / Horizontal Bar Chart — 55% width):** *Late Delivery Rate % & Avg Actual Days by Customer State (`v_delivery_performance_by_state`)*
  - Highlights high-volume `SP` (`5.96%` late, `8.80` days) vs `RJ` (`13.59%`, `15.38` days), `BA` (`14.08%`, `19.38` days), and smaller high-late states (`AL` `23.66%`, `MA` `20.00%`).
- **Visual 4.2 (Table — 45% width):** *State Logistics Scorecard* (`customer_state`, `total_orders`, `sla_eligible_orders`, `sla_coverage_pct`, `late_delivery_rate_pct`, `avg_actual_delivery_days`, `avg_estimated_delivery_days`, `avg_delivery_variance_days`).

### Row 3 — Transparent Denominator & Overlapping Exclusion Disclosure
- **Visual 4.3 (Decomposition / Two-Part Audit Table — 100% width):**
  - **Part A — Mutually Exclusive Partition of `99,441` Orders (Sums to 100%):**
    - `SLA-Eligible Delivered`: **95,097** (`95.63%`)
    - `Excluded — Non-Delivered Status`: **2,963** (`2.98%`)
    - `Excluded — Delivered with Chronological Anomaly`: **1,373** (`1.38%`)
    - `Excluded — Delivered Missing Delivery Timestamp`: **8** (`0.01%`)
  - **Part B — Overlapping Diagnostic Quality Flags (Do NOT Sum Together):**
    - `has_chronological_anomaly`: **1,382** (`1,373` delivered + `9` non-delivered)
    - `is_delivered_missing_timestamps`: **23** (`8` missing customer delivery date + `15` missing approved/carrier timestamps)
    - `is_canceled_with_delivery`: **6** (`canceled` orders carrying delivery timestamps)
    - `is_late_delivery` on excluded orders: **34** (excluded from SLA late rate due to chronological anomalies)
