"""Phase 4 BI KPI benchmark reconciliation tests against PostgreSQL `analytics` views."""

from __future__ import annotations

from retailpulse.db import get_connection


def test_phase4_delivery_mutually_exclusive_and_overlapping_exclusions() -> None:
    """Verify exact mutually exclusive SLA exclusion partition vs overlapping diagnostic flags."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE is_sla_eligible),
                    COUNT(*) FILTER (WHERE NOT is_sla_eligible),
                    COUNT(*) FILTER (WHERE order_status <> 'delivered'),
                    COUNT(*) FILTER (WHERE order_status = 'delivered' AND has_chronological_anomaly),
                    COUNT(*) FILTER (WHERE order_status = 'delivered' AND NOT has_chronological_anomaly AND order_delivered_customer_date IS NULL),
                    COUNT(*) FILTER (WHERE has_chronological_anomaly),
                    COUNT(*) FILTER (WHERE is_delivered_missing_timestamps),
                    COUNT(*) FILTER (WHERE is_canceled_with_delivery),
                    ROUND(AVG(actual_delivery_days) FILTER (WHERE is_sla_eligible)::NUMERIC, 2),
                    ROUND(AVG(estimated_delivery_days) FILTER (WHERE is_sla_eligible)::NUMERIC, 2),
                    ROUND(AVG(delivery_variance_days) FILTER (WHERE is_sla_eligible)::NUMERIC, 2)
                FROM analytics.fact_orders
                """
            )
            (
                tot,
                sla_ok,
                sla_excl,
                non_deliv,
                deliv_chron,
                deliv_no_date,
                all_chron,
                deliv_miss_ts,
                canc_deliv,
                avg_act,
                avg_est,
                avg_var,
            ) = cur.fetchone()

            assert int(tot) == 99441
            assert int(sla_ok) == 95097
            assert int(sla_excl) == 4344
            # Mutually exclusive partition sums exactly to 4,344 excluded orders
            assert int(non_deliv) == 2963
            assert int(deliv_chron) == 1373
            assert int(deliv_no_date) == 8
            assert int(non_deliv) + int(deliv_chron) + int(deliv_no_date) == int(sla_excl)
            # Overlapping diagnostic flags do NOT sum to 4,344
            assert int(all_chron) == 1382
            assert int(deliv_miss_ts) == 23
            assert int(canc_deliv) == 6
            # Order-weighted delivery averages
            assert str(avg_act) == "12.62"
            assert str(avg_est) == "23.75"
            assert str(avg_var) == "-11.13"


def test_phase4_unweighted_seller_vs_order_weighted_platform_metrics() -> None:
    """Confirm unweighted seller averages stay distinct from order-weighted platform metrics."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    ROUND(AVG(cancellation_rate_pct)::NUMERIC, 2),
                    ROUND(AVG(late_delivery_rate_pct) FILTER (WHERE sla_eligible_order_count > 0)::NUMERIC, 2),
                    ROUND(AVG(single_seller_avg_review_score) FILTER (WHERE single_seller_review_count > 0)::NUMERIC, 2),
                    ROUND((SELECT COUNT(*) FILTER (WHERE order_status = 'canceled') * 100.0 / COUNT(*) FROM analytics.fact_orders)::NUMERIC, 2),
                    ROUND((SELECT COUNT(*) FILTER (WHERE is_sla_eligible AND is_late_delivery) * 100.0 / COUNT(*) FILTER (WHERE is_sla_eligible) FROM analytics.fact_orders)::NUMERIC, 2),
                    ROUND((SELECT AVG(review_score)::NUMERIC FROM analytics.fact_order_reviews WHERE order_distinct_seller_count = 1), 2)
                FROM analytics.v_seller_performance
                """
            )
            unw_canc, unw_late, unw_rev, plat_canc, plat_late, plat_rev = cur.fetchone()
            assert str(unw_canc) == "2.35"
            assert str(unw_late) == "8.50"
            assert str(unw_rev) == "4.04"
            assert str(plat_canc) == "0.63"
            assert str(plat_late) == "8.19"
            assert str(plat_rev) == "4.12"


def test_phase4_monthly_trend_and_discrepancy_reconciliation() -> None:
    """Verify monthly sums and discrepancy breakdown match Executive Overview benchmarks."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH monthly AS (
                    SELECT
                        DATE_TRUNC('month', order_purchase_timestamp)::DATE AS m,
                        COUNT(*) AS orders,
                        SUM(gmv) AS gmv,
                        SUM(payment_value) AS pay_val
                    FROM analytics.fact_orders
                    GROUP BY 1
                )
                SELECT COUNT(*), SUM(orders), SUM(gmv), SUM(pay_val)
                FROM monthly
                """
            )
            months, orders_sum, gmv_sum, pay_sum = cur.fetchone()
            assert int(months) == 25
            assert int(orders_sum) == 99441
            assert str(gmv_sum) == "15843553.24"
            assert str(pay_sum) == "16008872.12"
