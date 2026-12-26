"""Unit tests for the schema-agnostic CSV profiling utility in retailpulse.profiling."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd
import psycopg
import pytest

import retailpulse.profiling as prof
import scripts.profile_raw_data as cli


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_synthetic_datasets(raw_dir: Path) -> dict[str, Path]:
    """Create non-Olist synthetic CSV datasets (including nested dir) covering anomalies."""
    archive_dir = raw_dir / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    # 1. archive/accounts.csv: nested CSV, clean PK 'id', leading-zero zip, mixed/future/pre-1970 timestamps
    accounts_df = pd.DataFrame(
        {
            "id": ["ACC-01", "ACC-02", "ACC-03", "ACC-04"],
            "region_zip": ["01001", "02139", "94105", "00501"],
            "account_tier": ["gold", "Gold", "silver", "SILVER"],
            "is_active": ["true", "false", "true", "true"],
            "created_at": [
                "2024-01-10 08:00:00",
                "2024/02/15 12:30:00",  # mixed slash format
                "2099-05-01T00:00:00Z",  # future timestamp
                "1965-03-01 00:00:00",  # pre-1970 timestamp
            ],
        }
    )
    accounts_path = archive_dir / "accounts.csv"
    accounts_df.to_csv(accounts_path, index=False)

    # 2. subscriptions.csv: FK account_id -> accounts.id (with 1 orphan key / 2 rows), exact duplicate row,
    #    negative/zero/outlier fee, broken timestamp, and chronological inversion (started_at > renewed_at)
    subs_df = pd.DataFrame(
        {
            "subscription_id": [101, 102, 103, 104, 105, 105, 106, 107, 108],
            "account_id": [
                "ACC-01",
                "ACC-02",
                "ACC-03",
                "ACC-04",
                "ACC-01",
                "ACC-01",  # exact duplicate of row above
                "ACC-MISSING",  # orphan FK row
                "ACC-MISSING",  # second orphan FK row
                "ACC-02",
            ],
            "monthly_fee": ["10.0", "12.0", "11.0", "10.5", "0.0", "0.0", "-5.0", "500.0", "11.5"],
            "started_at": [
                "2024-03-01 09:00:00",
                "2024-03-02 09:00:00",
                "2024-03-03 09:00:00",
                "2024-03-04 09:00:00",
                "2024-03-05 09:00:00",
                "2024-03-05 09:00:00",
                "2024-03-06 09:00:00",
                "2024-03-09 12:00:00",  # inverted: after renewed_at
                "2024-03-08 09:00:00",
            ],
            "renewed_at": [
                "2024-03-01 10:00:00",
                "2024-03-02 10:00:00",
                "2024-03-03 10:00:00",
                "not_a_timestamp",
                "2024-03-05 10:00:00",
                "2024-03-05 10:00:00",
                "2024-03-06 10:00:00",
                "2024-03-07 10:00:00",
                "2024-03-08 10:00:00",
            ],
            "notes": ["", "", "", "", " vip ", " vip ", "", "", "bad\ufffdtext"],
        }
    )
    subs_path = raw_dir / "subscriptions.csv"
    subs_df.to_csv(subs_path, index=False)

    # 3. invoice_lines.csv: composite candidate key (invoice_no, line_seq), invalid numeric string
    lines_df = pd.DataFrame(
        {
            "invoice_no": ["INV-1", "INV-1", "INV-2", "INV-2", "INV-3"],
            "line_seq": ["1", "2", "1", "2", "1"],
            "primary_account_id": ["ACC-01", "ACC-01", "ACC-02", "ACC-02", "ACC-03"],
            "quantity": ["2", "2", "bad_qty", "2", "1"],
            "empty_col": ["", "", "", "", ""],
        }
    )
    lines_path = raw_dir / "invoice_lines.csv"
    lines_df.to_csv(lines_path, index=False)

    # 4. geo_zones.csv: non-unique reference table sharing region_zip stem with accounts
    geo_df = pd.DataFrame(
        {
            "zone_zip": ["01001", "01001", "02139", "94105", "00501", "99999"],
            "zone_label": ["East", "East-2", "NE", "West", "NY", "Other"],
        }
    )
    geo_path = raw_dir / "geo_zones.csv"
    geo_df.to_csv(geo_path, index=False)

    # 5. empty_table.csv: header-only CSV (0 rows)
    empty_path = raw_dir / "empty_table.csv"
    empty_path.write_text("col_a,col_b\n", encoding="utf-8")

    return {
        "accounts": accounts_path,
        "subscriptions": subs_path,
        "invoice_lines": lines_path,
        "geo_zones": geo_path,
        "empty_table": empty_path,
    }


def test_profile_directory_generates_all_outputs_and_preserves_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Profiling inspects arbitrary CSVs, generates all 4 outputs, never touches PG or source CSVs."""
    monkeypatch.setattr(
        psycopg,
        "connect",
        lambda *_a, **_kw: pytest.fail("Profiling must never connect to PostgreSQL"),
    )

    raw_dir = tmp_path / "raw"
    reports_dir = tmp_path / "reports"
    docs_dir = tmp_path / "docs"
    files = _create_synthetic_datasets(raw_dir)
    before_hashes = {name: _sha256(path) for name, path in files.items()}

    result = prof.profile_directory(
        raw_dir=raw_dir,
        reports_dir=reports_dir,
        docs_dir=docs_dir,
        project_root=tmp_path,
        chunksize=2,  # force multi-chunk processing across small fixtures
        reference_now_utc=pd.Timestamp("2026-12-26T00:00:00Z"),
    )

    # Verify source CSVs were never modified.
    for name, path in files.items():
        assert _sha256(path) == before_hashes[name]

    # Verify all 5 output artifacts exist and are non-empty.
    inv_path = reports_dir / "data_inventory.csv"
    col_path = reports_dir / "column_profile.csv"
    rel_path = reports_dir / "relationship_candidates.csv"
    dq_path = reports_dir / "data_quality_report.md"
    dict_path = docs_dir / "data_dictionary.md"
    for out_path in (inv_path, col_path, rel_path, dq_path, dict_path):
        assert out_path.is_file()
        assert out_path.stat().st_size > 0

    inv_df = pd.read_csv(inv_path, keep_default_na=False)
    assert set(inv_df["dataset_name"]) == {
        "accounts",
        "empty_table",
        "geo_zones",
        "invoice_lines",
        "subscriptions",
    }
    acc_inv = inv_df.loc[inv_df["dataset_name"] == "accounts"].iloc[0]
    assert acc_inv["file_path"] == "raw/archive/accounts.csv"

    subs_inv = inv_df.loc[inv_df["dataset_name"] == "subscriptions"].iloc[0]
    assert int(subs_inv["row_count"]) == 9
    assert int(subs_inv["column_count"]) == 6
    assert int(subs_inv["exact_duplicate_rows"]) == 1
    assert subs_inv["candidate_unique_keys"] == ""
    assert int(subs_inv["chunks_processed"]) == 5  # 9 rows with chunksize=2

    lines_inv = inv_df.loc[inv_df["dataset_name"] == "invoice_lines"].iloc[0]
    assert "(invoice_no, line_seq)" in lines_inv["composite_candidate_keys"]

    empty_inv = inv_df.loc[inv_df["dataset_name"] == "empty_table"].iloc[0]
    assert int(empty_inv["row_count"]) == 0
    assert int(empty_inv["column_count"]) == 2

    col_df = pd.read_csv(col_path, keep_default_na=False)

    # Check inferred types, nulls, leading zeros, and broken unique key detection.
    acc_id = col_df[(col_df["dataset_name"] == "accounts") & (col_df["column_name"] == "id")].iloc[0]
    assert acc_id["inferred_type"] == "string"
    assert bool(acc_id["is_candidate_unique_key"]) is True

    acc_zip = col_df[(col_df["dataset_name"] == "accounts") & (col_df["column_name"] == "region_zip")].iloc[0]
    assert acc_zip["inferred_type"] == "integer"
    assert int(acc_zip["leading_zero_count"]) == 3
    assert "LEADING_ZEROS" in acc_zip["quality_flags"]

    acc_tier = col_df[(col_df["dataset_name"] == "accounts") & (col_df["column_name"] == "account_tier")].iloc[0]
    assert int(acc_tier["case_variant_count"]) == 2
    assert "CASE_VARIATIONS" in acc_tier["quality_flags"]

    acc_active = col_df[(col_df["dataset_name"] == "accounts") & (col_df["column_name"] == "is_active")].iloc[0]
    assert acc_active["inferred_type"] == "boolean"

    acc_ts = col_df[(col_df["dataset_name"] == "accounts") & (col_df["column_name"] == "created_at")].iloc[0]
    assert acc_ts["inferred_type"] == "timestamp"
    assert int(acc_ts["future_timestamp_count"]) == 1
    assert int(acc_ts["pre_1970_timestamp_count"]) == 1
    assert bool(acc_ts["mixed_timestamp_formats"]) is True

    # Check numeric anomalies (negative, zero, IQR outlier) and timestamp parse errors.
    sub_fee = col_df[(col_df["dataset_name"] == "subscriptions") & (col_df["column_name"] == "monthly_fee")].iloc[0]
    assert sub_fee["inferred_type"] == "float"
    assert int(sub_fee["negative_count"]) == 1
    assert int(sub_fee["zero_count"]) == 2
    assert int(sub_fee["outlier_count"]) >= 1
    assert "NEGATIVE_VALUES" in sub_fee["quality_flags"]
    assert "NUMERIC_OUTLIERS" in sub_fee["quality_flags"]

    sub_ts = col_df[(col_df["dataset_name"] == "subscriptions") & (col_df["column_name"] == "renewed_at")].iloc[0]
    assert sub_ts["inferred_type"] == "timestamp_with_invalid_values"
    assert int(sub_ts["timestamp_valid_count"]) == 8
    assert int(sub_ts["timestamp_invalid_count"]) == 1
    assert "TIMESTAMP_PARSE_ERRORS" in sub_ts["quality_flags"]

    sub_id = col_df[(col_df["dataset_name"] == "subscriptions") & (col_df["column_name"] == "subscription_id")].iloc[0]
    assert bool(sub_id["is_candidate_unique_key"]) is False

    sub_notes = col_df[(col_df["dataset_name"] == "subscriptions") & (col_df["column_name"] == "notes")].iloc[0]
    assert int(sub_notes["null_count"]) == 6
    assert float(sub_notes["null_pct"]) == pytest.approx(66.67, abs=0.01)
    assert int(sub_notes["whitespace_issue_count"]) == 2
    assert int(sub_notes["replacement_char_count"]) == 1
    assert "HIGH_NULLS" in sub_notes["quality_flags"]
    assert "WHITESPACE_PADDING" in sub_notes["quality_flags"]
    assert "ENCODING_REPLACEMENT_CHAR" in sub_notes["quality_flags"]

    # Check chronological sequence inversion detected on subscriptions (started_at > renewed_at).
    subs_ds = next(ds for ds in result.datasets if ds.dataset_name == "subscriptions")
    assert len(subs_ds.chronological_issues) == 1
    assert subs_ds.chronological_issues[0].earlier_column == "started_at"
    assert subs_ds.chronological_issues[0].later_column == "renewed_at"
    assert subs_ds.chronological_issues[0].inversion_count == 1

    # Check numeric column with invalid string & completely empty column.
    qty_col = col_df[(col_df["dataset_name"] == "invoice_lines") & (col_df["column_name"] == "quantity")].iloc[0]
    assert qty_col["inferred_type"] == "numeric_with_invalid_values"
    assert int(qty_col["non_numeric_invalid_count"]) == 1
    assert "INVALID_NUMERIC_VALUES" in qty_col["quality_flags"]

    empty_col = col_df[(col_df["dataset_name"] == "invoice_lines") & (col_df["column_name"] == "empty_col")].iloc[0]
    assert empty_col["inferred_type"] == "empty"
    assert "ALL_NULL" in empty_col["quality_flags"]

    # Check candidate FK suggestions & relationship_candidates.csv (candidates vs hypotheses).
    rel_df = pd.read_csv(rel_path, keep_default_na=False)
    assert "PRIMARY_KEY_CANDIDATE" in set(rel_df["relationship_type"])
    assert "COMPOSITE_PK_CANDIDATE" in set(rel_df["relationship_type"])
    assert "FOREIGN_KEY_CANDIDATE" in set(rel_df["relationship_type"])

    fks = {
        (fk.child_dataset, fk.child_column, fk.parent_dataset, fk.parent_column): fk
        for fk in result.candidate_foreign_keys
    }
    assert ("subscriptions", "account_id", "accounts", "id") in fks
    sub_fk = fks[("subscriptions", "account_id", "accounts", "id")]
    assert sub_fk.validation_status == "CANDIDATE (with orphans)"
    assert sub_fk.cardinality_observed == "N:1"
    assert sub_fk.orphan_distinct_count == 1
    assert sub_fk.orphan_row_count == 2
    assert sub_fk.matched_distinct_count == 4

    assert ("invoice_lines", "primary_account_id", "accounts", "id") in fks
    line_fk = fks[("invoice_lines", "primary_account_id", "accounts", "id")]
    assert line_fk.orphan_row_count == 0
    assert line_fk.distinct_overlap_pct == 100.0

    # Check markdown reports state candidate/hypothesis status clearly.
    dq_text = dq_path.read_text(encoding="utf-8")
    dict_text = dict_path.read_text(encoding="utf-8")
    assert "CANDIDATE" in dq_text
    assert "Chronological Sequence Inversions" in dq_text
    assert "subscriptions.account_id" in dq_text
    assert "invoice_lines.csv" in dict_text
    assert "[PROVISIONAL - requires human confirmation]" in dict_text


