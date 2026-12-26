# RetailPulse — Power BI Layer (Phase 5)

Power BI Desktop serves as the primary business intelligence dashboard for RetailPulse, connecting to the `analytics` schema in PostgreSQL (`retailpulse` database).

To prevent metric drift and join inflation:
- Facts are modeled at explicit grain (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`).
- Merchandise value, freight value, GMV, and payment value are tracked as distinct measures.
- Order-level reviews are never attributed directly to individual sellers on multi-seller orders without explicit methodology flags.
