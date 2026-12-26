# RetailPulse Phase 4 — BI Implementation & Validation Report

## 1. Environment & Deliverable Scope

- **Power BI Desktop Detection:** Verified `C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe` version `2.161.851.0 (26.12)` and bundled ADO.NET provider `Npgsql.dll` (`4.0.17.0`) inside `bin\ADO.NET Providers\Npgsql\`. No separate Npgsql or PostgreSQL ODBC drivers were installed.
- **PostgreSQL Connectivity Check:** Verified live Import-mode connectivity to `localhost:5432`, database `retailpulse` (PostgreSQL `17.9` / `170009`) as dedicated non-superuser `retailpulse_user` (with `Encryption Support` unencrypted local confirmation).
- **Delivered Report Binary & Visuals:**
  - [`bi/RetailPulse.pbix`](../bi/RetailPulse.pbix) (`72,503,771` bytes; VertiPaq `DataModel` `72,463,298` bytes; `14` model tables, `8` unidirectional `1:N` relationships, `40` preserved visual containers across `4` report pages).
  - Re-open check passed (`REOPEN_Issues=False`, `REOPEN_RefreshPending=False`, `REOPEN_ErrorDialog=False`), rendering all Page 1 KPIs from cached Import storage immediately.
  - All 4 page screenshots verified visually under `bi/screenshots/`:
    - [`page1_executive_overview.png`](../bi/screenshots/page1_executive_overview.png)
    - [`page2_customer_intelligence.png`](../bi/screenshots/page2_customer_intelligence.png)
    - [`page3_product_seller_performance.png`](../bi/screenshots/page3_product_seller_performance.png)
    - [`page4_delivery_logistics.png`](../bi/screenshots/page4_delivery_logistics.png)

---

## 2. Architecture & Connection Validation

- **Source Schema:** Strictly `analytics.*` ordinary views (`11` views verified in PostgreSQL 17). Zero modifications made to `raw.*` or `core.*` tables.
- **Recommended Mode:** **Import Mode** (VertiPaq in-memory engine). Recomputed view queries take `160 ms – 1,014 ms` in PostgreSQL; Import mode eliminates per-slicer query latency and enables full DAX support for the historical dataset (`2016-09` to `2018-10`).
- **Join-Multiplication Protection:** Star-schema relationships connect `fact_order_items`, `fact_order_payments`, and `fact_order_reviews` independently to `fact_orders` (`1:N` unidirectional). Order-level GMV and Payments are read from pre-aggregated `fact_orders` (`v_order_financials`).

---

## 3. PostgreSQL Reconciliation Benchmarks (All 4 Pages)

| Domain | Metric | Observed PostgreSQL Benchmark | Reconciliation Notes |
|---|---|---:|---|
| **Financials** | Merchandise Value | `13,591,643.70` | Matches `core.order_items` (`112,650` rows) |
| **Financials** | Freight Value | `2,251,909.54` | Matches `core.order_items` |
| **Financials** | GMV (`Merch + Freight`) | `15,843,553.24` | Never labeled net revenue |
| **Financials** | Payment Value | `16,008,872.12` | Matches `core.order_payments` (`103,886` rows) |
| **Financials** | Net Variance (`Pay - GMV`) | `+165,318.88` | Preserved transparently (never forced to 0) |
| **Financials** | Significant Discrepancies (`>0.05`) | `1,033` orders | `772` itemless w/ payment, `241` pay > GMV, `19` GMV > pay, `1` paymentless delivered |
| **Customers** | Persistent `customer_unique_id` | `96,096` | `93,099` one-time (`96.88%`), `2,997` repeat (`3.12%`) |
| **Customers** | Top 10% / Top 20% GMV Share | `38.52%` / `53.84%` | Reference date: `2018-10-17` |
| **Cohorts** | Weighted Month-1 Retention | `0.48%` (`461 / 95,765`) | `25` cohorts; `2018-06+` cohorts have truncated horizons |
| **Products** | Top 10 Categories Merch Share | `62.36%` | `health_beauty` #1 (`9.26%`); `Uncategorized` (`1.32%`) & 2 untranslated explicit |
| **Sellers** | Cancellation Rate (Unweighted vs Platform) | `2.35%` vs `0.63%` | `3,095` sellers vs `99,441` platform orders |
| **Sellers** | Late Rate (Unweighted vs Platform) | `8.50%` vs `8.19%` | Computed strictly over SLA-eligible orders |
| **Sellers** | Single-Seller Review (Unweighted vs Platform) | `4.04` vs `4.12` | `17` multi-seller-only sellers kept `NULL` |
| **Delivery** | SLA-Eligible vs Excluded Orders | `95,097` (`95.63%`) vs `4,344` (`4.37%`) | Mutually exclusive: `2,963` non-delivered + `1,373` delivered w/ chron anomaly + `8` delivered missing delivery date |
| **Delivery** | Overlapping Quality Flags | `1,382` chron; `23` missing ts; `6` canceled w/ deliv | Disclosed separately from mutually exclusive partition |
| **Delivery** | SLA-Eligible Late Rate / Avg Days | `8.19%` (`7,793`) / `12.62` actual (`23.75` est) | `34` raw late orders excluded due to chronological anomalies |

---

## 4. Interactive Validation, Cross-Filtering & Test Suite Verification

- **All 40 Visuals Validated Clean (Final Visual Polish):** Every card, slicer, combo/bar/line chart, table, and matrix across all 4 pages rendered live PostgreSQL values with `ERROR=False` when reopening `bi/RetailPulse.pbix`, preserving all 40 visual IDs, existing DAX measures, relationships, and SQL views.
- **Brazilian BRL, Date & Percentage Formatting Applied:** Dynamic `FormatStringDefinition` renders Brazilian BRL separators (`R$ 15.843.553,24`, `R$ 16.008.872,12`, `+R$ 165.318,88`, `R$ 13.591.643,70`, `R$ 1.397,12`) across cards and tables while keeping chart Y-axes cleanly scaled (`R$ 0M`, `R$ 1M`, `R$ 2M`). Cohort dates render consistently as `yyyy-MM` (`2016-09`..`2017-09`), and scorecard percentages (`95.60%`, `5.96%`, `0.09%`, `11.69%`) consistently include `%`.
- **Horizontal Scrollbars Eliminated:** Explicit column widths, concise headers, and `8.5pt` typography removed horizontal scrollbars on `Order Status Breakdown`, `RFM Segment Summary`, `Top 15 Products`, `Top 20 Sellers`, and `State Delivery Scorecard`.
- **Interactive Cross-Filtering Verified (`Order Status = delivered`):** Filtering Page 1 to `delivered` dynamically updated cards and visuals to match PostgreSQL's `delivered` row (`Total Orders: 99,441 -> 96,478`, `GMV: R$ 15.843.553,24 -> R$ 15.419.773,75`, `Total Payments: R$ 16.008.872,12 -> R$ 15.422.461,77`, `Reconciliation Variance: +R$ 165.318,88 -> +R$ 2.688,02`) and restored unfiltered totals when cleared.
- **Automated Test Suite (`pytest -v`):** **`60 passed`** across `tests/test_environment.py`, `tests/test_profiling.py`, `tests/test_provision_postgres.py`, `tests/test_phase2_etl.py`, `tests/test_phase3_analytics.py`, and `tests/test_phase4_bi_benchmarks.py`. No changes were made to `raw` or `core` database objects or source CSV files.
