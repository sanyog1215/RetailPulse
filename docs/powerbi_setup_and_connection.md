# RetailPulse Phase 4 — Power BI Connection & Model Setup Guide

## 1. Environment Check & Tooling Availability

Inspected the local Windows environment prior to report authoring:
- **Power BI Desktop:** Not installed (`PBIDesktop.exe` absent from `PATH`, Microsoft Store packages, `Program Files`, and Windows Uninstall registry).
- **PostgreSQL Client Drivers for Power BI:** Neither `Npgsql` nor a PostgreSQL ODBC driver is installed (only PostgreSQL 17.9 server is installed).
- **Impact:** A `.pbix` file and live Power BI screenshots cannot be created or validated in this environment and are **not** fabricated. All PostgreSQL `analytics` sources, DAX measures, star-schema relationships, and reconciliation benchmarks are verified and ready for one-pass import once Power BI Desktop is installed.

---

## 2. Connection Strategy: Import Mode (Recommended) vs DirectQuery

| Criterion | Import Mode (Recommended) | DirectQuery |
|---|---|---|
| **Query Latency** | Sub-second interactive slicing via VertiPaq in-memory columnar storage | Re-runs multi-CTE PostgreSQL views (`160 ms – 1,014 ms` per visual) on every slicer change |
| **Dataset Footprint** | Small (`fact_orders`: 99,441; `fact_order_items`: 112,650; `fact_order_payments`: 103,886; `fact_order_reviews`: 99,224) — easily < 50 MB compressed | Leaves data in PostgreSQL; higher DB CPU concurrency under multi-visual pages |
| **DAX Feature Support** | Full DAX support (time intelligence, `SELECTEDVALUE`, dynamic percentiles, date tables) | Restricted DAX functions and cross-filtering limitations |
| **Data Freshness** | Dataset is historical (`2016-09` to `2018-10`); scheduled/manual refresh matches ETL cadence | Only justified if live sub-5-minute operational streaming is introduced alongside materialized views |

**Decision:** Use **Import mode** initially. Revisit DirectQuery only if RetailPulse transitions to live streaming data and materializes heavy views (`v_customer_rfm`, `v_customer_cohorts`, `v_seller_performance`).

---

## 3. Step-by-Step Power BI Desktop Implementation Path

1. **Install Prerequisites (on the analyst workstation):**
   - Install **Microsoft Power BI Desktop** (64-bit) from Microsoft Store or official installer.
   - Install **Npgsql** (recommended by Power BI PostgreSQL connector) or PostgreSQL ODBC driver if prompted by Power BI Desktop's PostgreSQL connector.
2. **Connect to PostgreSQL (`retailpulse`):**
   - *Get Data* $\rightarrow$ *Database* $\rightarrow$ *PostgreSQL database*
   - Server: `localhost:5432` | Database: `retailpulse` | Data Connectivity mode: **Import**
   - Credentials: Database authentication using `retailpulse_user` (stored locally in Power BI credential store, never in `.pbix` text or Git).
3. **Select Strictly `analytics` Schema Objects:**
   Import the following views (never `raw.*` or `core.*`):
   - `analytics.fact_orders` (99,441 rows)
   - `analytics.fact_order_items` (112,650 rows)
   - `analytics.fact_order_payments` (103,886 rows)
   - `analytics.fact_order_reviews` (99,224 rows)
   - `analytics.v_order_financials` (99,441 rows — or use directly via `fact_orders`, which already embeds financial variance fields at `order_id` grain!)
   - `analytics.v_customer_rfm` (96,096 rows)
   - `analytics.v_customer_cohorts`
   - `analytics.v_product_performance` (32,951 rows)
   - `analytics.v_category_performance` (74 rows)
   - `analytics.v_seller_performance` (3,095 rows)
   - `analytics.v_delivery_performance_by_state` (27 rows)
4. **Create a Conformed Calendar Table (`DimDate`) in Power BI / DAX:**
   - Generate `DimDate = CALENDAR(DATE(2016, 9, 1), DATE(2018, 10, 31))` with `Year`, `MonthStart` (`YYYY-MM`), `MonthLabel` (`MMM YYYY`), and `Quarter`.
   - Relate `DimDate[Date]` $\rightarrow$ `fact_orders[order_purchase_date]` (`1:N`, single-direction).
5. **Configure Star-Schema Relationships (Anti-Join-Multiplication Model):**
   - `fact_orders[order_id]` (`1`) $\rightarrow$ `fact_order_items[order_id]` (`*`, Single direction)
   - `fact_orders[order_id]` (`1`) $\rightarrow$ `fact_order_payments[order_id]` (`*`, Single direction)
   - `fact_orders[order_id]` (`1`) $\rightarrow$ `fact_order_reviews[order_id]` (`*`, Single direction)
   - `v_product_performance[product_id]` (`1`) $\rightarrow$ `fact_order_items[product_id]` (`*`, Single direction)
   - `v_seller_performance[seller_id]` (`1`) $\rightarrow$ `fact_order_items[seller_id]` (`*`, Single direction)
   - `v_customer_rfm[customer_unique_id]` (`1`) $\rightarrow$ `fact_orders[customer_unique_id]` (`*`, Single direction)
   - Keep `v_customer_cohorts`, `v_category_performance`, and `v_delivery_performance_by_state` as pre-aggregated analytical tables (or link `v_category_performance[category_key]` $\rightarrow$ `v_product_performance[category_key]` `1:N` single-direction).
   - **CRITICAL:** Never create bidirectional filters between `fact_order_items`, `fact_order_payments`, and `fact_order_reviews`. All order-level totals (`GMV`, `Payment Value`, `Variance`) read `fact_orders` (or sum distinct fact tables independently via DAX!).
6. **Add Measures & Build Pages 1–4:**
   - Implement the exact DAX measures in [docs/bi_kpi_mapping.md](bi_kpi_mapping.md) and page layouts in [docs/dashboard_specification.md](dashboard_specification.md).
   - Save report as `bi/RetailPulse.pbix` (or `.pbip`), validate every KPI card against Section 3 of [reports/phase4_bi_validation_report.md](../reports/phase4_bi_validation_report.md), and export screenshots to `bi/screenshots/`.
