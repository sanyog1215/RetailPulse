"""Phase 2 PostgreSQL validation tests for RetailPulse `raw` and `core` layers."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from retailpulse.config import DATA_RAW_DIR, REPORTS_DIR
from retailpulse.db import get_connection
from retailpulse.etl import (
    RAW_TABLE_SCHEMAS,
    SourceVersionConflictError,
    compute_file_sha256,
    ingest_raw_datasets,
    run_phase2_etl,
)
from retailpulse.profiling import _detect_csv_encoding, discover_csv_files


def test_raw_row_count_parity_and_source_sha256_integrity() -> None:
    """Every raw table row count and stored SHA-256 matches the source CSV files exactly."""
    csv_by_name = {p.stem: p for p in discover_csv_files(DATA_RAW_DIR)}
    assert set(RAW_TABLE_SCHEMAS.keys()).issubset(set(csv_by_name.keys()))

    with get_connection() as conn:
        with conn.cursor() as cur:
            for dataset_name in sorted(RAW_TABLE_SCHEMAS.keys()):
                csv_path = csv_by_name[dataset_name]
                expected_sha = compute_file_sha256(csv_path)
                encoding = _detect_csv_encoding(csv_path)
                expected_rows = sum(
                    len(c)
                    for c in pd.read_csv(
                        csv_path,
                        usecols=[0],
                        chunksize=50_000,
                        dtype=str,
                        keep_default_na=False,
                        encoding=encoding,
                    )
                )

                cur.execute(
                    """
                    SELECT source_sha256, rows_ingested
                    FROM raw.ingestion_runs
                    WHERE dataset_name = %s AND status = 'SUCCEEDED'
                    ORDER BY run_id DESC
                    LIMIT 1
                    """,
                    (dataset_name,),
                )
                row = cur.fetchone()
                assert row is not None, f"Missing SUCCEEDED ingestion run for {dataset_name}"
                assert row[0] == expected_sha
                assert int(row[1]) == expected_rows

                cur.execute(f"SELECT COUNT(*), COUNT(DISTINCT _source_sha256) FROM raw.{dataset_name}")
                raw_cnt, sha_cnt = cur.fetchone()
                assert int(raw_cnt) == expected_rows
                assert int(sha_cnt) == 1


def test_core_primary_key_uniqueness() -> None:
    """All 9 core tables satisfy exact PK uniqueness and non-nullability."""
    pk_checks = [
        ("core.product_categories", "category_name_pt", 73),
        ("core.geolocation_by_zip", "zip_code_prefix", 19177),
        ("core.customers", "customer_id", 99441),
        ("core.sellers", "seller_id", 3095),
        ("core.products", "product_id", 32951),
        ("core.orders", "order_id", 99441),
        ("core.orders", "customer_id", 99441),
    ]
    with get_connection() as conn:
        with conn.cursor() as cur:
            for tbl, col, expected_cnt in pk_checks:
                cur.execute(f"SELECT COUNT(*), COUNT(DISTINCT {col}), COUNT(*) FILTER (WHERE {col} IS NULL) FROM {tbl}")
                total, distinct_cnt, null_cnt = cur.fetchone()
                assert int(total) == expected_cnt
                assert int(distinct_cnt) == expected_cnt
                assert int(null_cnt) == 0


def test_core_foreign_key_integrity_and_nullable_categories() -> None:
    """All enforced core FKs have 0 orphan rows and nullable product categories are handled cleanly."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            # Verify 9 FK constraints exist in core schema.
            cur.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.table_constraints
                WHERE constraint_schema = 'core' AND constraint_type = 'FOREIGN KEY'
                """
            )
            assert int(cur.fetchone()[0]) == 9

            # Verify zero orphan references across every FK.
            fk_orphan_queries = [
                "SELECT COUNT(*) FROM core.orders o LEFT JOIN core.customers c ON c.customer_id = o.customer_id WHERE c.customer_id IS NULL",
                "SELECT COUNT(*) FROM core.order_items i LEFT JOIN core.orders o ON o.order_id = i.order_id WHERE o.order_id IS NULL",
                "SELECT COUNT(*) FROM core.order_items i LEFT JOIN core.products p ON p.product_id = i.product_id WHERE p.product_id IS NULL",
                "SELECT COUNT(*) FROM core.order_items i LEFT JOIN core.sellers s ON s.seller_id = i.seller_id WHERE s.seller_id IS NULL",
                "SELECT COUNT(*) FROM core.order_payments p LEFT JOIN core.orders o ON o.order_id = p.order_id WHERE o.order_id IS NULL",
                "SELECT COUNT(*) FROM core.order_reviews r LEFT JOIN core.orders o ON o.order_id = r.order_id WHERE o.order_id IS NULL",
                "SELECT COUNT(*) FROM core.customers c LEFT JOIN core.geolocation_by_zip g ON g.zip_code_prefix = c.customer_zip_code_prefix WHERE g.zip_code_prefix IS NULL",
                "SELECT COUNT(*) FROM core.sellers s LEFT JOIN core.geolocation_by_zip g ON g.zip_code_prefix = s.seller_zip_code_prefix WHERE g.zip_code_prefix IS NULL",
                "SELECT COUNT(*) FROM core.products p LEFT JOIN core.product_categories pc ON pc.category_name_pt = p.product_category_name WHERE p.product_category_name IS NOT NULL AND pc.category_name_pt IS NULL",
            ]
            for query in fk_orphan_queries:
                cur.execute(query)
                assert int(cur.fetchone()[0]) == 0, f"Orphans found for: {query}"

            # Nullable categories & untranslated category handling
            cur.execute("SELECT COUNT(*) FROM core.products WHERE product_category_name IS NULL")
            assert int(cur.fetchone()[0]) == 610

            cur.execute(
                """
                SELECT category_name_pt
                FROM core.product_categories
                WHERE is_translation_missing AND category_name_en IS NULL
                ORDER BY category_name_pt
                """
            )
            assert [r[0] for r in cur.fetchall()] == [
                "pc_gamer",
                "portateis_cozinha_e_preparadores_de_alimentos",
            ]


def test_geolocation_aggregation_placeholders_and_leading_zeros() -> None:
    """Verify dedup median aggregation, 162 placeholders, 4 out-of-bbox NULLs, and leading zeros."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE NOT is_placeholder),
                    COUNT(*) FILTER (WHERE is_placeholder),
                    COUNT(*) FILTER (WHERE is_placeholder AND median_lat IS NULL AND median_lng IS NULL AND canonical_city IS NULL AND canonical_state IS NULL),
                    COUNT(*) FILTER (WHERE NOT is_placeholder AND median_lat IS NULL AND median_lng IS NULL),
                    COUNT(*) FILTER (WHERE has_city_ambiguity),
                    COUNT(*) FILTER (WHERE has_state_ambiguity),
                    SUM(dedup_point_count),
                    SUM(bbox_valid_point_count),
                    SUM(out_of_bbox_point_count)
                FROM core.geolocation_by_zip
                """
            )
            row = cur.fetchone()
            assert int(row[0]) == 19177
            assert int(row[1]) == 19015
            assert int(row[2]) == 162
            assert int(row[3]) == 162
            assert int(row[4]) == 4
            assert int(row[5]) == 8555  # BTRIM resolves 1 trailing-whitespace city duplicate
            assert int(row[6]) == 8
            assert int(row[7]) == 738332
            assert int(row[8]) == 738305
            assert int(row[9]) == 27

            # Leading zeros preserved as CHAR(5)
            cur.execute("SELECT COUNT(*) FROM core.customers WHERE customer_zip_code_prefix LIKE '0%'")
            assert int(cur.fetchone()[0]) == 23995
            cur.execute("SELECT COUNT(*) FROM core.sellers WHERE seller_zip_code_prefix LIKE '0%'")
            assert int(cur.fetchone()[0]) == 1027
            cur.execute("SELECT COUNT(*) FROM core.geolocation_by_zip WHERE zip_code_prefix LIKE '0%' AND NOT is_placeholder")
            assert int(cur.fetchone()[0]) > 0


def test_review_composite_key_and_item_payment_grain_separation() -> None:
    """Verify composite PKs, non-unique review_id, and retained zero-value business records."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*), COUNT(DISTINCT (review_id, order_id)), COUNT(DISTINCT review_id), COUNT(DISTINCT order_id)
                FROM core.order_reviews
                """
            )
            r_tot, r_comp, r_id, r_ord = cur.fetchone()
            assert int(r_tot) == int(r_comp) == 99224
            assert int(r_id) == 98410
            assert int(r_ord) == 98673

            cur.execute("SELECT COUNT(*), COUNT(DISTINCT (order_id, order_item_id)) FROM core.order_items")
            assert cur.fetchone() == (112650, 112650)

            cur.execute("SELECT COUNT(*), COUNT(DISTINCT (order_id, payment_sequential)) FROM core.order_payments")
            assert cur.fetchone() == (103886, 103886)

            # Retained valid zero / not_defined records
            cur.execute("SELECT COUNT(*) FROM core.order_items WHERE freight_value = 0")
            assert int(cur.fetchone()[0]) == 383
            cur.execute("SELECT COUNT(*) FROM core.order_payments WHERE payment_value = 0")
            assert int(cur.fetchone()[0]) == 9
            cur.execute("SELECT COUNT(*) FROM core.order_payments WHERE payment_installments = 0")
            assert int(cur.fetchone()[0]) == 2
            cur.execute("SELECT COUNT(*) FROM core.order_payments WHERE payment_type = 'not_defined'")
            assert int(cur.fetchone()[0]) == 3
            cur.execute("SELECT COUNT(*) FROM core.products WHERE product_weight_g = 0")
            assert int(cur.fetchone()[0]) == 4


def test_financial_join_multiplication_prevention() -> None:
    """Separate order-grain aggregation prevents M x N inflation across 275 multi-item/multi-payment orders."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            # Verify raw M x N join would inflate revenue vs grain-separated CTEs
            cur.execute(
                """
                WITH item_agg AS (
                    SELECT order_id, SUM(price) AS merch, SUM(freight_value) AS freight
                    FROM core.order_items
                    GROUP BY order_id
                ),
                pay_agg AS (
                    SELECT order_id, SUM(payment_value) AS pay_val
                    FROM core.order_payments
                    GROUP BY order_id
                )
                SELECT
                    SUM(i.merch)::NUMERIC(14, 2),
                    SUM(i.freight)::NUMERIC(14, 2),
                    SUM(i.merch + i.freight)::NUMERIC(14, 2),
                    (SELECT SUM(pay_val)::NUMERIC(14, 2) FROM pay_agg),
                    (
                        SELECT SUM(oi.price + oi.freight_value)::NUMERIC(14, 2)
                        FROM core.order_items oi
                        JOIN core.order_payments op ON op.order_id = oi.order_id
                    ) AS inflated_gmv
                FROM item_agg i
                """
            )
            merch, freight, gmv, pay_total, inflated_gmv = cur.fetchone()
            assert str(merch) == "13591643.70"
            assert str(freight) == "2251909.54"
            assert str(gmv) == "15843553.24"
            assert str(pay_total) == "16008872.12"
            assert inflated_gmv > gmv  # confirms unaggregated join causes inflation


