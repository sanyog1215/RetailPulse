# RetailPulse — E-Commerce Business Performance & Customer Intelligence Platform

**RetailPulse** is an end-to-end E-Commerce Data Engineering, PostgreSQL Analytics, and Business Intelligence platform built on the Brazilian Olist E-Commerce Public Dataset. It transforms `1,550,922` raw CSV records across `9` source files into an audited PostgreSQL 17 warehouse (`raw` -> `core` -> `analytics`), reconciled star-schema views, and an interactive 4-page Power BI executive dashboard ([`bi/RetailPulse.pbix`](bi/RetailPulse.pbix)).

---

## Business Problem

Marketplace teams frequently struggle with fragmented transactional extracts where naive joins across line items, split payments, and order-level reviews inflate revenue (`M × N` join multiplication), obscure payment-vs-GMV variances, misattribute customer repeat behavior to order-scoped IDs, or misassign multi-seller order reviews. RetailPulse solves these failure modes by enforcing strict table-grain separation, transparent financial discrepancy auditing, persistent customer identity tracking, and defensible delivery SLA denominator governance.

---

## Architecture Diagram

```mermaid
flowchart LR
    CSV["Olist Source CSVs (9 files, 1,550,922 rows)<br/>data/raw/ (local only, gitignored)"]
    -->|Python 3.12 + Pandas Chunked Profiler| P1["Phase 1A/1B Profiling & 3NF Design<br/>reports/ & docs/"]
    CSV -->|SHA-256 Audited Python ETL| RAW["PostgreSQL 17: raw schema<br/>9 TEXT Staging Tables + Ingestion Audit"]
    RAW -->|Idempotent SQL Transformations| CORE["PostgreSQL 17: core schema<br/>9 Normalized 3NF Tables & Constraints"]
    CORE -->|11 Grain-Locked Ordinary Views| ANALYTICS["PostgreSQL 17: analytics schema<br/>4 Fact Views + 7 Analytical Marts"]
    ANALYTICS -->|Import Mode via Npgsql| PBI["Power BI Desktop (bi/RetailPulse.pbix)<br/>4 Pages · 40 Visuals · Unidirectional Star Schema"]
```

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Language & Processing** | Python `3.12.10`, Pandas, NumPy |
| **Database Engine** | PostgreSQL `17` (`retailpulse` database, dedicated non-superuser role `retailpulse_user`) |
| **DB Connectivity & Drivers** | Psycopg `3` (libpq client-side SCRAM-SHA-256 provisioning), SQLAlchemy, `python-dotenv` |
| **SQL Modeling & Analytics** | Normalized 3NF DDL, CTEs, window functions, `EXPLAIN (ANALYZE, BUFFERS)` ordinary views |
| **Business Intelligence** | Microsoft Power BI Desktop (`2.161.851.0`), bundled Npgsql (`4.0.17.0`), DAX + Dynamic `FormatStringDefinition` (`pt-BR`) |
| **Automated Testing** | `pytest` (`60` automated tests spanning environment, provisioning, profiling, ETL, analytics, and BI benchmarks) |

---

## Dataset Information

- **Source:** Brazilian Olist E-Commerce Public Dataset (`data/raw/`, kept local and excluded from Git via [`.gitignore`](.gitignore))
- **Coverage:** `2016-09` through `2018-10` (`9` CSV files, `1,550,922` total raw rows, `52` columns)
- **Source Inventory:**
  - `olist_customers_dataset.csv` (`99,441` rows)
  - `olist_geolocation_dataset.csv` (`1,000,163` raw rows -> `738,332` deduplicated points -> `19,177` ZIP prefix records incl. `162` placeholders)
  - `olist_order_items_dataset.csv` (`112,650` items)
  - `olist_order_payments_dataset.csv` (`103,886` payment rows)
  - `olist_order_reviews_dataset.csv` (`99,224` review rows)
  - `olist_orders_dataset.csv` (`99,441` orders across `96,096` persistent `customer_unique_id` buyers)
  - `olist_products_dataset.csv` (`32,951` products)
  - `olist_sellers_dataset.csv` (`3,095` sellers)
  - `product_category_name_translation.csv` (`71` mapped categories + `2` observed untranslated categories preserved in `core`)

---

## Power BI Dashboard Screenshots

Interactive workbook: [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix) (`69.14 MiB` / `72,503,771` bytes, Import mode, Brazilian BRL formatting `R$ 15.843.553,24`).

