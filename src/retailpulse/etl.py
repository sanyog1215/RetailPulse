"""Phase 2 PostgreSQL ETL pipeline for RetailPulse (`raw` staging and `core` 3NF)."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from psycopg import sql

from retailpulse.config import DATA_RAW_DIR, PROJECT_ROOT, REPORTS_DIR, SQL_DIR
from retailpulse.db import get_connection, inspect_db_environment
from retailpulse.profiling import _detect_csv_encoding, discover_csv_files

logger = logging.getLogger(__name__)

DEFAULT_ETL_CHUNKSIZE = 50_000

RAW_TABLE_SCHEMAS: dict[str, tuple[str, ...]] = {
    "olist_customers_dataset": (
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ),
    "olist_geolocation_dataset": (
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ),
    "olist_order_items_dataset": (
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ),
    "olist_order_payments_dataset": (
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ),
    "olist_order_reviews_dataset": (
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    ),
    "olist_orders_dataset": (
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ),
    "olist_products_dataset": (
        "product_id",
        "product_category_name",
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ),
    "olist_sellers_dataset": (
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ),
    "product_category_name_translation": (
        "product_category_name",
        "product_category_name_english",
    ),
}

CORE_TABLES: tuple[str, ...] = (
    "product_categories",
    "geolocation_by_zip",
    "customers",
    "sellers",
    "products",
    "orders",
    "order_items",
    "order_payments",
    "order_reviews",
)

EXPECTED_RAW_OBJECTS = set(RAW_TABLE_SCHEMAS.keys()) | {"ingestion_runs"}
EXPECTED_CORE_OBJECTS = set(CORE_TABLES) | {"etl_runs"}
EXPECTED_ANALYTICS_VIEWS = {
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


class UnsafeDatabaseStateError(RuntimeError):
    """Raised when preflight discovers unsafe roles, missing schemas, or unexpected tables."""


class SourceVersionConflictError(RuntimeError):
    """Raised when source CSV SHA-256 differs from previously ingested version."""


class DataIntegrityError(RuntimeError):
    """Raised when post-load reconciliation or data-quality checks fail."""


@dataclass(frozen=True)
class RawIngestionRecord:
    """Audit record for a single dataset raw ingestion step."""

    dataset_name: str
    source_filename: str
    source_sha256: str
    source_row_count: int
    raw_row_count: int
    status: str


@dataclass(frozen=True)
class EtlExecutionResult:
    """End-to-end Phase 2 execution summary and observed validation metrics."""

    executed_at_utc: str
    raw_dir: Path
    raw_signature: str
    raw_records: tuple[RawIngestionRecord, ...]
    core_status: str
    core_row_counts: dict[str, int]
    quality_metrics: dict[str, Any]
    report_path: Path | None = None


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming 1 MiB reads."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(1048576):
            digest.update(chunk)
    return digest.hexdigest()


def compute_raw_signature(records: tuple[RawIngestionRecord, ...]) -> str:
    """Compute deterministic aggregate SHA-256 across all ingested datasets."""
    joined = "\n".join(
        f"{rec.dataset_name}:{rec.source_sha256}"
        for rec in sorted(records, key=lambda r: r.dataset_name)
    )
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def verify_database_safety(conn: Any) -> None:
    """Read-only preflight verifying role boundaries, owned schemas, and expected objects."""
    health = inspect_db_environment()
    if health.current_database != "retailpulse":
        raise UnsafeDatabaseStateError(
            f"Expected database 'retailpulse', connected to '{health.current_database}'."
        )
    if health.is_superuser:
        raise UnsafeDatabaseStateError(
            "Refusing to run ETL as a PostgreSQL superuser; use 'retailpulse_user'."
        )
    for schema_name in ("raw", "core", "analytics"):
        info = health.schemas.get(schema_name)
        if not info or not info["has_usage"] or not info["has_create"]:
            raise UnsafeDatabaseStateError(
                f"Schema '{schema_name}' missing or lacks USAGE/CREATE for '{health.current_user}'."
            )

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema IN ('raw', 'core', 'analytics', 'public')
            ORDER BY 1, 2
            """
        )
        existing = cur.fetchall()

    unexpected: list[str] = []
    for schema_name, table_name, table_type in existing:
        if schema_name == "raw" and table_name in EXPECTED_RAW_OBJECTS and table_type == "BASE TABLE":
            continue
        if schema_name == "core" and table_name in EXPECTED_CORE_OBJECTS and table_type == "BASE TABLE":
            continue
        if schema_name == "analytics" and table_name in EXPECTED_ANALYTICS_VIEWS and table_type == "VIEW":
            continue
        unexpected.append(f"{schema_name}.{table_name}")

    if unexpected:
        raise UnsafeDatabaseStateError(
            "Unexpected existing database objects detected before Phase 2 migration: "
            + ", ".join(unexpected)
            + ". Stopping safely without destructive repair."
        )


