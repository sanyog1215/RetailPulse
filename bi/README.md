# RetailPulse — Power BI Layer (Phase 4)

Power BI Desktop serves as the business intelligence presentation layer for RetailPulse, connecting in **Import mode** to the `analytics` schema in PostgreSQL 17 (`retailpulse` database) as `retailpulse_user`.

## Environment & Deliverable Status

- **Power BI Desktop:** `PBIDesktop.exe` `2.161.851.0 (26.12)` connecting via its bundled `Npgsql.dll` (`4.0.17.0`) PostgreSQL connector (`localhost:5432`, database `retailpulse`, role `retailpulse_user`, no separate driver installations).
- **Compiled Workbook:** [`RetailPulse.pbix`](RetailPulse.pbix) (`72,503,771` bytes; Import mode across all `11` `analytics.*` views, `3` model tables, `8` unidirectional `1:N` relationships, `4` report pages / `40` preserved visual containers, Brazilian BRL `FormatStringDefinition`, `yyyy-MM` cohort dates, and scrollbar-free scorecards).
- **Captured Page Screenshots:**
  - [Page 1 — Executive Overview](screenshots/page1_executive_overview.png)
  - [Page 2 — Customer Intelligence](screenshots/page2_customer_intelligence.png)
  - [Page 3 — Product & Seller Performance](screenshots/page3_product_seller_performance.png)
  - [Page 4 — Delivery & Logistics](screenshots/page4_delivery_logistics.png)
- **Supporting Specifications & Validation:**
  - [Connection & Setup Guide](../docs/powerbi_setup_and_connection.md)
  - [4-Page Dashboard Design Specification](../docs/dashboard_specification.md)
  - [KPI Mapping & DAX Specification](../docs/bi_kpi_mapping.md)
  - [Phase 4 BI Validation Report](../reports/phase4_bi_validation_report.md)

## Architectural Guardrails

- Connect **only** to `analytics.*` views (never `raw.*` or `core.*`).
- Model facts at explicit grain (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`) via `order_id` star-schema relationships to `fact_orders` (`1:N` unidirectional filtering) — **never** join items directly to payments or reviews.
- Keep `merchandise_value`, `freight_value`, `gmv`, and `payment_value` distinct; never label GMV as net revenue.
- Disclose delivery SLA denominators/exclusions, cohort right-censoring, and unweighted seller vs order-weighted platform metrics.