def test_chunked_processing_matches_single_pass_and_large_outlier_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Small chunks and large-column second-pass outlier counting match single-pass results."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True)
    df = pd.DataFrame(
        {
            "rec_id": [f"R-{i}" for i in range(1, 26)],
            "amount": [str(10.0 + (i % 5)) for i in range(23)] + ["250.0", "-15.0"],
        }
    )
    df.to_csv(raw_dir / "ledger.csv", index=False)

    res_single = prof.profile_directory(
        raw_dir=raw_dir,
        reports_dir=tmp_path / "r1",
        docs_dir=tmp_path / "d1",
        project_root=tmp_path,
        chunksize=1000,
    )
    monkeypatch.setattr(prof, "_SAMPLE_LIMIT", 10)
    res_chunked = prof.profile_directory(
        raw_dir=raw_dir,
        reports_dir=tmp_path / "r2",
        docs_dir=tmp_path / "d2",
        project_root=tmp_path,
        chunksize=3,
    )

    c_single = res_single.datasets[0].column_profiles[1]
    c_chunked = res_chunked.datasets[0].column_profiles[1]
    assert c_chunked.row_count == c_single.row_count == 25
    assert c_chunked.mean_value == pytest.approx(c_single.mean_value, rel=1e-6)
    assert c_chunked.std_value == pytest.approx(c_single.std_value, rel=1e-6)
    assert c_chunked.negative_count == c_single.negative_count == 1
    assert c_chunked.outlier_count == 2  # both 250.0 and -15.0 are IQR outliers