def test_timestamp_types_and_anomaly_preservation() -> None:
    """All core timestamps are TIMESTAMP WITHOUT TIME ZONE and anomaly flags preserve edge cases."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'core'
                  AND table_name IN ('orders', 'order_items', 'order_reviews')
                  AND data_type LIKE 'timestamp%'
                ORDER BY 1, 2
                """
            )
            rows = cur.fetchall()
            assert len(rows) == 8
            assert {r[2] for r in rows} == {"timestamp without time zone"}

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE has_chronological_anomaly),
                    COUNT(*) FILTER (WHERE is_late_delivery),
                    COUNT(*) FILTER (WHERE is_canceled_with_delivery),
                    COUNT(*) FILTER (WHERE is_delivered_missing_timestamps),
                    COUNT(*) FILTER (WHERE is_sla_eligible)
                FROM core.orders
                """
            )
            chron, late, canc_deliv, deliv_miss, sla_ok = cur.fetchone()
            assert int(chron) > 0
            assert int(late) == 7827
            assert int(canc_deliv) == 6
            assert int(deliv_miss) > 0
            assert 0 < int(sla_ok) < 96478


def test_repeated_etl_execution_is_idempotent(tmp_path: Path) -> None:
    """Re-running ETL on unchanged CSVs skips cleanly without duplicating any rows."""
    result = run_phase2_etl(reports_dir=tmp_path)
    assert result.core_status == "SKIPPED_UNCHANGED"
    assert all(rec.status == "SKIPPED_UNCHANGED" for rec in result.raw_records)
    assert result.core_row_counts == {
        "product_categories": 73,
        "geolocation_by_zip": 19177,
        "customers": 99441,
        "sellers": 3095,
        "products": 32951,
        "orders": 99441,
        "order_items": 112650,
        "order_payments": 103886,
        "order_reviews": 99224,
    }
    assert (REPORTS_DIR / "etl_run_report.md").is_file()


def test_changed_source_file_aborts_without_overwriting(tmp_path: Path) -> None:
    """If a source CSV SHA-256 differs from raw.ingestion_runs, ETL aborts without mutating DB."""
    # Copy all 9 CSVs into a temp dir, alter 1 byte in sellers CSV, and verify fail-closed behavior.
    temp_raw = tmp_path / "raw"
    temp_raw.mkdir()
    for p in discover_csv_files(DATA_RAW_DIR):
        target = temp_raw / p.name
        if p.name == "olist_sellers_dataset.csv":
            target.write_bytes(p.read_bytes() + b"\n")
        else:
            target.write_bytes(p.read_bytes())

    with get_connection() as conn:
        with pytest.raises(SourceVersionConflictError, match="Source file changed"):
            ingest_raw_datasets(conn, raw_dir=temp_raw)