### Page 1 — Executive Overview
![Page 1 — Executive Overview](bi/screenshots/page1_executive_overview.png)

### Page 2 — Customer Intelligence
![Page 2 — Customer Intelligence](bi/screenshots/page2_customer_intelligence.png)

### Page 3 — Product & Seller Performance
![Page 3 — Product & Seller Performance](bi/screenshots/page3_product_seller_performance.png)

### Page 4 — Delivery & Logistics
![Page 4 — Delivery & Logistics](bi/screenshots/page4_delivery_logistics.png)

---

## Key Business Insights

All metrics reconcile directly between PostgreSQL `analytics.*` views and Power BI (`bi/RetailPulse.pbix`):

- **Financial Scale & Transparent Reconciliation:** Across `99,441` orders, Item Merchandise is `R$ 13.591.643,70`, Freight is `R$ 2.251.909,54`, **GMV** (`Merchandise + Freight`, distinct from Net Revenue) is **`R$ 15.843.553,24`**, and Total Tendered Payments are **`R$ 16.008.872,12`**, leaving a preserved net variance of **`+R$ 165.318,88`** driven by **`1,033`** discrepant orders (`772` itemless canceled/unavailable orders with payments, `241` payments exceeding GMV, `19` GMV exceeding payment, and `1` paymentless delivered order).
- **Customer Repeat & Pareto Concentration:** Across `96,096` persistent `customer_unique_id` buyers (`2018-10-17` reference date), `96.88%` (`93,099`) are one-time buyers and **`3.12%` (`2,997`)** are repeat buyers, with **Top 20% of customers generating `53.84%` of GMV** and weighted Month-1 cohort retention at **`0.48%`**.
- **Category & Seller Concentration:** `32,951` products span `74` category keys (`73` observed + `'Uncategorized'`); the **Top 10 categories drive `62.36%`** of merchandise value (led by `health_beauty` at `9.26%`). Across `3,095` sellers, unweighted seller averages (`2.35%` cancel, `8.50%` late, `4.04` 1-seller review) are explicitly separated from order-weighted platform metrics (`0.63%` cancel, `8.19%` late, `4.12` review), with `17` multi-seller-only sellers shielded from review misattribution.
- **Delivery SLA Coverage & Geography:** **`95,097` (`95.63%`)** of orders are SLA-eligible (`4,344` excluded across non-delivered statuses and timestamp/chronological anomalies), with **`8.19%` (`7,793`)** arriving late (`12.62` avg actual days vs `23.75` avg estimated days; `SP` `5.96%` late vs `RJ` `13.59%` and `BA` `14.08%`).

---

## Database & ETL Architecture

PostgreSQL 17 (`retailpulse`) enforces strict ownership (`retailpulse_user` non-superuser role) across three isolated schemas:

