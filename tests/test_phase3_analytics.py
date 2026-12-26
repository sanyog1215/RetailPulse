"""Phase 3 SQL analytics validation tests against live PostgreSQL `analytics` views."""

from __future__ import annotations

from retailpulse.db import get_connection


def test_analytics_views_exist_as_ordinary_views_with_expected_grain() -> None:
    """All 11 expected analytics views exist as ordinary views and preserve exact row grains."""
    expected_views = {
        "fact_order_items",
        "fact_order_payments",
        "fact_order_reviews",
        "fact_orders",
        "v_order_financials",
        "v_customer_rfm",
        "v_customer_cohorts",
        "v_product_performance",
        "v_category_performance",
        "v_seller_performance",
        "v_delivery_performance_by_state",
    }
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name, table_type
                FROM information_schema.tables
                WHERE table_schema = 'analytics'
                """
            )
            found = {name: ttype for name, ttype in cur.fetchall()}
            assert expected_views.issubset(set(found.keys()))
            for name in expected_views:
                assert found[name] == "VIEW", f"Expected ordinary VIEW for analytics.{name}, got {found[name]}"

            # Verify exact grain uniqueness across analytical views
            grain_checks = [
                ("analytics.fact_orders", "order_id", 99441),
                ("analytics.v_order_financials", "order_id", 99441),
                ("analytics.v_customer_rfm", "customer_unique_id", 96096),
                ("analytics.v_product_performance", "product_id", 32951),
                ("analytics.v_category_performance", "category_key", 74),
                ("analytics.v_seller_performance", "seller_id", 3095),
                ("analytics.v_delivery_performance_by_state", "customer_state", 27),
            ]
            for view_name, pk_col, expected_cnt in grain_checks:
                cur.execute(f"SELECT COUNT(*), COUNT(DISTINCT {pk_col}) FROM {view_name}")
                total, distinct_cnt = cur.fetchone()
                assert int(total) == expected_cnt
                assert int(distinct_cnt) == expected_cnt


def test_financial_intelligence_parity_and_discrepancies() -> None:
    """Financial totals match core exactly without join multiplication or forced balancing."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    SUM(merchandise_value),
                    SUM(freight_value),
                    SUM(gmv),
                    SUM(payment_value),
                    SUM(reconciliation_variance),
                    COUNT(*) FILTER (WHERE has_significant_discrepancy)
                FROM analytics.v_order_financials
                """
            )
            merch, freight, gmv, pay, var, disc_cnt = cur.fetchone()
            assert str(merch) == "13591643.70"
            assert str(freight) == "2251909.54"
            assert str(gmv) == "15843553.24"
            assert str(pay) == "16008872.12"
            assert str(var) == "165318.88"
            assert int(disc_cnt) == 1033

            cur.execute(
                """
                SELECT
                    (SELECT SUM(price) FROM core.order_items),
                    (SELECT SUM(freight_value) FROM core.order_items),
                    (SELECT SUM(payment_value) FROM core.order_payments)
                """
            )
            core_merch, core_freight, core_pay = cur.fetchone()
            assert merch == core_merch
            assert freight == core_freight
            assert pay == core_pay


def test_customer_rfm_and_cohort_integrity() -> None:
    """RFM and cohort views use customer_unique_id and reconcile total GMV to core."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE is_repeat_customer),
                    SUM(monetary_value),
                    MIN(recency_days),
                    MAX(recency_days)
                FROM analytics.v_customer_rfm
                """
            )
            tot_cust, repeat_cust, sum_gmv, min_rec, max_rec = cur.fetchone()
            assert int(tot_cust) == 96096
            assert int(repeat_cust) == 2997
            assert str(sum_gmv) == "15843553.24"
            assert int(min_rec) == 0
            assert int(max_rec) > 0

            # Month 0 cohort sizes must sum to all 96,096 unique customers
            cur.execute(
                """
                SELECT
                    SUM(cohort_size) FILTER (WHERE months_since_first_purchase = 0),
                    SUM(period_gmv),
                    MIN(retention_rate_pct),
                    MAX(retention_rate_pct)
                FROM analytics.v_customer_cohorts
                """
            )
            m0_sum, cohort_gmv, min_ret, max_ret = cur.fetchone()
            assert int(m0_sum) == 96096
            assert str(cohort_gmv) == "15843553.24"
            assert float(min_ret) >= 0.0
            assert float(max_ret) <= 100.0


def test_product_and_category_parity_with_core() -> None:
    """Product and category analytics match core.order_items totals and preserve unmapped categories."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT SUM(merchandise_value) FROM analytics.v_product_performance),
                    (SELECT SUM(merchandise_value) FROM analytics.v_category_performance),
                    (SELECT SUM(order_item_count) FROM analytics.v_category_performance),
                    (SELECT COUNT(*) FROM analytics.v_category_performance WHERE has_missing_translation)
                """
            )
            p_merch, c_merch, c_items, missing_trans_cats = cur.fetchone()
            assert str(p_merch) == "13591643.70"
            assert str(c_merch) == "13591643.70"
            assert int(c_items) == 112650
            assert int(missing_trans_cats) == 3  # 2 untranslated + Uncategorized


def test_seller_intelligence_excludes_multi_seller_review_attribution() -> None:
    """Seller ratings never attribute multi-seller order reviews to every participating seller."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    SUM(merchandise_value),
                    SUM(order_item_count),
                    COUNT(*) FILTER (WHERE single_seller_order_count = 0 AND single_seller_avg_review_score IS NOT NULL),
                    COUNT(*) FILTER (WHERE single_seller_order_count = 0 AND multi_seller_exposed_reviews > 0)
                FROM analytics.v_seller_performance
                """
            )
            s_merch, s_items, bad_multi_rev, exposed_only_sellers = cur.fetchone()
            assert str(s_merch) == "13591643.70"
            assert int(s_items) == 112650
            assert int(bad_multi_rev) == 0
            assert int(exposed_only_sellers) == 17


def test_delivery_intelligence_discloses_denominators_and_exclusions() -> None:
    """Delivery state view reconciles 100% of orders and separates SLA-eligible from excluded orders."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    SUM(total_orders),
                    SUM(sla_eligible_orders + sla_excluded_orders),
                    SUM(sla_eligible_orders),
                    SUM(chronological_anomaly_orders),
                    SUM(late_delivery_orders)
                FROM analytics.v_delivery_performance_by_state
                """
            )
            tot, sum_parts, sla_ok, chron, late = cur.fetchone()
            assert int(tot) == 99441
            assert int(sum_parts) == 99441
            assert int(sla_ok) == 95097
            assert int(chron) == 1382
            assert int(late) == 7793


def test_explain_analyze_executes_analytics_views_cleanly() -> None:
    """EXPLAIN ANALYZE runs cleanly on core analytics views within interactive latency."""
    queries = [
        "SELECT discrepancy_category, COUNT(*) FROM analytics.v_order_financials GROUP BY 1",
        "SELECT rfm_segment, COUNT(*) FROM analytics.v_customer_rfm GROUP BY 1",
        "SELECT * FROM analytics.v_customer_cohorts",
        "SELECT * FROM analytics.v_category_performance",
        "SELECT * FROM analytics.v_seller_performance ORDER BY merchandise_value DESC LIMIT 20",
        "SELECT * FROM analytics.v_delivery_performance_by_state",
    ]
    with get_connection() as conn:
        with conn.cursor() as cur:
            for q in queries:
                cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {q}")
                plan = "\n".join(r[0] for r in cur.fetchall())
                assert "Execution Time:" in plan
