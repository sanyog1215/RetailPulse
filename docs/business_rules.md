# RetailPulse Phase 1B — Finalized Business Rules & Remaining Uncertainties

This document records the finalized modelling rules (incorporating the four approved Phase 1B architecture decisions) and remaining open questions for downstream analytics.

---

## 1. `customer_id` vs `customer_unique_id` (Decision 4)
- **Rule:** Preserve `customer_id` as the **source-record primary key** of `core.customers` (`99,441` rows, `1:1` with `core.orders`) representing the order-time customer snapshot (`zip_code_prefix`, `city`, `state`). Preserve `customer_unique_id` (`96,096` distinct values; `3,345` repeat order occurrences) as a **non-unique indexed persistent customer identity** for cohort, retention, and LTV analytics.

## 2. Composite Keys in `order_items` and `order_payments`
- **Rule:** `core.order_items` uses `PRIMARY KEY (order_id, order_item_id)` (`112,650` rows) and `core.order_payments` uses `PRIMARY KEY (order_id, payment_sequential)` (`103,886` rows). Neither table relies on synthetic surrogate keys, and `(order_id, product_id, seller_id)` is never treated as unique because identical items in an order receive distinct `order_item_id` sequence numbers.

## 3. Composite Candidate Key in `order_reviews`
- **Rule:** `core.order_reviews` uses `PRIMARY KEY (review_id, order_id)` (`99,224` rows). Because `789` `review_id`s appear across 2–3 orders (`98,410` distinct `review_id`s) and `547` orders have 2–3 reviews (`98,673` distinct `order_id`s), `review_id` is indexed non-uniquely and never constrained `UNIQUE`.

## 4. Geolocation Deduplication, Modal Selection & Placeholders (Decisions 1 & 3)
- **Rule:**
  1. Remove exact duplicate rows from `raw.olist_geolocation_dataset` (`1,000,163` $\rightarrow$ `738,332` deduplicated rows across `19,015` prefixes).
  2. Apply coarse **rectangular bounding-box screening** ($\text{lat} \in [-34.0, 5.5], \text{lng} \in [-74.5, -28.5]$), separating `738,305` in-box points from `27` out-of-box points (`4` observed prefixes — `18243`, `78131`, `83252`, `95130` — have 0 in-box points and retain `NULL` coordinates).
  3. Compute `median_lat` and `median_lng` across deduplicated, bounding-box-valid coordinates per `zip_code_prefix`.
  4. Select `canonical_city` and `canonical_state` deterministically from deduplicated rows using mode with alphabetical tie-breaking (`ORDER BY count DESC, value ASC`), and set `has_city_ambiguity` (`8,556` prefixes) and `has_state_ambiguity` (`8` prefixes).
  5. Seed **162 placeholder rows** (`is_placeholder = TRUE`, nullable `median_lat`, `median_lng`, `canonical_city`, `canonical_state` all `NULL`) for all `157` customer and `7` seller referenced-but-unmapped prefixes (`2` shared), yielding `19,177` rows and 100% FK target coverage.
- **Screening vs True Boundary Validation:** Rectangular bounding-box screening removes gross cross-hemisphere geocoding errors but does **not** perform true polygon/state-boundary validation (points inside the box may still fall in ocean or bordering countries, or conflict with `canonical_state`).

## 5. Leading-Zero Postal Codes
- **Rule:** Store all `zip_code_prefix` attributes across `raw`, `core`, and `analytics` as `CHAR(5)` / `TEXT` (`CHECK (zip_code_prefix ~ '^[0-9]{5}$')`), preserving leading zeros on `23,995` customer rows, `245,733` geolocation rows, and `1,027` seller rows.

## 6. Missing Product Categories and Unmapped Categories (Decision 2)
- **Rule:** Include all **73** observed non-null product categories in `core.product_categories`: the `71` translated categories from `product_category_name_translation.csv` plus the `2` untranslated categories (`'pc_gamer'`, `'portateis_cozinha_e_preparadores_de_alimentos'`) with `category_name_en = NULL` and `is_translation_missing = TRUE`. Never invent translations. Keep `core.products.product_category_name` nullable (`610` uncategorized products / `1,603` order items) with a nullable FK to `core.product_categories`.

## 7. Orders Without Line Items
- **Rule:** Retain all `99,441` orders in `core.orders`, including the `775` orders (`unavailable`: 603, `canceled`: 164, `created`: 5, `invoiced`: 2, `shipped`: 1) that have 0 rows in `core.order_items`.

## 8. Timestamp Sequence Anomalies
- **Rule:** Preserve all source timestamps verbatim as `TIMESTAMP WITHOUT TIME ZONE` without assuming UTC/BRT offsets. Flag `core.orders.has_chronological_anomaly = TRUE` when workflow inversions occur (`order_approved_at > order_delivered_carrier_date`: 1,359; `order_purchase_timestamp > order_delivered_carrier_date`: 166; `order_approved_at > order_delivered_customer_date`: 61; `order_delivered_carrier_date > order_delivered_customer_date`: 23), while distinguishing late deliveries (`order_delivered_customer_date > order_estimated_delivery_date`: 7,827) as legitimate business SLA events.

## 9. Orders Without Payments or Reviews
- **Rule:** `core.order_payments` (`1` delivered order has 0 payment rows) and `core.order_reviews` (`768` orders have 0 review rows) are `0..N` child tables; analytical queries from `core.orders` must use `LEFT JOIN` (or pre-aggregated order summaries).

## 10. Prevention of Financial Join Multiplication
- **Rule:** Because `9,803` orders have $>1$ item, `2,961` have $>1$ payment row, `275` have **both**, and `1,278` span $>1$ seller, `analytics` must separate fact grains (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`) and aggregate each table independently at `order_id` grain before comparing `GMV` (`15,843,553.24`) against `payment_value` (`16,008,872.12`).

---

## 11. Remaining Unresolved Assumptions (For Downstream Phase 2/4 Confirmation)

1. **Polygon / State Geographic Validation:** Whether future spatial enrichment should integrate official Brazilian IBGE municipal/state polygons to verify coordinates inside the bounding box and resolve the `8` multi-state prefixes beyond modal selection.
2. **Untranslated Categories (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`):** Whether English BI dashboards will display `COALESCE(category_name_en, category_name_pt)` or wait for an approved human translation dictionary update.
3. **Zero-Value Financial & Physical Edge Cases:** Preserving `payment_type = 'not_defined'` (3 rows with `0.00`), `payment_installments = 0` (2 credit-card rows), `freight_value = 0` (383 items), and `product_weight_g = 0` (4 products) in `core` is assumed unless domain stakeholders request exclusion rules in `analytics`.
4. **Source Timezone Semantics:** Confirm whether `TIMESTAMP WITHOUT TIME ZONE` timestamps should remain un-shifted in `analytics` or be explicitly documented as local Brazilian time (`America/Sao_Paulo`) once verified outside the raw CSVs.
5. **Delivered Orders Missing Lifecycle Dates & Canceled Orders with Delivery Dates:** Confirm whether the `14` `delivered` orders missing `order_approved_at`, `2` missing `order_delivered_carrier_date`, `8` missing `order_delivered_customer_date`, and `6` `canceled` orders with non-null `order_delivered_customer_date` should simply be flagged/excluded from delivery-cycle SLA averages in `analytics`.