def test_empty_raw_directory_fails_without_writing_reports(tmp_path: Path) -> None:
    """An empty raw directory (e.g., .gitkeep only) raises FileNotFoundError with no output."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / ".gitkeep").write_text("", encoding="utf-8")
    reports_dir = tmp_path / "reports"
    docs_dir = tmp_path / "docs"

    with pytest.raises(FileNotFoundError, match="No CSV files found"):
        prof.profile_directory(
            raw_dir=raw_dir,
            reports_dir=reports_dir,
            docs_dir=docs_dir,
            project_root=tmp_path,
        )

    assert not reports_dir.exists()
    assert not docs_dir.exists()


def test_profile_cli_entrypoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI script profiles synthetic CSVs into explicit output directories."""
    raw_dir = tmp_path / "raw"
    reports_dir = tmp_path / "reports"
    docs_dir = tmp_path / "docs"
    raw_dir.mkdir()
    pd.DataFrame({"widget_id": ["W1", "W2"], "price": ["9.99", "14.50"]}).to_csv(
        raw_dir / "widgets.csv", index=False
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "profile_raw_data.py",
            "--raw-dir",
            str(raw_dir),
            "--reports-dir",
            str(reports_dir),
            "--docs-dir",
            str(docs_dir),
            "--chunksize",
            "1",
        ],
    )
    cli.main()

    out = capsys.readouterr().out
    assert "Profiled 1 CSV file(s)" in out
    assert (reports_dir / "data_inventory.csv").is_file()
    assert (reports_dir / "column_profile.csv").is_file()
    assert (reports_dir / "relationship_candidates.csv").is_file()
    assert (reports_dir / "data_quality_report.md").is_file()
    assert (docs_dir / "data_dictionary.md").is_file()


def test_non_utf8_latin1_csv_handled_gracefully(tmp_path: Path) -> None:
    """CSV encoded in cp1252/latin-1 is profiled cleanly without modifying source bytes."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    csv_path = raw_dir / "legacy_latin.csv"
    csv_path.write_bytes("city_id,city_name\n1,São Paulo\n2,Curitiba\n".encode("latin-1"))

    res = prof.profile_directory(
        raw_dir=raw_dir,
        reports_dir=tmp_path / "reports",
        docs_dir=tmp_path / "docs",
        project_root=tmp_path,
    )
    assert res.datasets[0].detected_encoding in ("cp1252", "latin-1")
    assert res.datasets[0].row_count == 2