def apply_schema_migrations(conn: Any, sql_dir: Path = SQL_DIR) -> None:
    """Apply `raw` and `core` DDL migrations idempotently inside transactions."""
    for filename in ("01_create_raw_tables.sql", "02_create_core_tables.sql"):
        script_path = sql_dir / filename
        if not script_path.is_file():
            raise FileNotFoundError(f"Missing required SQL migration file: {script_path}")
        ddl_sql = script_path.read_text(encoding="utf-8")
        try:
            with conn.cursor() as cur:
                cur.execute(ddl_sql)
            conn.commit()
            logger.info("Applied SQL migration %s", filename)
        except Exception:
            conn.rollback()
            raise


def _count_csv_rows_chunked(csv_path: Path, encoding: str, chunksize: int) -> int:
    total = 0
    for chunk in pd.read_csv(
        csv_path,
        usecols=[0],
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        total += len(chunk)
    return total


def _record_raw_run_failure(
    conn: Any,
    dataset_name: str,
    source_filename: str,
    source_sha256: str,
    expected_rows: int,
    error_message: str,
) -> None:
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO raw.ingestion_runs (
                    dataset_name, source_filename, source_sha256,
                    expected_row_count, rows_ingested, status, error_message
                )
                VALUES (%s, %s, %s, %s, 0, 'FAILED', %s)
                """,
                (dataset_name, source_filename, source_sha256, expected_rows, error_message[:500]),
            )
        conn.commit()
    except Exception:
        conn.rollback()


def ingest_raw_datasets(
    conn: Any,
    raw_dir: Path = DATA_RAW_DIR,
    *,
    chunksize: int = DEFAULT_ETL_CHUNKSIZE,
) -> tuple[RawIngestionRecord, ...]:
    """Ingest all expected CSVs recursively into `raw.*` with chunked COPY and version checks."""
    csv_files = discover_csv_files(raw_dir)
    by_name = {p.stem: p for p in csv_files}

    missing = sorted(set(RAW_TABLE_SCHEMAS.keys()) - set(by_name.keys()))
    if missing:
        raise FileNotFoundError(
            f"Missing required CSV dataset(s) in {raw_dir}: {', '.join(missing)}"
        )

    records: list[RawIngestionRecord] = []
    for dataset_name in sorted(RAW_TABLE_SCHEMAS.keys()):
        csv_path = by_name[dataset_name]
        expected_cols = RAW_TABLE_SCHEMAS[dataset_name]
        source_sha256 = compute_file_sha256(csv_path)
        encoding = _detect_csv_encoding(csv_path)

        header = tuple(
            pd.read_csv(csv_path, nrows=0, dtype=str, keep_default_na=False, encoding=encoding).columns
        )
        if header != expected_cols:
            raise DataIntegrityError(
                f"Header mismatch in {csv_path.name}: expected {expected_cols}, got {header}"
            )

        with conn.cursor() as cur:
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
            prior = cur.fetchone()

            cur.execute(
                sql.SQL("SELECT COUNT(*) FROM raw.{tbl}").format(
                    tbl=sql.Identifier(dataset_name)
                )
            )
            existing_total = int(cur.fetchone()[0])

        if prior is not None:
            prior_sha, prior_rows = str(prior[0]), int(prior[1])
            if prior_sha != source_sha256:
                raise SourceVersionConflictError(
                    f"Source file changed for '{dataset_name}' ({csv_path.name}): "
                    f"previously ingested SHA-256={prior_sha}, current SHA-256={source_sha256}. "
                    "Refusing to overwrite or duplicate existing raw rows. Perform an explicit "
                    "archive/refresh workflow before re-ingesting."
                )

            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM raw.{tbl} WHERE _source_sha256 = %s"
                    ).format(tbl=sql.Identifier(dataset_name)),
                    (source_sha256,),
                )
                matched_rows = int(cur.fetchone()[0])

            if matched_rows != prior_rows or existing_total != prior_rows:
                raise DataIntegrityError(
                    f"Raw table parity mismatch for '{dataset_name}': expected {prior_rows} rows "
                    f"for SHA-256={source_sha256}, found {matched_rows} matching / {existing_total} total."
                )

            logger.info("Raw dataset '%s' unchanged (SHA-256 match); skipping (%d rows).", dataset_name, matched_rows)
            records.append(
                RawIngestionRecord(
                    dataset_name=dataset_name,
                    source_filename=csv_path.name,
                    source_sha256=source_sha256,
                    source_row_count=prior_rows,
                    raw_row_count=matched_rows,
                    status="SKIPPED_UNCHANGED",
                )
            )
            continue

        if existing_total > 0:
            raise SourceVersionConflictError(
                f"Raw table 'raw.{dataset_name}' already contains {existing_total} rows without "
                "a matching SUCCEEDED ingestion run. Stopping safely without modifying existing data."
            )

        expected_rows = _count_csv_rows_chunked(csv_path, encoding, chunksize)
        all_cols = expected_cols + ("_source_filename", "_source_sha256", "_source_row_number")
        copy_stmt = sql.SQL("COPY raw.{tbl} ({cols}) FROM STDIN").format(
            tbl=sql.Identifier(dataset_name),
            cols=sql.SQL(", ").join(sql.Identifier(c) for c in all_cols),
        )

        row_num = 0
        try:
            with conn.cursor() as cur:
                with cur.copy(copy_stmt) as copy:
                    for chunk in pd.read_csv(
                        csv_path,
                        chunksize=chunksize,
                        dtype=str,
                        keep_default_na=False,
                        encoding=encoding,
                    ):
                        for tup in chunk.itertuples(index=False, name=None):
                            row_num += 1
                            cleaned = tuple(None if val == "" else val for val in tup)
                            copy.write_row(cleaned + (csv_path.name, source_sha256, row_num))

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM raw.{tbl} WHERE _source_sha256 = %s"
                    ).format(tbl=sql.Identifier(dataset_name)),
                    (source_sha256,),
                )
                loaded_rows = int(cur.fetchone()[0])
                if loaded_rows != expected_rows:
                    raise DataIntegrityError(
                        f"Row-count mismatch after COPY for '{dataset_name}': "
                        f"source={expected_rows}, loaded={loaded_rows}"
                    )

                cur.execute(
                    """
                    INSERT INTO raw.ingestion_runs (
                        dataset_name, source_filename, source_sha256,
                        expected_row_count, rows_ingested, status
                    )
                    VALUES (%s, %s, %s, %s, %s, 'SUCCEEDED')
                    """,
                    (dataset_name, csv_path.name, source_sha256, expected_rows, loaded_rows),
                )
            conn.commit()
            logger.info("Ingested '%s' into raw.%s (%d rows).", csv_path.name, dataset_name, loaded_rows)
            records.append(
                RawIngestionRecord(
                    dataset_name=dataset_name,
                    source_filename=csv_path.name,
                    source_sha256=source_sha256,
                    source_row_count=expected_rows,
                    raw_row_count=loaded_rows,
                    status="INGESTED",
                )
            )
        except Exception as exc:
            conn.rollback()
            _record_raw_run_failure(
                conn, dataset_name, csv_path.name, source_sha256, expected_rows, str(exc)
            )
            raise

    return tuple(records)


def _fetch_core_row_counts(conn: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    with conn.cursor() as cur:
        for table_name in CORE_TABLES:
            cur.execute(
                sql.SQL("SELECT COUNT(*) FROM core.{tbl}").format(
                    tbl=sql.Identifier(table_name)
                )
            )
            counts[table_name] = int(cur.fetchone()[0])
    return counts


def transform_raw_to_core(
    conn: Any,
    raw_signature: str,
    sql_dir: Path = SQL_DIR,
) -> tuple[str, dict[str, int]]:
    """Transform `raw.*` -> `core.*` idempotently using SQL migrations."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT raw_signature
            FROM core.etl_runs
            WHERE status = 'SUCCEEDED'
            ORDER BY run_id DESC
            LIMIT 1
            """
        )
        prior = cur.fetchone()

    existing_counts = _fetch_core_row_counts(conn)
    has_any_core_rows = any(cnt > 0 for cnt in existing_counts.values())

    if prior is not None:
        prior_sig = str(prior[0])
        if prior_sig == raw_signature:
            logger.info("Core layer already up-to-date for raw signature %s; skipping.", raw_signature[:12])
            return "SKIPPED_UNCHANGED", existing_counts
        raise SourceVersionConflictError(
            f"Core layer was transformed from raw_signature={prior_sig}, but current raw_signature="
            f"{raw_signature}. Refusing to silently overwrite existing core tables."
        )

    if has_any_core_rows:
        raise SourceVersionConflictError(
            "Core tables already contain rows without a SUCCEEDED core.etl_runs record. "
            "Stopping safely without overwriting existing data."
        )

    transform_sql = (sql_dir / "03_transform_raw_to_core.sql").read_text(encoding="utf-8")
    try:
        with conn.cursor() as cur:
            cur.execute(transform_sql)
        core_counts = _fetch_core_row_counts(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO core.etl_runs (raw_signature, status, summary_json)
                VALUES (%s, 'SUCCEEDED', %s::jsonb)
                """,
                (raw_signature, json.dumps(core_counts)),
            )
        conn.commit()
        logger.info("Transformed raw -> core successfully: %s", core_counts)
        return "TRANSFORMED", core_counts
    except Exception as exc:
        conn.rollback()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO core.etl_runs (raw_signature, status, error_message)
                    VALUES (%s, 'FAILED', %s)
                    """,
                    (raw_signature, str(exc)[:500]),
                )
            conn.commit()
        except Exception:
            conn.rollback()
        raise


def run_data_quality_checks(conn: Any) -> dict[str, Any]:
    """Run SQL validation and reconciliation checks across `raw` and `core`."""
    metrics: dict[str, Any] = {}
    with conn.cursor() as cur:
        # 1. Exact raw-to-core row parity where 1:1
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM raw.olist_customers_dataset) AS raw_customers,
                (SELECT COUNT(*) FROM core.customers) AS core_customers,
                (SELECT COUNT(*) FROM raw.olist_orders_dataset) AS raw_orders,
                (SELECT COUNT(*) FROM core.orders) AS core_orders,
                (SELECT COUNT(*) FROM raw.olist_order_items_dataset) AS raw_items,
                (SELECT COUNT(*) FROM core.order_items) AS core_items,
                (SELECT COUNT(*) FROM raw.olist_order_payments_dataset) AS raw_payments,
                (SELECT COUNT(*) FROM core.order_payments) AS core_payments,
                (SELECT COUNT(*) FROM raw.olist_order_reviews_dataset) AS raw_reviews,
                (SELECT COUNT(*) FROM core.order_reviews) AS core_reviews,
                (SELECT COUNT(*) FROM raw.olist_products_dataset) AS raw_products,
                (SELECT COUNT(*) FROM core.products) AS core_products,
                (SELECT COUNT(*) FROM raw.olist_sellers_dataset) AS raw_sellers,
                (SELECT COUNT(*) FROM core.sellers) AS core_sellers,
                (SELECT COUNT(*) FROM raw.olist_geolocation_dataset) AS raw_geolocation
            """
        )
        r = cur.fetchone()
        metrics["parity"] = {
            "raw_customers": r[0],
            "core_customers": r[1],
            "raw_orders": r[2],
            "core_orders": r[3],
            "raw_items": r[4],
            "core_items": r[5],
            "raw_payments": r[6],
            "core_payments": r[7],
            "raw_reviews": r[8],
            "core_reviews": r[9],
            "raw_products": r[10],
            "core_products": r[11],
            "raw_sellers": r[12],
            "core_sellers": r[13],
            "raw_geolocation": r[14],
        }

        # 2. Geolocation breakdown
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_zips,
                COUNT(*) FILTER (WHERE NOT is_placeholder) AS observed_zips,
                COUNT(*) FILTER (WHERE is_placeholder) AS placeholder_zips,
                COUNT(*) FILTER (WHERE NOT is_placeholder AND median_lat IS NULL) AS out_of_bbox_only_zips,
                COUNT(*) FILTER (WHERE has_city_ambiguity) AS city_ambiguity_zips,
                COUNT(*) FILTER (WHERE has_state_ambiguity) AS state_ambiguity_zips,
                COALESCE(SUM(dedup_point_count), 0) AS dedup_points,
                COALESCE(SUM(bbox_valid_point_count), 0) AS bbox_valid_points,
                COALESCE(SUM(out_of_bbox_point_count), 0) AS out_of_bbox_points
            FROM core.geolocation_by_zip
            """
        )
        g = cur.fetchone()
        metrics["geolocation"] = {
            "total_zips": g[0],
            "observed_zips": g[1],
            "placeholder_zips": g[2],
            "out_of_bbox_only_zips": g[3],
            "city_ambiguity_zips": g[4],
            "state_ambiguity_zips": g[5],
            "dedup_points": int(g[6]),
            "bbox_valid_points": int(g[7]),
            "out_of_bbox_points": int(g[8]),
        }

        # 3. Categories & products
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM core.product_categories) AS total_categories,
                (SELECT COUNT(*) FROM core.product_categories WHERE is_translation_missing) AS untranslated_categories,
                (SELECT COUNT(*) FROM core.products WHERE product_category_name IS NULL) AS null_category_products
            """
        )
        c = cur.fetchone()
        metrics["categories"] = {
            "total_categories": c[0],
            "untranslated_categories": c[1],
            "null_category_products": c[2],
        }

        # 4. Customer identity & reviews
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM core.customers) AS customer_records,
                (SELECT COUNT(DISTINCT customer_unique_id) FROM core.customers) AS unique_persistent_customers,
                (SELECT COUNT(*) FROM core.order_reviews) AS review_rows,
                (SELECT COUNT(DISTINCT review_id) FROM core.order_reviews) AS distinct_review_ids,
                (SELECT COUNT(DISTINCT order_id) FROM core.order_reviews) AS distinct_review_orders
            """
        )
        cr = cur.fetchone()
        metrics["entities"] = {
            "customer_records": cr[0],
            "unique_persistent_customers": cr[1],
            "review_rows": cr[2],
            "distinct_review_ids": cr[3],
            "distinct_review_orders": cr[4],
        }

        # 5. Lifecycle & timestamp flags
        cur.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE has_chronological_anomaly) AS chronological_anomalies,
                COUNT(*) FILTER (WHERE is_late_delivery) AS late_deliveries,
                COUNT(*) FILTER (WHERE is_canceled_with_delivery) AS canceled_with_delivery,
                COUNT(*) FILTER (WHERE is_delivered_missing_timestamps) AS delivered_missing_timestamps,
                COUNT(*) FILTER (WHERE is_sla_eligible) AS sla_eligible_orders,
                COUNT(*) FILTER (WHERE order_status = 'delivered') AS delivered_orders
            FROM core.orders
            """
        )
        o = cur.fetchone()
        metrics["lifecycle_flags"] = {
            "chronological_anomalies": o[0],
            "late_deliveries": o[1],
            "canceled_with_delivery": o[2],
            "delivered_missing_timestamps": o[3],
            "sla_eligible_orders": o[4],
            "delivered_orders": o[5],
        }

        # 6. Retained zero/not_defined records
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM core.order_items WHERE freight_value = 0) AS zero_freight_items,
                (SELECT COUNT(*) FROM core.order_payments WHERE payment_value = 0) AS zero_payment_rows,
                (SELECT COUNT(*) FROM core.order_payments WHERE payment_installments = 0) AS zero_installment_rows,
                (SELECT COUNT(*) FROM core.order_payments WHERE payment_type = 'not_defined') AS not_defined_payment_rows,
                (SELECT COUNT(*) FROM core.products WHERE product_weight_g = 0) AS zero_weight_products
            """
        )
        z = cur.fetchone()
        metrics["retained_zero_records"] = {
            "zero_freight_items": z[0],
            "zero_payment_rows": z[1],
            "zero_installment_rows": z[2],
            "not_defined_payment_rows": z[3],
            "zero_weight_products": z[4],
        }

        # 7. Grain-separated financial totals (preventing M x N join multiplication)
        cur.execute(
            """
            WITH item_agg AS (
                SELECT
                    order_id,
                    SUM(price) AS merchandise_value,
                    SUM(freight_value) AS freight_value,
                    SUM(price + freight_value) AS gmv_value
                FROM core.order_items
                GROUP BY order_id
            ),
            pay_agg AS (
                SELECT
                    order_id,
                    SUM(payment_value) AS payment_value
                FROM core.order_payments
                GROUP BY order_id
            )
            SELECT
                COALESCE(SUM(i.merchandise_value), 0)::NUMERIC(14, 2) AS total_merchandise,
                COALESCE(SUM(i.freight_value), 0)::NUMERIC(14, 2) AS total_freight,
                COALESCE(SUM(i.gmv_value), 0)::NUMERIC(14, 2) AS total_gmv,
                COALESCE((SELECT SUM(payment_value) FROM pay_agg), 0)::NUMERIC(14, 2) AS total_payments,
                COUNT(*) FILTER (WHERE ABS(COALESCE(i.gmv_value, 0) - COALESCE(p.payment_value, 0)) > 0.05) AS orders_with_gmv_payment_diff
            FROM core.orders o
            LEFT JOIN item_agg i ON i.order_id = o.order_id
            LEFT JOIN pay_agg p ON p.order_id = o.order_id
            """
        )
        f = cur.fetchone()
        metrics["financials"] = {
            "total_merchandise": str(f[0]),
            "total_freight": str(f[1]),
            "total_gmv": str(f[2]),
            "total_payments": str(f[3]),
            "orders_with_gmv_payment_diff": int(f[4]),
        }

    # Verify strict raw/core parity
    p = metrics["parity"]
    for entity in ("customers", "orders", "items", "payments", "reviews", "products", "sellers"):
        if p[f"raw_{entity}"] != p[f"core_{entity}"]:
            raise DataIntegrityError(
                f"Raw-to-core row count mismatch for {entity}: raw={p[f'raw_{entity}']}, core={p[f'core_{entity}']}"
            )

    return metrics


def _render_etl_report(result: EtlExecutionResult) -> str:
    qm = result.quality_metrics
    geo = qm["geolocation"]
    cats = qm["categories"]
    ents = qm["entities"]
    life = qm["lifecycle_flags"]
    zeros = qm["retained_zero_records"]
    fin = qm["financials"]

    lines = [
        "# RetailPulse Phase 2 — ETL Execution & Reconciliation Report",
        "",
        f"- **Executed (UTC):** {result.executed_at_utc}",
        f"- **Source Directory:** `{result.raw_dir.as_posix()}`",
        f"- **Aggregate Raw Signature (SHA-256):** `{result.raw_signature}`",
        f"- **Core Transformation Status:** `{result.core_status}`",
        "",
        "## 1. Raw Layer Ingestion & Reconciliation",
        "",
        "| Dataset | Source File | Source Rows | Raw Rows | Status | Source SHA-256 (Prefix) |",
        "|---|---|---:|---:|---|---|",
    ]
    for rec in result.raw_records:
        lines.append(
            f"| `raw.{rec.dataset_name}` | `{rec.source_filename}` | {rec.source_row_count:,} | "
            f"{rec.raw_row_count:,} | `{rec.status}` | `{rec.source_sha256[:16]}...` |"
        )

    lines.extend(
        [
            "",
            "## 2. Core Layer Table Row Counts",
            "",
            "| Core Table | Row Count | Grain |",
            "|---|---:|---|",
        ]
    )
    grains = {
        "product_categories": "1 row per observed Portuguese category (71 translated + 2 untranslated)",
        "geolocation_by_zip": "1 row per 5-char zip_code_prefix (19,015 observed + 162 placeholders)",
        "customers": "1 row per order-scoped customer_id (96,096 persistent customer_unique_id)",
        "sellers": "1 row per seller_id",
        "products": "1 row per product_id (nullable category FK)",
        "orders": "1 row per order_id (1:1 with customers)",
        "order_items": "1 row per (order_id, order_item_id)",
        "order_payments": "1 row per (order_id, payment_sequential)",
        "order_reviews": "1 row per (review_id, order_id)",
    }
    for tbl in CORE_TABLES:
        lines.append(f"| `core.{tbl}` | {result.core_row_counts[tbl]:,} | {grains[tbl]} |")

    lines.extend(
        [
            "",
            "## 3. Geolocation, Categories & Customer Identity Checks",
            "",
            f"- **Geolocation deduplication & screening:** `1,000,163` raw rows -> `{geo['dedup_points']:,}` deduplicated rows -> `{geo['bbox_valid_points']:,}` bounding-box-valid points and `{geo['out_of_bbox_points']:,}` out-of-box points.",
            f"- **Geolocation dimension coverage:** `{geo['total_zips']:,}` total prefixes (`{geo['observed_zips']:,}` observed + `{geo['placeholder_zips']:,}` placeholders; `{geo['out_of_bbox_only_zips']}` prefixes with NULL coordinates; `{geo['city_ambiguity_zips']:,}` city ambiguities; `{geo['state_ambiguity_zips']}` state ambiguities).",
            f"- **Product categories:** `{cats['total_categories']}` total categories (`{cats['untranslated_categories']}` untranslated with `category_name_en = NULL`), `{cats['null_category_products']}` products with `NULL` category.",
            f"- **Customer & review identities:** `{ents['customer_records']:,}` `customer_id` rows vs `{ents['unique_persistent_customers']:,}` distinct `customer_unique_id`; `{ents['review_rows']:,}` review rows across `{ents['distinct_review_ids']:,}` distinct `review_id`s and `{ents['distinct_review_orders']:,}` distinct `order_id`s.",
            "",
            "## 4. Lifecycle Flags, Retained Zeros & Grain-Safe Financial Parity",
            "",
            f"- **Order lifecycle flags:** `{life['delivered_orders']:,}` delivered orders; `{life['sla_eligible_orders']:,}` SLA-eligible orders (`delivered`, non-null delivery date, no chronological anomaly); `{life['chronological_anomalies']:,}` chronological anomalies; `{life['late_deliveries']:,}` late deliveries; `{life['canceled_with_delivery']}` canceled orders with delivery timestamps; `{life['delivered_missing_timestamps']}` delivered orders missing timestamps.",
            f"- **Retained zero / `not_defined` records:** `freight_value=0` ({zeros['zero_freight_items']}), `payment_value=0` ({zeros['zero_payment_rows']}), `payment_installments=0` ({zeros['zero_installment_rows']}), `payment_type='not_defined'` ({zeros['not_defined_payment_rows']}), `product_weight_g=0` ({zeros['zero_weight_products']}).",
            f"- **Financial totals (aggregated at `order_id` grain, zero M x N join multiplication):** Merchandise=`{fin['total_merchandise']}`, Freight=`{fin['total_freight']}`, GMV=`{fin['total_gmv']}`, Payments=`{fin['total_payments']}` (`{fin['orders_with_gmv_payment_diff']}` orders have `|GMV - payment| > 0.05`).",
            "",
        ]
    )
    return "\n".join(lines)


def run_phase2_etl(
    *,
    raw_dir: Path = DATA_RAW_DIR,
    sql_dir: Path = SQL_DIR,
    reports_dir: Path = REPORTS_DIR,
    chunksize: int = DEFAULT_ETL_CHUNKSIZE,
) -> EtlExecutionResult:
    """Execute full Phase 2 ETL pipeline: preflight -> DDL -> raw -> core -> checks -> report."""
    with get_connection() as conn:
        verify_database_safety(conn)
        apply_schema_migrations(conn, sql_dir=sql_dir)
        raw_records = ingest_raw_datasets(conn, raw_dir=raw_dir, chunksize=chunksize)
        raw_signature = compute_raw_signature(raw_records)
        core_status, core_counts = transform_raw_to_core(
            conn, raw_signature=raw_signature, sql_dir=sql_dir
        )
        quality_metrics = run_data_quality_checks(conn)

    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / "etl_run_report.md"
    result = EtlExecutionResult(
        executed_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        raw_dir=raw_dir,
        raw_signature=raw_signature,
        raw_records=raw_records,
        core_status=core_status,
        core_row_counts=core_counts,
        quality_metrics=quality_metrics,
        report_path=report_path,
    )
    report_path.write_text(_render_etl_report(result), encoding="utf-8", newline="\n")
    logger.info("Wrote Phase 2 ETL report to %s", report_path)
    return result