1. **`raw` Layer ([`sql/01_create_raw_tables.sql`](sql/01_create_raw_tables.sql)):** `9` all-`TEXT` staging tables preserving leading zeros, source spellings, duplicates, and ingestion audit columns (`source_filename`, `source_sha256`, `source_row_number`, `ingested_at`).
2. **`core` Layer ([`sql/02_create_core_tables.sql`](sql/02_create_core_tables.sql), [`sql/03_transform_raw_to_core.sql`](sql/03_transform_raw_to_core.sql)):** Normalized 3NF tables (`customers`, `orders`, `order_items`, `order_payments`, `order_reviews`, `products`, `sellers`, `product_categories`, `geolocation_by_zip`) with composite PKs, FK constraints, bounding-box screening, quality flags, and SHA-256 idempotency.
3. **`analytics` Layer ([`sql/04_create_analytics_views.sql`](sql/04_create_analytics_views.sql)):** `11` grain-locked ordinary views (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`, `v_order_financials`, `v_customer_rfm`, `v_customer_cohorts`, `v_product_performance`, `v_category_performance`, `v_seller_performance`, `v_delivery_performance_by_state`) consumed via Import mode with unidirectional `1:N` relationships.

### Key Project Artifacts

- **Phase 1A/1B Profiling & Data Model:** [`src/retailpulse/profiling.py`](src/retailpulse/profiling.py), [`scripts/profile_raw_data.py`](scripts/profile_raw_data.py), [`reports/data_quality_report.md`](reports/data_quality_report.md), [`docs/data_dictionary.md`](docs/data_dictionary.md), [`docs/database_design.md`](docs/database_design.md), [`docs/er_diagram.mmd`](docs/er_diagram.mmd), [`docs/data_relationships.md`](docs/data_relationships.md), [`docs/business_rules.md`](docs/business_rules.md)
- **Phase 2 ETL:** [`src/retailpulse/etl.py`](src/retailpulse/etl.py), [`scripts/run_etl.py`](scripts/run_etl.py), [`reports/etl_run_report.md`](reports/etl_run_report.md)
- **Phase 3 SQL Analytics:** [`sql/04_create_analytics_views.sql`](sql/04_create_analytics_views.sql), [`docs/analytics_metric_dictionary.md`](docs/analytics_metric_dictionary.md), [`reports/phase3_analytics_report.md`](reports/phase3_analytics_report.md)
- **Phase 4 Power BI:** [`bi/README.md`](bi/README.md), [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix), [`docs/powerbi_setup_and_connection.md`](docs/powerbi_setup_and_connection.md), [`docs/dashboard_specification.md`](docs/dashboard_specification.md), [`docs/bi_kpi_mapping.md`](docs/bi_kpi_mapping.md), [`reports/phase4_bi_validation_report.md`](reports/phase4_bi_validation_report.md)

---

## Setup Instructions

1. **Create virtual environment & install dependencies:**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. **Place Olist CSV files locally under `data/raw/`** (never committed to Git).
3. **Provision PostgreSQL interactively** (admin credentials kept in memory only; uses libpq client-side SCRAM-SHA-256 verification and writes `.env` for `retailpulse_user`):
   ```powershell
   .\.venv\Scripts\python.exe scripts\provision_postgres.py
   ```
4. **Run Phase 1A Profiling & Phase 2 ETL:**
   ```powershell
   .\.venv\Scripts\python.exe scripts\profile_raw_data.py
   .\.venv\Scripts\python.exe scripts\run_etl.py
   ```
5. **Open [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix)** in Power BI Desktop (`2.161+`) to explore cached data immediately or refresh `analytics.*` views against PostgreSQL as `retailpulse_user` (see [`docs/powerbi_setup_and_connection.md`](docs/powerbi_setup_and_connection.md)).

---

## Testing Instructions

Run the complete `60`-test validation suite (`tests/test_environment.py`, `tests/test_provision_postgres.py`, `tests/test_profiling.py`, `tests/test_phase2_etl.py`, `tests/test_phase3_analytics.py`, `tests/test_phase4_bi_benchmarks.py`):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Limitations & Assumptions

- **Historical & Partial Trailing Months:** Data spans `2016-09` to `2018-10`; `2018-09` and `2018-10` contain partial trailing activity, and recent cohorts (`2018-06+`) have right-censored retention horizons.
- **Preserved Timestamps & Taxonomies:** Source timestamps are stored as `TIMESTAMP WITHOUT TIME ZONE` without inventing timezones; `2` Portuguese categories lacking official translations remain `NULL` in `category_name_en`, and `610` unmapped products appear explicitly as `Uncategorized`.
- **SLA & Financial Transparency:** Zero-value records (`freight_value = 0`, `payment_value = 0`), `1,033` GMV-vs-payment discrepancies, and `4,344` SLA-excluded orders (non-delivered, chronological anomalies, missing timestamps) are preserved with explicit quality flags and denominators rather than deleted or forced to balance.
- **Binary Size Note:** [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix) (`69.14 MiB` / `72,503,771` bytes) is within GitHub's `100 MiB` hard per-file limit (above GitHub's `50 MiB` advisory warning; Git LFS is optional if frequent binary commits are expected).

---

## Dataset Attribution & Licensing

- **Source Dataset:** *Brazilian E-Commerce Public Dataset by Olist*, published by **Olist** on Kaggle, licensed under **CC BY-NC-SA 4.0** (Attribution-NonCommercial-ShareAlike 4.0 International).
- **Dataset-Derived Artifacts:** [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix) (contains an imported VertiPaq `DataModel` populated from `analytics.*` views), [`bi/screenshots/`](bi/screenshots/), empirical audit outputs in [`reports/`](reports/), and dataset-specific observations in [`docs/data_dictionary.md`](docs/data_dictionary.md) contain dataset-derived information governed by **CC BY-NC-SA 4.0**.
- **Independently Authored Code:** All Python pipelines, provisioning utilities, `pytest` suites, PostgreSQL DDL/analytical views (`sql/`, `src/`, `scripts/`, `tests/`), and architecture templates are independently authored engineering components.
- Full licensing & attribution details: see [`DATA_LICENSE.md`](DATA_LICENSE.md).
