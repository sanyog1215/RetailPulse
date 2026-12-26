"""Schema-agnostic, chunked CSV profiling and data-quality reporting for RetailPulse."""

from __future__ import annotations

import itertools
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from retailpulse.config import DATA_RAW_DIR, DOCS_DIR, PROJECT_ROOT, REPORTS_DIR

logger = logging.getLogger(__name__)

DEFAULT_CHUNKSIZE = 50_000
_SAMPLE_LIMIT = 100_000
_MAX_SAMPLE_VALUES = 3
_MAX_CASE_TRACK_DISTINCT = 500
_MAX_FREQ_TRACK_DISTINCT = 50_000
_HIGH_NULL_PCT_THRESHOLD = 20.0
_PRE_1970_UTC = pd.Timestamp("1970-01-01T00:00:00Z")

_INT_RE = re.compile(r"^[+-]?\d+$")
_LEADING_ZERO_RE = re.compile(r"^0\d+$")
_PURE_NUMBER_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_TS_CANDIDATE_DIGIT_RE = re.compile(r"\d")
_TS_CANDIDATE_SEP_RE = re.compile(r"[-/:T ]")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_SLASH_DATE_RE = re.compile(r"^\d{1,4}/\d{1,2}/\d{1,4}")
_DASH_DMY_RE = re.compile(r"^\d{1,2}-\d{1,2}-\d{4}")
_TZ_SUFFIX_RE = re.compile(r"(?:Z|[+-]\d{2}:?\d{2})$")


@dataclass
class _ColumnAccumulator:
    """Streaming per-column statistics accumulated across CSV chunks."""

    column_name: str
    ordinal_position: int
    row_count: int = 0
    non_null_count: int = 0
    bool_count: int = 0
    int_count: int = 0
    finite_num_count: int = 0
    non_finite_num_count: int = 0
    leading_zero_count: int = 0
    negative_count: int = 0
    zero_count: int = 0
    num_min: float | None = None
    num_max: float | None = None
    num_mean: float = 0.0
    num_m2: float = 0.0
    num_sample: list[float] = field(default_factory=list)
    num_seen_for_reservoir: int = 0
    ts_valid_count: int = 0
    ts_candidate_count: int = 0
    future_ts_count: int = 0
    pre_1970_ts_count: int = 0
    ts_min: pd.Timestamp | None = None
    ts_max: pd.Timestamp | None = None
    ts_format_signatures: set[str] = field(default_factory=set)
    whitespace_issue_count: int = 0
    newline_in_cell_count: int = 0
    replacement_char_count: int = 0
    non_ascii_cell_count: int = 0
    distinct_hashes: set[int] = field(default_factory=set)
    case_raw_values: set[str] = field(default_factory=set)
    case_lower_values: set[str] = field(default_factory=set)
    case_tracking_overflow: bool = False
    freq_counts: Counter[str] = field(default_factory=Counter)
    freq_tracking_overflow: bool = False
    sample_values: list[str] = field(default_factory=list)
    _sample_seen: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class ColumnProfile:
    """Finalized quality profile for a single column."""

    dataset_name: str
    file_name: str
    column_name: str
    ordinal_position: int
    inferred_type: str
    row_count: int
    non_null_count: int
    null_count: int
    null_pct: float
    distinct_count: int
    duplicate_non_null_count: int
    uniqueness_pct: float
    is_candidate_unique_key: bool
    top_value: str
    top_value_pct: float | None
    leading_zero_count: int
    whitespace_issue_count: int
    newline_in_cell_count: int
    replacement_char_count: int
    non_ascii_cell_count: int
    case_variant_count: int
    min_value: str
    max_value: str
    mean_value: float | None
    std_value: float | None
    negative_count: int
    zero_count: int
    outlier_count: int
    non_numeric_invalid_count: int
    timestamp_valid_count: int
    timestamp_invalid_count: int
    future_timestamp_count: int
    pre_1970_timestamp_count: int
    mixed_timestamp_formats: bool
    sample_values: str
    provisional_description: str
    quality_flags: tuple[str, ...]


@dataclass(frozen=True)
class ChronologicalSequenceIssue:
    """Observed timestamp ordering inversion between two timestamp columns in one dataset."""

    dataset_name: str
    earlier_column: str
    later_column: str
    both_valid_count: int
    inversion_count: int
    inversion_pct: float


@dataclass(frozen=True)
class DatasetProfile:
    """Finalized inventory and quality profile for a single CSV file."""

    dataset_name: str
    file_name: str
    file_path: str
    file_size_bytes: int
    detected_encoding: str
    row_count: int
    column_count: int
    columns: tuple[str, ...]
    exact_duplicate_rows: int
    exact_duplicate_pct: float
    duplicate_detection_method: str
    total_missing_cells: int
    overall_missing_pct: float
    candidate_unique_keys: tuple[str, ...]
    composite_candidate_keys: tuple[str, ...]
    column_profiles: tuple[ColumnProfile, ...]
    chronological_issues: tuple[ChronologicalSequenceIssue, ...]
    chunks_processed: int


@dataclass(frozen=True)
class CandidateForeignKey:
    """Heuristic candidate relationship (never a confirmed SQL constraint)."""

    relationship_type: str
    validation_status: str
    cardinality_observed: str
    child_dataset: str
    child_column: str
    parent_dataset: str
    parent_column: str
    match_basis: str
    child_distinct_count: int
    matched_distinct_count: int
    distinct_overlap_pct: float
    child_non_null_rows: int
    orphan_distinct_count: int
    orphan_row_count: int
    orphan_row_pct: float


@dataclass(frozen=True)
class RelationshipCandidateRow:
    """Unified row for reports/relationship_candidates.csv covering PKs and FKs."""

    relationship_type: str
    validation_status: str
    cardinality_observed: str
    source_dataset: str
    source_column: str
    target_dataset: str
    target_column: str
    match_basis: str
    source_distinct_count: int
    matched_distinct_count: int
    match_pct: float
    source_non_null_rows: int
    orphan_distinct_count: int
    orphan_row_count: int
    orphan_row_pct: float


@dataclass(frozen=True)
class ProfilingResult:
    """Complete profiling output across all inspected CSV datasets."""

    generated_at_utc: str
    source_dir: Path
    chunksize: int
    datasets: tuple[DatasetProfile, ...]
    candidate_foreign_keys: tuple[CandidateForeignKey, ...]
    relationship_candidates: tuple[RelationshipCandidateRow, ...]
    inventory_csv_path: Path | None = None
    column_profile_csv_path: Path | None = None
    relationship_candidates_csv_path: Path | None = None
    quality_report_path: Path | None = None
    data_dictionary_path: Path | None = None


def discover_csv_files(raw_dir: Path) -> list[Path]:
    """Recursively discover CSV files inside ``raw_dir`` in deterministic order."""
    if not raw_dir.is_dir():
        raise FileNotFoundError(f"Raw data directory does not exist: {raw_dir}")

    csv_files = sorted(
        (p for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".csv"),
        key=lambda p: p.relative_to(raw_dir).as_posix().lower(),
    )
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found recursively inside: {raw_dir}")
    return csv_files


def _detect_csv_encoding(csv_path: Path) -> str:
    """Detect readable text encoding without modifying source files."""
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with csv_path.open("r", encoding=encoding) as fh:
                while fh.read(262_144):
                    pass
            return encoding
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _is_identifier_name(col_name: str) -> bool:
    lower = col_name.lower()
    return (
        lower == "id"
        or lower.endswith(("_id", "_key", "_code", "_sku", "_pk", "_fk", "_prefix"))
    )


def _singularize(name: str) -> str:
    lower = name.lower()
    for prefix in ("olist_", "raw_", "stg_", "dim_", "fact_"):
        if lower.startswith(prefix):
            lower = lower[len(prefix) :]
    if lower.endswith("_dataset"):
        lower = lower[: -len("_dataset")]
    if lower.endswith("ies") and len(lower) > 3:
        return lower[:-3] + "y"
    if lower.endswith("s") and not lower.endswith("ss") and len(lower) > 1:
        return lower[:-1]
    return lower


def _strip_entity_prefix(col_name: str, dataset_name: str) -> str:
    """Strip singularized dataset prefix from a column name for generic stem matching."""
    c_low = col_name.lower()
    entity = _singularize(dataset_name)
    if c_low.startswith(f"{entity}_"):
        return c_low[len(entity) + 1 :]
    for prefix in ("customer_", "seller_", "geolocation_", "product_", "order_", "review_", "payment_"):
        # Only strip generic entity prefixes if they match the dataset name itself
        if entity == prefix[:-1] and c_low.startswith(prefix):
            return c_low[len(prefix) :]
    return c_low


def _provisional_description(cp_name: str, inferred_type: str, is_pk: bool) -> str:
    """Generate a non-fabricated provisional column description from observed traits."""
    readable = cp_name.replace("_", " ").strip()
    if is_pk:
        role_hint = "Observed candidate unique identifier"
    elif _is_identifier_name(cp_name):
        role_hint = "Observed identifier or code attribute"
    elif inferred_type in ("timestamp", "timestamp_with_invalid_values"):
        role_hint = "Observed date/timestamp attribute"
    elif inferred_type in ("integer", "float", "numeric_with_invalid_values"):
        role_hint = "Observed numeric measure or quantity"
    elif inferred_type == "boolean":
        role_hint = "Observed boolean flag"
    else:
        role_hint = "Observed text or categorical attribute"
    return f"{role_hint} ('{readable}') [PROVISIONAL - requires human confirmation]"


def _update_online_numeric(
    acc: _ColumnAccumulator, values: np.ndarray, rng: np.random.Generator
) -> None:
    """Update exact min/max/mean/M2/counts and bounded reservoir sample from a 1D float array."""
    n_b = int(values.size)
    if n_b == 0:
        return

    b_min = float(np.min(values))
    b_max = float(np.max(values))
    acc.num_min = b_min if acc.num_min is None else min(acc.num_min, b_min)
    acc.num_max = b_max if acc.num_max is None else max(acc.num_max, b_max)
    acc.negative_count += int(np.sum(values < 0))
    acc.zero_count += int(np.sum(values == 0))

    b_mean = float(np.mean(values))
    b_m2 = float(np.sum((values - b_mean) ** 2))
    n_a = acc.finite_num_count - n_b
    if n_a == 0:
        acc.num_mean = b_mean
        acc.num_m2 = b_m2
    else:
        total = n_a + n_b
        delta = b_mean - acc.num_mean
        acc.num_mean += delta * (n_b / total)
        acc.num_m2 += b_m2 + (delta ** 2) * (n_a * n_b / total)

    for val in values.tolist():
        acc.num_seen_for_reservoir += 1
        if len(acc.num_sample) < _SAMPLE_LIMIT:
            acc.num_sample.append(val)
        else:
            idx = int(rng.integers(0, acc.num_seen_for_reservoir))
            if idx < _SAMPLE_LIMIT:
                acc.num_sample[idx] = val


def _classify_timestamp_signature(raw_val: str) -> str:
    """Classify the syntactic shape of a timestamp string to detect mixed formats."""
    if _ISO_DATE_RE.match(raw_val):
        sep = "T" if "T" in raw_val else ("space" if " " in raw_val else "date_only")
        tz = "tz" if _TZ_SUFFIX_RE.search(raw_val) else "naive"
        return f"iso:{sep}:{tz}"
    if _SLASH_DATE_RE.match(raw_val):
        return "slash"
    if _DASH_DMY_RE.match(raw_val):
        return "dash_dmy"
    return "other"


def _compute_iqr_bounds(sample: list[float]) -> tuple[float, float] | None:
    if len(sample) < 4:
        return None
    arr = np.asarray(sample, dtype=float)
    q1, q3 = np.percentile(arr, [25, 75])
    iqr = float(q3 - q1)
    return (float(q1) - 1.5 * iqr, float(q3) + 1.5 * iqr)


def _count_outliers_chunked(
    csv_path: Path,
    encoding: str,
    bounds_by_col: dict[str, tuple[float, float]],
    chunksize: int,
) -> dict[str, int]:
    """Count exact IQR outliers across chunks when a numeric column exceeded the sample cap."""
    counts = {col: 0 for col in bounds_by_col}
    if not bounds_by_col:
        return counts

    cols = list(bounds_by_col.keys())
    for chunk in pd.read_csv(
        csv_path,
        usecols=cols,
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        for col, (lower, upper) in bounds_by_col.items():
            stripped = chunk[col].str.strip()
            vals = stripped[stripped != ""]
            if vals.empty:
                continue
            nums = pd.to_numeric(vals, errors="coerce")
            finite = nums[nums.notna() & np.isfinite(nums)]
            if not finite.empty:
                counts[col] += int(((finite < lower) | (finite > upper)).sum())
    return counts


def _find_composite_candidate_keys(
    csv_path: Path,
    encoding: str,
    non_null_cols: list[str],
    row_count: int,
    chunksize: int,
) -> tuple[str, ...]:
    """Identify 2-column composite candidate keys when no single column is unique."""
    if row_count <= 0 or len(non_null_cols) < 2:
        return ()

    candidates = non_null_cols[:6]
    pairs = list(itertools.combinations(candidates, 2))
    seen_by_pair: dict[tuple[str, str], set[int]] = {p: set() for p in pairs}
    broken_pairs: set[tuple[str, str]] = set()

    for chunk in pd.read_csv(
        csv_path,
        usecols=candidates,
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        active_pairs = [p for p in pairs if p not in broken_pairs]
        if not active_pairs:
            break
        for c1, c2 in active_pairs:
            pair_df = pd.DataFrame(
                {
                    c1: chunk[c1].str.strip(),
                    c2: chunk[c2].str.strip(),
                }
            )
            hashes = pd.util.hash_pandas_object(pair_df, index=False).to_numpy()
            seen = seen_by_pair[(c1, c2)]
            for h in hashes:
                hv = int(h)
                if hv in seen:
                    broken_pairs.add((c1, c2))
                    break
                seen.add(hv)

    return tuple(f"({c1}, {c2})" for c1, c2 in pairs if (c1, c2) not in broken_pairs)


def _analyze_chronological_sequences(
    csv_path: Path,
    dataset_name: str,
    encoding: str,
    ts_cols: list[str],
    chunksize: int,
) -> tuple[ChronologicalSequenceIssue, ...]:
    """Detect inverted timestamps between dominant chronological column pairs via chunks."""
    if len(ts_cols) < 2:
        return ()

    pairs = list(itertools.combinations(ts_cols, 2))
    stats: dict[tuple[str, str], list[int]] = {p: [0, 0, 0] for p in pairs}  # lt, eq, gt

    for chunk in pd.read_csv(
        csv_path,
        usecols=ts_cols,
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        parsed_cols: dict[str, pd.Series] = {}
        for col in ts_cols:
            stripped = chunk[col].str.strip()
            ts = pd.to_datetime(stripped.where(stripped != "", None), format="mixed", errors="coerce", utc=True)
            parsed_cols[col] = ts

        for c_a, c_b in pairs:
            ta = parsed_cols[c_a]
            tb = parsed_cols[c_b]
            valid = ta.notna() & tb.notna()
            if not valid.any():
                continue
            va = ta[valid]
            vb = tb[valid]
            stats[(c_a, c_b)][0] += int((va < vb).sum())
            stats[(c_a, c_b)][1] += int((va == vb).sum())
            stats[(c_a, c_b)][2] += int((va > vb).sum())

    issues: list[ChronologicalSequenceIssue] = []
    for (c_a, c_b), (lt_cnt, eq_cnt, gt_cnt) in stats.items():
        both_valid = lt_cnt + eq_cnt + gt_cnt
        if both_valid < 4:
            continue
        # Check dominant direction (either c_a <= c_b or c_b <= c_a with >= 85% consistency)
        if (lt_cnt + eq_cnt) / both_valid >= 0.85 and lt_cnt > 0 and gt_cnt > 0:
            issues.append(
                ChronologicalSequenceIssue(
                    dataset_name=dataset_name,
                    earlier_column=c_a,
                    later_column=c_b,
                    both_valid_count=both_valid,
                    inversion_count=gt_cnt,
                    inversion_pct=round(gt_cnt / both_valid * 100.0, 4),
                )
            )
        elif (gt_cnt + eq_cnt) / both_valid >= 0.85 and gt_cnt > 0 and lt_cnt > 0:
            issues.append(
                ChronologicalSequenceIssue(
                    dataset_name=dataset_name,
                    earlier_column=c_b,
                    later_column=c_a,
                    both_valid_count=both_valid,
                    inversion_count=lt_cnt,
                    inversion_pct=round(lt_cnt / both_valid * 100.0, 4),
                )
            )
    return tuple(issues)


def _infer_column_type(acc: _ColumnAccumulator) -> str:
    if acc.non_null_count == 0:
        return "empty"
    if acc.bool_count == acc.non_null_count:
        return "boolean"
    if acc.int_count == acc.non_null_count:
        return "integer"
    if acc.finite_num_count == acc.non_null_count:
        return "float"
    if acc.ts_valid_count == acc.non_null_count:
        return "timestamp"
    if acc.ts_valid_count > 0 and (acc.ts_valid_count / acc.non_null_count) >= 0.5:
        return "timestamp_with_invalid_values"
    if acc.finite_num_count > 0 and (acc.finite_num_count / acc.non_null_count) >= 0.5:
        return "numeric_with_invalid_values"
    return "string"


def profile_csv_file(
    csv_path: Path,
    *,
    dataset_name: str | None = None,
    project_root: Path = PROJECT_ROOT,
    chunksize: int = DEFAULT_CHUNKSIZE,
    reference_now_utc: pd.Timestamp | None = None,
) -> tuple[DatasetProfile, dict[str, set[int]]]:
    """Profile a single CSV file in chunks without modifying the source file."""
    if chunksize <= 0:
        raise ValueError(f"chunksize must be positive, got {chunksize}.")

    resolved_name = dataset_name or csv_path.stem
    now_utc = reference_now_utc or pd.Timestamp(datetime.now(timezone.utc))
    file_size = csv_path.stat().st_size
    encoding = _detect_csv_encoding(csv_path)

    try:
        rel_path = csv_path.relative_to(project_root).as_posix()
    except ValueError:
        rel_path = str(csv_path)

    logger.info("Profiling %s (%s bytes, encoding=%s)", rel_path, f"{file_size:,}", encoding)

    try:
        header_df = pd.read_csv(
            csv_path, nrows=0, dtype=str, keep_default_na=False, encoding=encoding
        )
        columns = list(header_df.columns)
    except pd.errors.EmptyDataError:
        empty_profile = DatasetProfile(
            dataset_name=resolved_name,
            file_name=csv_path.name,
            file_path=rel_path,
            file_size_bytes=file_size,
            detected_encoding=encoding,
            row_count=0,
            column_count=0,
            columns=(),
            exact_duplicate_rows=0,
            exact_duplicate_pct=0.0,
            duplicate_detection_method="exact_full_row_hash_64bit",
            total_missing_cells=0,
            overall_missing_pct=0.0,
            candidate_unique_keys=(),
            composite_candidate_keys=(),
            column_profiles=(),
            chronological_issues=(),
            chunks_processed=0,
        )
        return empty_profile, {}

    accs = {
        col: _ColumnAccumulator(column_name=col, ordinal_position=idx)
        for idx, col in enumerate(columns, start=1)
    }
    rng = np.random.default_rng(seed=42)
    seen_row_hashes: set[int] = set()
    total_rows = 0
    exact_duplicates = 0
    chunks_processed = 0

    for chunk in pd.read_csv(
        csv_path,
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        chunks_processed += 1
        n_rows = len(chunk)
        total_rows += n_rows

        row_hashes = pd.util.hash_pandas_object(chunk, index=False).to_numpy()
        for h in row_hashes:
            hv = int(h)
            if hv in seen_row_hashes:
                exact_duplicates += 1
            else:
                seen_row_hashes.add(hv)

        for col in columns:
            acc = accs[col]
            acc.row_count += n_rows
            raw_series = chunk[col]
            stripped = raw_series.str.strip()
            non_null_mask = stripped != ""
            n_non_null = int(non_null_mask.sum())
            if n_non_null == 0:
                continue

            acc.non_null_count += n_non_null
            raw_non_null = raw_series[non_null_mask]
            non_null = stripped[non_null_mask]

            # Text and encoding anomaly signals
            acc.whitespace_issue_count += int((raw_non_null != non_null).sum())
            acc.newline_in_cell_count += int(
                non_null.str.contains(r"[\r\n]", regex=True).sum()
            )
            acc.replacement_char_count += int(non_null.str.contains("\ufffd", regex=False).sum())
            acc.non_ascii_cell_count += int(
                non_null.str.contains(r"[^\x00-\x7f]", regex=True).sum()
            )

            # Sample up to 3 distinct non-null values
            if len(acc.sample_values) < _MAX_SAMPLE_VALUES:
                for val in non_null.tolist():
                    if val not in acc._sample_seen:
                        acc._sample_seen.add(val)
                        acc.sample_values.append(val[:80].replace("\n", " ").replace("\r", " "))
                        if len(acc.sample_values) >= _MAX_SAMPLE_VALUES:
                            break

            # Track distinct value hashes for cardinality and FK candidate overlap
            val_hashes = pd.util.hash_pandas_object(non_null, index=False).to_numpy()
            acc.distinct_hashes.update(int(h) for h in val_hashes)

            # Bounded frequency & case-variation tracking
            if not acc.freq_tracking_overflow:
                acc.freq_counts.update(non_null.tolist())
                if len(acc.freq_counts) > _MAX_FREQ_TRACK_DISTINCT:
                    acc.freq_counts.clear()
                    acc.freq_tracking_overflow = True

            if not acc.case_tracking_overflow:
                for val in non_null.unique().tolist():
                    acc.case_raw_values.add(val)
                    acc.case_lower_values.add(val.lower())
                    if len(acc.case_raw_values) > _MAX_CASE_TRACK_DISTINCT:
                        acc.case_raw_values.clear()
                        acc.case_lower_values.clear()
                        acc.case_tracking_overflow = True
                        break

            # Boolean & integer checks
            acc.bool_count += int(non_null.str.lower().isin({"true", "false"}).sum())
            is_int_mask = non_null.str.fullmatch(_INT_RE)
            acc.int_count += int(is_int_mask.sum())
            acc.leading_zero_count += int(non_null.str.fullmatch(_LEADING_ZERO_RE).sum())

            # Numeric parse check
            parsed_num = pd.to_numeric(non_null, errors="coerce")
            is_parsed_num = parsed_num.notna()
            is_finite_mask = is_parsed_num & np.isfinite(parsed_num)
            n_finite = int(is_finite_mask.sum())
            n_non_finite = int((is_parsed_num & ~np.isfinite(parsed_num)).sum())
            acc.finite_num_count += n_finite
            acc.non_finite_num_count += n_non_finite
            if n_finite > 0:
                finite_vals = parsed_num[is_finite_mask].to_numpy(dtype=float)
                _update_online_numeric(acc, finite_vals, rng)

            # Timestamp parse check (exclude pure numbers/booleans to avoid epoch false positives)
            is_ts_candidate = (
                ~non_null.str.fullmatch(_PURE_NUMBER_RE)
                & ~non_null.str.lower().isin({"true", "false"})
                & non_null.str.contains(_TS_CANDIDATE_DIGIT_RE, regex=True)
                & non_null.str.contains(_TS_CANDIDATE_SEP_RE, regex=True)
            )
            ts_candidates = non_null[is_ts_candidate]
            if not ts_candidates.empty:
                acc.ts_candidate_count += len(ts_candidates)
                parsed_ts = pd.to_datetime(
                    ts_candidates, format="mixed", errors="coerce", utc=True
                )
                valid_mask = parsed_ts.notna()
                n_ts_valid = int(valid_mask.sum())
                acc.ts_valid_count += n_ts_valid
                if n_ts_valid > 0:
                    valid_ts = parsed_ts[valid_mask]
                    c_min = valid_ts.min()
                    c_max = valid_ts.max()
                    acc.ts_min = c_min if acc.ts_min is None or c_min < acc.ts_min else acc.ts_min
                    acc.ts_max = c_max if acc.ts_max is None or c_max > acc.ts_max else acc.ts_max
                    acc.future_ts_count += int((valid_ts > now_utc).sum())
                    acc.pre_1970_ts_count += int((valid_ts < _PRE_1970_UTC).sum())

                    for raw_ts in ts_candidates[valid_mask].iloc[:100].tolist():
                        acc.ts_format_signatures.add(_classify_timestamp_signature(raw_ts))

    inferred_types = {col: _infer_column_type(accs[col]) for col in columns}

    # Exact IQR outlier computation (in-memory if <= _SAMPLE_LIMIT, else 2nd chunk pass)
    outlier_counts: dict[str, int] = {col: 0 for col in columns}
    large_numeric_bounds: dict[str, tuple[float, float]] = {}
    for col in columns:
        acc = accs[col]
        if inferred_types[col] in ("integer", "float", "numeric_with_invalid_values"):
            bounds = _compute_iqr_bounds(acc.num_sample)
            if bounds is not None:
                lower, upper = bounds
                if acc.finite_num_count <= _SAMPLE_LIMIT:
                    arr = np.asarray(acc.num_sample, dtype=float)
                    outlier_counts[col] = int(np.sum((arr < lower) | (arr > upper)))
                else:
                    large_numeric_bounds[col] = (lower, upper)

    if large_numeric_bounds:
        outlier_counts.update(
            _count_outliers_chunked(csv_path, encoding, large_numeric_bounds, chunksize)
        )

    column_profiles: list[ColumnProfile] = []
    candidate_unique_keys: list[str] = []
    total_missing_cells = 0

    for col in columns:
        acc = accs[col]
        inferred_type = inferred_types[col]
        null_count = acc.row_count - acc.non_null_count
        total_missing_cells += null_count
        null_pct = round((null_count / acc.row_count * 100.0) if acc.row_count > 0 else 0.0, 2)
        distinct_count = len(acc.distinct_hashes)
        dup_non_null = max(0, acc.non_null_count - distinct_count)
        uniqueness_pct = round(
            (distinct_count / acc.non_null_count * 100.0) if acc.non_null_count > 0 else 0.0,
            2,
        )
        is_candidate_key = (
            acc.row_count > 0
            and acc.non_null_count == acc.row_count
            and distinct_count == acc.row_count
        )
        if is_candidate_key:
            candidate_unique_keys.append(col)

        top_value = ""
        top_value_pct: float | None = None
        if not acc.freq_tracking_overflow and acc.freq_counts and acc.non_null_count > 0:
            top_val, top_cnt = acc.freq_counts.most_common(1)[0]
            top_value = top_val[:80].replace("\n", " ").replace("\r", " ")
            top_value_pct = round(top_cnt / acc.non_null_count * 100.0, 2)

        case_variant_count = (
            max(0, len(acc.case_raw_values) - len(acc.case_lower_values))
            if not acc.case_tracking_overflow
            else 0
        )

        is_numeric = inferred_type in ("integer", "float", "numeric_with_invalid_values")
        is_timestamp = inferred_type in ("timestamp", "timestamp_with_invalid_values")

        min_val = ""
        max_val = ""
        mean_val: float | None = None
        std_val: float | None = None
        neg_count = 0
        zero_count = 0
        outlier_count = 0
        non_num_invalid = 0
        ts_valid = 0
        ts_invalid = 0
        future_ts = 0
        pre_1970_ts = 0
        mixed_ts_formats = False

        if is_numeric and acc.finite_num_count > 0:
            min_val = f"{acc.num_min:g}" if acc.num_min is not None else ""
            max_val = f"{acc.num_max:g}" if acc.num_max is not None else ""
            mean_val = round(acc.num_mean, 4)
            std_val = (
                round(math.sqrt(acc.num_m2 / (acc.finite_num_count - 1)), 4)
                if acc.finite_num_count > 1
                else 0.0
            )
            neg_count = acc.negative_count
            zero_count = acc.zero_count
            outlier_count = outlier_counts[col]
            if inferred_type == "numeric_with_invalid_values":
                non_num_invalid = acc.non_null_count - acc.finite_num_count
            else:
                non_num_invalid = acc.non_finite_num_count

        if is_timestamp:
            min_val = acc.ts_min.isoformat() if acc.ts_min is not None else ""
            max_val = acc.ts_max.isoformat() if acc.ts_max is not None else ""
            ts_valid = acc.ts_valid_count
            ts_invalid = acc.non_null_count - acc.ts_valid_count
            future_ts = acc.future_ts_count
            pre_1970_ts = acc.pre_1970_ts_count
            mixed_ts_formats = len(acc.ts_format_signatures) > 1

        flags: list[str] = []
        if acc.row_count > 0 and acc.non_null_count == 0:
            flags.append("ALL_NULL")
        elif null_pct >= _HIGH_NULL_PCT_THRESHOLD:
            flags.append("HIGH_NULLS")
        if acc.leading_zero_count > 0 and inferred_type in ("integer", "string"):
            flags.append("LEADING_ZEROS")
        if acc.whitespace_issue_count > 0:
            flags.append("WHITESPACE_PADDING")
        if acc.newline_in_cell_count > 0:
            flags.append("EMBEDDED_NEWLINES")
        if acc.replacement_char_count > 0:
            flags.append("ENCODING_REPLACEMENT_CHAR")
        if case_variant_count > 0:
            flags.append("CASE_VARIATIONS")
        if neg_count > 0:
            flags.append("NEGATIVE_VALUES")
        if acc.non_finite_num_count > 0:
            flags.append("NON_FINITE_NUMERIC")
        if non_num_invalid > 0:
            flags.append("INVALID_NUMERIC_VALUES")
        if outlier_count > 0:
            flags.append("NUMERIC_OUTLIERS")
        if ts_invalid > 0:
            flags.append("TIMESTAMP_PARSE_ERRORS")
        if future_ts > 0:
            flags.append("FUTURE_TIMESTAMPS")
        if pre_1970_ts > 0:
            flags.append("PRE_1970_TIMESTAMPS")
        if mixed_ts_formats:
            flags.append("MIXED_TIMESTAMP_FORMATS")
        if (
            not is_candidate_key
            and _is_identifier_name(col)
            and acc.non_null_count > 0
            and uniqueness_pct >= 98.0
            and (null_count > 0 or distinct_count < acc.non_null_count)
        ):
            flags.append("BROKEN_UNIQUE_KEY_CANDIDATE")

        column_profiles.append(
            ColumnProfile(
                dataset_name=resolved_name,
                file_name=csv_path.name,
                column_name=col,
                ordinal_position=acc.ordinal_position,
                inferred_type=inferred_type,
                row_count=acc.row_count,
                non_null_count=acc.non_null_count,
                null_count=null_count,
                null_pct=null_pct,
                distinct_count=distinct_count,
                duplicate_non_null_count=dup_non_null,
                uniqueness_pct=uniqueness_pct,
                is_candidate_unique_key=is_candidate_key,
                top_value=top_value,
                top_value_pct=top_value_pct,
                leading_zero_count=acc.leading_zero_count,
                whitespace_issue_count=acc.whitespace_issue_count,
                newline_in_cell_count=acc.newline_in_cell_count,
                replacement_char_count=acc.replacement_char_count,
                non_ascii_cell_count=acc.non_ascii_cell_count,
                case_variant_count=case_variant_count,
                min_value=min_val,
                max_value=max_val,
                mean_value=mean_val,
                std_value=std_val,
                negative_count=neg_count,
                zero_count=zero_count,
                outlier_count=outlier_count,
                non_numeric_invalid_count=non_num_invalid,
                timestamp_valid_count=ts_valid,
                timestamp_invalid_count=ts_invalid,
                future_timestamp_count=future_ts,
                pre_1970_timestamp_count=pre_1970_ts,
                mixed_timestamp_formats=mixed_ts_formats,
                sample_values=" | ".join(acc.sample_values),
                provisional_description=_provisional_description(
                    col, inferred_type, is_candidate_key
                ),
                quality_flags=tuple(flags),
            )
        )

    composite_keys: tuple[str, ...] = ()
    if total_rows > 0 and not candidate_unique_keys:
        non_null_key_cols = [
            cp.column_name
            for cp in column_profiles
            if cp.null_count == 0 and cp.inferred_type in ("integer", "string")
        ]
        composite_keys = _find_composite_candidate_keys(
            csv_path, encoding, non_null_key_cols, total_rows, chunksize
        )

    ts_cols = [
        cp.column_name
        for cp in column_profiles
        if cp.inferred_type in ("timestamp", "timestamp_with_invalid_values")
    ]
    chron_issues = _analyze_chronological_sequences(
        csv_path, resolved_name, encoding, ts_cols, chunksize
    )

    total_cells = total_rows * len(columns)
    dup_pct = round((exact_duplicates / total_rows * 100.0) if total_rows > 0 else 0.0, 2)
    missing_pct = round((total_missing_cells / total_cells * 100.0) if total_cells > 0 else 0.0, 2)

    profile = DatasetProfile(
        dataset_name=resolved_name,
        file_name=csv_path.name,
        file_path=rel_path,
        file_size_bytes=file_size,
        detected_encoding=encoding,
        row_count=total_rows,
        column_count=len(columns),
        columns=tuple(columns),
        exact_duplicate_rows=exact_duplicates,
        exact_duplicate_pct=dup_pct,
        duplicate_detection_method="exact_full_row_hash_64bit",
        total_missing_cells=total_missing_cells,
        overall_missing_pct=missing_pct,
        candidate_unique_keys=tuple(candidate_unique_keys),
        composite_candidate_keys=composite_keys,
        column_profiles=tuple(column_profiles),
        chronological_issues=chron_issues,
        chunks_processed=chunks_processed,
    )
    distinct_hashes_by_col = {col: accs[col].distinct_hashes for col in columns}
    return profile, distinct_hashes_by_col


def _fk_name_match_reason(
    child_dataset: str,
    child_col: str,
    parent_dataset: str,
    parent_col: str,
) -> str | None:
    """Return a heuristic name-match reason if column names suggest a parent-child link."""
    c_low = child_col.lower()
    p_low = parent_col.lower()
    p_singular = _singularize(parent_dataset)

    if c_low == p_low:
        return f"exact_name_match ({child_col})"
    if p_low == "id" and c_low == f"{p_singular}_id":
        return f"table_id_match ({child_col} -> {parent_dataset}.id)"
    if len(p_low) > 2 and c_low.endswith(f"_{p_low}"):
        return f"suffix_name_match ({child_col} ends with _{parent_col})"

    c_stem = _strip_entity_prefix(child_col, child_dataset)
    p_stem = _strip_entity_prefix(parent_col, parent_dataset)
    if len(c_stem) >= 4 and c_stem == p_stem and _is_identifier_name(child_col):
        return f"shared_identifier_stem ({c_stem})"
    return None


def _count_orphan_rows_chunked(
    csv_path: Path,
    encoding: str,
    child_col: str,
    parent_hashes: set[int],
    chunksize: int,
) -> tuple[int, int]:
    """Count non-null rows and orphan rows in child_col via chunked reading."""
    non_null_rows = 0
    orphan_rows = 0
    for chunk in pd.read_csv(
        csv_path,
        usecols=[child_col],
        chunksize=chunksize,
        dtype=str,
        keep_default_na=False,
        encoding=encoding,
    ):
        stripped = chunk[child_col].str.strip()
        non_null = stripped[stripped != ""]
        if non_null.empty:
            continue
        non_null_rows += len(non_null)
        hashes = pd.util.hash_pandas_object(non_null, index=False).to_numpy()
        orphan_rows += sum(1 for h in hashes if int(h) not in parent_hashes)
    return non_null_rows, orphan_rows


def _types_compatible_for_fk(type_a: str, type_b: str) -> bool:
    key_types = {"integer", "string"}
    if type_a in key_types and type_b in key_types:
        return type_a == type_b
    return False


def suggest_candidate_foreign_keys(
    datasets: list[DatasetProfile],
    hashes_by_dataset: dict[str, dict[str, set[int]]],
    source_paths: dict[str, Path],
    *,
    chunksize: int = DEFAULT_CHUNKSIZE,
) -> tuple[CandidateForeignKey, ...]:
    """Suggest heuristic candidate relationships using column names, uniqueness, and value overlap."""
    pk_parents: list[tuple[DatasetProfile, ColumnProfile, set[int]]] = []
    non_pk_targets: list[tuple[DatasetProfile, ColumnProfile, set[int]]] = []

    for ds in datasets:
        for cp in ds.column_profiles:
            if cp.inferred_type not in ("integer", "string") or cp.distinct_count == 0:
                continue
            hashes = hashes_by_dataset[ds.dataset_name][cp.column_name]
            if cp.is_candidate_unique_key:
                pk_parents.append((ds, cp, hashes))
            elif _is_identifier_name(cp.column_name) and cp.distinct_count >= 2:
                non_pk_targets.append((ds, cp, hashes))

    suggestions: list[CandidateForeignKey] = []
    seen_pairs: set[tuple[str, str, str, str]] = set()

    # 1. Links targeting unique candidate PKs (1:1 or N:1)
    for child_ds in datasets:
        for child_cp in child_ds.column_profiles:
            if child_cp.inferred_type not in ("integer", "string") or child_cp.distinct_count == 0:
                continue
            child_hashes = hashes_by_dataset[child_ds.dataset_name][child_cp.column_name]

            for parent_ds, parent_cp, parent_hashes in pk_parents:
                if child_ds.dataset_name == parent_ds.dataset_name:
                    continue
                if not _types_compatible_for_fk(child_cp.inferred_type, parent_cp.inferred_type):
                    continue

                name_reason = _fk_name_match_reason(
                    child_ds.dataset_name,
                    child_cp.column_name,
                    parent_ds.dataset_name,
                    parent_cp.column_name,
                )
                matched_distinct = len(child_hashes & parent_hashes)
                if matched_distinct == 0:
                    continue

                overlap_pct = round(matched_distinct / len(child_hashes) * 100.0, 2)
                if name_reason is not None:
                    basis = f"{name_reason} + value_overlap ({overlap_pct:.2f}%)"
                elif (
                    _is_identifier_name(child_cp.column_name)
                    and _is_identifier_name(parent_cp.column_name)
                    and overlap_pct >= 80.0
                    and len(child_hashes) >= 3
                ):
                    basis = f"identifier_value_overlap ({overlap_pct:.2f}%)"
                else:
                    continue

                non_null_rows, orphan_rows = _count_orphan_rows_chunked(
                    source_paths[child_ds.dataset_name],
                    child_ds.detected_encoding,
                    child_cp.column_name,
                    parent_hashes,
                    chunksize,
                )
                orphan_distinct = len(child_hashes) - matched_distinct
                orphan_row_pct = round(
                    (orphan_rows / non_null_rows * 100.0) if non_null_rows > 0 else 0.0, 2
                )
                cardinality = (
                    "1:1"
                    if child_cp.distinct_count == child_cp.non_null_count
                    else "N:1"
                )
                status = (
                    "CANDIDATE (0 orphans)"
                    if orphan_rows == 0
                    else "CANDIDATE (with orphans)"
                )
                key = (
                    child_ds.dataset_name,
                    child_cp.column_name,
                    parent_ds.dataset_name,
                    parent_cp.column_name,
                )
                seen_pairs.add(key)
                suggestions.append(
                    CandidateForeignKey(
                        relationship_type="FOREIGN_KEY_CANDIDATE",
                        validation_status=status,
                        cardinality_observed=cardinality,
                        child_dataset=child_ds.dataset_name,
                        child_column=child_cp.column_name,
                        parent_dataset=parent_ds.dataset_name,
                        parent_column=parent_cp.column_name,
                        match_basis=basis,
                        child_distinct_count=len(child_hashes),
                        matched_distinct_count=matched_distinct,
                        distinct_overlap_pct=overlap_pct,
                        child_non_null_rows=non_null_rows,
                        orphan_distinct_count=orphan_distinct,
                        orphan_row_count=orphan_rows,
                        orphan_row_pct=orphan_row_pct,
                    )
                )

    # 2. Shared non-unique identifier references (e.g., zip prefix tables or N:M links)
    for child_ds, child_cp, child_hashes in non_pk_targets:
        for ref_ds, ref_cp, ref_hashes in non_pk_targets:
            if child_ds.dataset_name == ref_ds.dataset_name:
                continue
            if not _types_compatible_for_fk(child_cp.inferred_type, ref_cp.inferred_type):
                continue
            # Prefer referencing the table with larger distinct key coverage as target
            if len(ref_hashes) < len(child_hashes):
                continue

            pair_key = (
                child_ds.dataset_name,
                child_cp.column_name,
                ref_ds.dataset_name,
                ref_cp.column_name,
            )
            reverse_key = (
                ref_ds.dataset_name,
                ref_cp.column_name,
                child_ds.dataset_name,
                child_cp.column_name,
            )
            if pair_key in seen_pairs or reverse_key in seen_pairs:
                continue

            name_reason = _fk_name_match_reason(
                child_ds.dataset_name,
                child_cp.column_name,
                ref_ds.dataset_name,
                ref_cp.column_name,
            )
            if name_reason is None:
                continue

            matched_distinct = len(child_hashes & ref_hashes)
            if matched_distinct == 0:
                continue
            overlap_pct = round(matched_distinct / len(child_hashes) * 100.0, 2)
            if overlap_pct < 50.0:
                continue

            non_null_rows, orphan_rows = _count_orphan_rows_chunked(
                source_paths[child_ds.dataset_name],
                child_ds.detected_encoding,
                child_cp.column_name,
                ref_hashes,
                chunksize,
            )
            orphan_distinct = len(child_hashes) - matched_distinct
            orphan_row_pct = round(
                (orphan_rows / non_null_rows * 100.0) if non_null_rows > 0 else 0.0, 2
            )
            seen_pairs.add(pair_key)
            suggestions.append(
                CandidateForeignKey(
                    relationship_type="SHARED_NON_UNIQUE_REFERENCE",
                    validation_status="HYPOTHESIS (target not unique)",
                    cardinality_observed="N:M",
                    child_dataset=child_ds.dataset_name,
                    child_column=child_cp.column_name,
                    parent_dataset=ref_ds.dataset_name,
                    parent_column=ref_cp.column_name,
                    match_basis=f"{name_reason} + value_overlap ({overlap_pct:.2f}%)",
                    child_distinct_count=len(child_hashes),
                    matched_distinct_count=matched_distinct,
                    distinct_overlap_pct=overlap_pct,
                    child_non_null_rows=non_null_rows,
                    orphan_distinct_count=orphan_distinct,
                    orphan_row_count=orphan_rows,
                    orphan_row_pct=orphan_row_pct,
                )
            )

    suggestions.sort(
        key=lambda fk: (
            fk.relationship_type,
            -fk.distinct_overlap_pct,
            fk.child_dataset,
            fk.child_column,
            fk.parent_dataset,
        )
    )
    return tuple(suggestions)


def _build_relationship_candidates(
    datasets: tuple[DatasetProfile, ...],
    candidate_fks: tuple[CandidateForeignKey, ...],
) -> tuple[RelationshipCandidateRow, ...]:
    """Combine PK candidates, composite PK candidates, broken identifiers, and FK candidates."""
    rows: list[RelationshipCandidateRow] = []

    for ds in datasets:
        for cp in ds.column_profiles:
            if cp.is_candidate_unique_key:
                rows.append(
                    RelationshipCandidateRow(
                        relationship_type="PRIMARY_KEY_CANDIDATE",
                        validation_status="VALIDATED_UNIQUE_NON_NULL",
                        cardinality_observed="1:1_ENTITY_KEY",
                        source_dataset=ds.dataset_name,
                        source_column=cp.column_name,
                        target_dataset="",
                        target_column="",
                        match_basis="0_nulls + 100pct_distinct",
                        source_distinct_count=cp.distinct_count,
                        matched_distinct_count=cp.distinct_count,
                        match_pct=100.0,
                        source_non_null_rows=cp.non_null_count,
                        orphan_distinct_count=0,
                        orphan_row_count=0,
                        orphan_row_pct=0.0,
                    )
                )
            elif "BROKEN_UNIQUE_KEY_CANDIDATE" in cp.quality_flags:
                rows.append(
                    RelationshipCandidateRow(
                        relationship_type="BROKEN_KEY_CANDIDATE",
                        validation_status="HYPOTHESIS (duplicates_or_nulls)",
                        cardinality_observed="NON_UNIQUE",
                        source_dataset=ds.dataset_name,
                        source_column=cp.column_name,
                        target_dataset="",
                        target_column="",
                        match_basis="identifier_name + near_unique",
                        source_distinct_count=cp.distinct_count,
                        matched_distinct_count=cp.distinct_count,
                        match_pct=cp.uniqueness_pct,
                        source_non_null_rows=cp.non_null_count,
                        orphan_distinct_count=0,
                        orphan_row_count=cp.duplicate_non_null_count,
                        orphan_row_pct=0.0,
                    )
                )

        for comp_key in ds.composite_candidate_keys:
            rows.append(
                RelationshipCandidateRow(
                    relationship_type="COMPOSITE_PK_CANDIDATE",
                    validation_status="VALIDATED_COMPOSITE_UNIQUE",
                    cardinality_observed="COMPOSITE_ENTITY_KEY",
                    source_dataset=ds.dataset_name,
                    source_column=comp_key,
                    target_dataset="",
                    target_column="",
                    match_basis="0_nulls + 100pct_composite_distinct",
                    source_distinct_count=ds.row_count,
                    matched_distinct_count=ds.row_count,
                    match_pct=100.0,
                    source_non_null_rows=ds.row_count,
                    orphan_distinct_count=0,
                    orphan_row_count=0,
                    orphan_row_pct=0.0,
                )
            )

    for fk in candidate_fks:
        rows.append(
            RelationshipCandidateRow(
                relationship_type=fk.relationship_type,
                validation_status=fk.validation_status,
                cardinality_observed=fk.cardinality_observed,
                source_dataset=fk.child_dataset,
                source_column=fk.child_column,
                target_dataset=fk.parent_dataset,
                target_column=fk.parent_column,
                match_basis=fk.match_basis,
                source_distinct_count=fk.child_distinct_count,
                matched_distinct_count=fk.matched_distinct_count,
                match_pct=fk.distinct_overlap_pct,
                source_non_null_rows=fk.child_non_null_rows,
                orphan_distinct_count=fk.orphan_distinct_count,
                orphan_row_count=fk.orphan_row_count,
                orphan_row_pct=fk.orphan_row_pct,
            )
        )

    return tuple(rows)


def _write_inventory_csv(datasets: tuple[DatasetProfile, ...], output_path: Path) -> None:
    rows = []
    for ds in datasets:
        numeric_issue_cols = [
            cp.column_name
            for cp in ds.column_profiles
            if any(
                f in cp.quality_flags
                for f in (
                    "NEGATIVE_VALUES",
                    "NON_FINITE_NUMERIC",
                    "INVALID_NUMERIC_VALUES",
                    "NUMERIC_OUTLIERS",
                )
            )
        ]
        ts_issue_cols = [
            cp.column_name
            for cp in ds.column_profiles
            if any(
                f in cp.quality_flags
                for f in (
                    "TIMESTAMP_PARSE_ERRORS",
                    "FUTURE_TIMESTAMPS",
                    "PRE_1970_TIMESTAMPS",
                    "MIXED_TIMESTAMP_FORMATS",
                )
            )
        ]
        rows.append(
            {
                "dataset_name": ds.dataset_name,
                "file_name": ds.file_name,
                "file_path": ds.file_path,
                "file_size_bytes": ds.file_size_bytes,
                "detected_encoding": ds.detected_encoding,
                "row_count": ds.row_count,
                "column_count": ds.column_count,
                "columns": "; ".join(ds.columns),
                "chunks_processed": ds.chunks_processed,
                "exact_duplicate_rows": ds.exact_duplicate_rows,
                "exact_duplicate_pct": ds.exact_duplicate_pct,
                "duplicate_detection_method": ds.duplicate_detection_method,
                "total_missing_cells": ds.total_missing_cells,
                "overall_missing_pct": ds.overall_missing_pct,
                "candidate_unique_keys": "; ".join(ds.candidate_unique_keys),
                "composite_candidate_keys": "; ".join(ds.composite_candidate_keys),
                "numeric_anomaly_columns": "; ".join(numeric_issue_cols),
                "timestamp_issue_columns": "; ".join(ts_issue_cols),
            }
        )
    pd.DataFrame(rows).to_csv(output_path, index=False)


def _write_column_profile_csv(datasets: tuple[DatasetProfile, ...], output_path: Path) -> None:
    rows = []
    for ds in datasets:
        for cp in ds.column_profiles:
            rows.append(
                {
                    "dataset_name": cp.dataset_name,
                    "file_name": cp.file_name,
                    "column_name": cp.column_name,
                    "ordinal_position": cp.ordinal_position,
                    "inferred_type": cp.inferred_type,
                    "row_count": cp.row_count,
                    "non_null_count": cp.non_null_count,
                    "null_count": cp.null_count,
                    "null_pct": cp.null_pct,
                    "distinct_count": cp.distinct_count,
                    "duplicate_non_null_count": cp.duplicate_non_null_count,
                    "uniqueness_pct": cp.uniqueness_pct,
                    "is_candidate_unique_key": cp.is_candidate_unique_key,
                    "top_value": cp.top_value,
                    "top_value_pct": cp.top_value_pct,
                    "leading_zero_count": cp.leading_zero_count,
                    "whitespace_issue_count": cp.whitespace_issue_count,
                    "newline_in_cell_count": cp.newline_in_cell_count,
                    "replacement_char_count": cp.replacement_char_count,
                    "non_ascii_cell_count": cp.non_ascii_cell_count,
                    "case_variant_count": cp.case_variant_count,
                    "min_value": cp.min_value,
                    "max_value": cp.max_value,
                    "mean_value": cp.mean_value,
                    "std_value": cp.std_value,
                    "negative_count": cp.negative_count,
                    "zero_count": cp.zero_count,
                    "outlier_count": cp.outlier_count,
                    "non_numeric_invalid_count": cp.non_numeric_invalid_count,
                    "timestamp_valid_count": cp.timestamp_valid_count,
                    "timestamp_invalid_count": cp.timestamp_invalid_count,
                    "future_timestamp_count": cp.future_timestamp_count,
                    "pre_1970_timestamp_count": cp.pre_1970_timestamp_count,
                    "mixed_timestamp_formats": cp.mixed_timestamp_formats,
                    "sample_values": cp.sample_values,
                    "quality_flags": "; ".join(cp.quality_flags),
                }
            )
    pd.DataFrame(rows).to_csv(output_path, index=False)


def _write_relationship_candidates_csv(
    relationships: tuple[RelationshipCandidateRow, ...], output_path: Path
) -> None:
    rows = [
        {
            "relationship_type": r.relationship_type,
            "validation_status": r.validation_status,
            "cardinality_observed": r.cardinality_observed,
            "source_dataset": r.source_dataset,
            "source_column": r.source_column,
            "target_dataset": r.target_dataset,
            "target_column": r.target_column,
            "match_basis": r.match_basis,
            "source_distinct_count": r.source_distinct_count,
            "matched_distinct_count": r.matched_distinct_count,
            "match_pct": r.match_pct,
            "source_non_null_rows": r.source_non_null_rows,
            "orphan_distinct_count": r.orphan_distinct_count,
            "orphan_row_count": r.orphan_row_count,
            "orphan_row_pct": r.orphan_row_pct,
        }
        for r in relationships
    ]
    pd.DataFrame(rows).to_csv(output_path, index=False)


def _render_data_quality_report(result: ProfilingResult) -> str:
    total_rows = sum(ds.row_count for ds in result.datasets)
    total_cols = sum(ds.column_count for ds in result.datasets)
    total_dups = sum(ds.exact_duplicate_rows for ds in result.datasets)
    total_missing = sum(ds.total_missing_cells for ds in result.datasets)

    lines = [
        "# RetailPulse Phase 1A — Automated Data Quality Report",
        "",
        "## 1. Executive Summary",
        "",
        f"- **Generated (UTC):** {result.generated_at_utc}",
        f"- **Source Directory:** `{result.source_dir.as_posix()}` (recursive discovery)",
        f"- **Chunk Size:** {result.chunksize:,} rows",
        f"- **CSV Files Inspected:** {len(result.datasets)}",
        f"- **Total Records Observed:** {total_rows:,}",
        f"- **Total Columns Observed:** {total_cols:,}",
        f"- **Total Missing Cells Observed:** {total_missing:,}",
        f"- **Total Exact Duplicate Rows Observed:** {total_dups:,}",
        f"- **Candidate Relationship Links Discovered:** {len(result.candidate_foreign_keys)}",
        "",
        "> **Methodological Note:** All figures below are derived strictly from read-only inspection "
        "of the source CSV files. Relationship candidates and provisional column descriptions are "
        "analytical hypotheses requiring confirmation before Phase 2 PostgreSQL modeling.",
        "",
        "## 2. Dataset Inventory",
        "",
        "| Dataset | Path | Size (Bytes) | Encoding | Rows | Columns | Exact Duplicates | Missing % | Candidate Unique Keys |",
        "|---|---|---:|---|---:|---:|---:|---:|---|",
    ]
    for ds in result.datasets:
        keys = ", ".join(ds.candidate_unique_keys) or (
            ", ".join(ds.composite_candidate_keys) + " (composite)"
            if ds.composite_candidate_keys
            else "None detected"
        )
        lines.append(
            f"| `{ds.file_name}` | `{ds.file_path}` | {ds.file_size_bytes:,} | "
            f"`{ds.detected_encoding}` | {ds.row_count:,} | {ds.column_count} | "
            f"{ds.exact_duplicate_rows:,} ({ds.exact_duplicate_pct:.2f}%) | "
            f"{ds.overall_missing_pct:.2f}% | {keys} |"
        )

    lines.extend(["", "## 3. Missing-Value Analysis", ""])
    missing_cols = [
        cp
        for ds in result.datasets
        for cp in ds.column_profiles
        if cp.null_count > 0
    ]
    if missing_cols:
        lines.extend(
            [
                "| Dataset | Column | Null Count | Null % | Non-Null Count | Inferred Type |",
                "|---|---|---:|---:|---:|---|",
            ]
        )
        for cp in sorted(missing_cols, key=lambda c: (-c.null_pct, c.dataset_name, c.column_name)):
            lines.append(
                f"| `{cp.dataset_name}` | `{cp.column_name}` | {cp.null_count:,} | "
                f"{cp.null_pct:.2f}% | {cp.non_null_count:,} | `{cp.inferred_type}` |"
            )
    else:
        lines.append("No missing values observed across any inspected CSV column.")

    lines.extend(["", "## 4. Duplicate & Identifier Uniqueness Analysis", ""])
    lines.append(
        "- **Full-row duplicate detection method:** Exact full-row 64-bit hash comparison across "
        "all chunks (`exact_full_row_hash_64bit`)."
    )
    lines.append("")
    dup_id_cols = [
        cp
        for ds in result.datasets
        for cp in ds.column_profiles
        if _is_identifier_name(cp.column_name) and cp.duplicate_non_null_count > 0
    ]
    if dup_id_cols:
        lines.extend(
            [
                "### Identifier-Like Columns with Repeated Values",
                "",
                "| Dataset | Column | Non-Null Rows | Distinct Values | Duplicate Non-Nulls | Uniqueness % | Top Value (%) |",
                "|---|---|---:|---:|---:|---:|---|",
            ]
        )
        for cp in sorted(dup_id_cols, key=lambda c: (-c.duplicate_non_null_count, c.dataset_name)):
            top_disp = f"`{cp.top_value}` ({cp.top_value_pct:.2f}%)" if cp.top_value_pct is not None else "N/A (>50k distinct)"
            lines.append(
                f"| `{cp.dataset_name}` | `{cp.column_name}` | {cp.non_null_count:,} | "
                f"{cp.distinct_count:,} | {cp.duplicate_non_null_count:,} | {cp.uniqueness_pct:.2f}% | {top_disp} |"
            )
    else:
        lines.append("No identifier-like columns exhibited duplicate non-null values.")

    lines.extend(["", "## 5. Key & Relationship Findings (Candidates vs Hypotheses)", ""])
    if result.candidate_foreign_keys:
        lines.extend(
            [
                "Relationships targeting a validated unique key are marked `CANDIDATE`; shared "
                "non-unique columns (e.g. many-to-many reference codes) are marked `HYPOTHESIS` "
                "and cannot serve directly as SQL `FOREIGN KEY` constraints without deduplication.",
                "",
                "| Type | Status | Cardinality | Child (`table.col`) | Target (`table.col`) | Overlap % | Orphan Distinct | Orphan Rows |",
                "|---|---|---|---|---|---:|---:|---:|",
            ]
        )
        for fk in result.candidate_foreign_keys:
            lines.append(
                f"| `{fk.relationship_type}` | {fk.validation_status} | `{fk.cardinality_observed}` | "
                f"`{fk.child_dataset}.{fk.child_column}` | `{fk.parent_dataset}.{fk.parent_column}` | "
                f"{fk.distinct_overlap_pct:.2f}% ({fk.matched_distinct_count:,}/{fk.child_distinct_count:,}) | "
                f"{fk.orphan_distinct_count:,} | {fk.orphan_row_count:,} ({fk.orphan_row_pct:.2f}%) |"
            )
    else:
        lines.append("No candidate relationships met heuristic name/overlap thresholds.")

    lines.extend(["", "## 6. Date, Timestamp & Chronological Sequence Analysis", ""])
    ts_cols = [
        cp
        for ds in result.datasets
        for cp in ds.column_profiles
        if cp.inferred_type in ("timestamp", "timestamp_with_invalid_values")
    ]
    if ts_cols:
        lines.extend(
            [
                "Source timestamps are evaluated as-is without inventing local timezone offsets.",
                "",
                "| Dataset | Column | Valid | Invalid | Missing | Future | Pre-1970 | Mixed Formats | Observed Min .. Max |",
                "|---|---|---:|---:|---:|---:|---:|---|---|",
            ]
        )
        for cp in ts_cols:
            lines.append(
                f"| `{cp.dataset_name}` | `{cp.column_name}` | {cp.timestamp_valid_count:,} | "
                f"{cp.timestamp_invalid_count:,} | {cp.null_count:,} | {cp.future_timestamp_count:,} | "
                f"{cp.pre_1970_timestamp_count:,} | {cp.mixed_timestamp_formats} | "
                f"{cp.min_value} .. {cp.max_value} |"
            )
    else:
        lines.append("No timestamp columns detected.")

    chron_issues = [iss for ds in result.datasets for iss in ds.chronological_issues]
    if chron_issues:
        lines.extend(
            [
                "",
                "### Chronological Sequence Inversions",
                "",
                "| Dataset | Expected Earlier Column | Expected Later Column | Both Valid Rows | Inversions (`earlier > later`) | Inversion % |",
                "|---|---|---|---:|---:|---:|",
            ]
        )
        for iss in chron_issues:
            lines.append(
                f"| `{iss.dataset_name}` | `{iss.earlier_column}` | `{iss.later_column}` | "
                f"{iss.both_valid_count:,} | {iss.inversion_count:,} | {iss.inversion_pct:.4f}% |"
            )

    lines.extend(["", "## 7. Numeric, Text & Encoding Quality Findings", ""])
    num_anomaly_cols = [
        cp
        for ds in result.datasets
        for cp in ds.column_profiles
        if any(
            f in cp.quality_flags
            for f in (
                "NEGATIVE_VALUES",
                "NON_FINITE_NUMERIC",
                "INVALID_NUMERIC_VALUES",
                "NUMERIC_OUTLIERS",
                "LEADING_ZEROS",
            )
        )
    ]
    if num_anomaly_cols:
        lines.extend(
            [
                "### Numeric Range, Outlier & Code Formatting Observations",
                "",
                "> Note: IQR outliers and zero/negative values may reflect valid business events "
                "(e.g., high-value orders, free items, or negative latitudes/longitudes) rather than errors.",
                "",
                "| Dataset | Column | Type | Min .. Max | Mean | Negatives | Zeros | IQR Outliers | Invalid | Leading Zeros |",
                "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cp in num_anomaly_cols:
            mean_disp = f"{cp.mean_value:,.4f}" if cp.mean_value is not None else "—"
            lines.append(
                f"| `{cp.dataset_name}` | `{cp.column_name}` | `{cp.inferred_type}` | "
                f"{cp.min_value} .. {cp.max_value} | {mean_disp} | {cp.negative_count:,} | "
                f"{cp.zero_count:,} | {cp.outlier_count:,} | {cp.non_numeric_invalid_count:,} | "
                f"{cp.leading_zero_count:,} |"
            )

    text_anomaly_cols = [
        cp
        for ds in result.datasets
        for cp in ds.column_profiles
        if cp.whitespace_issue_count > 0
        or cp.newline_in_cell_count > 0
        or cp.replacement_char_count > 0
        or cp.case_variant_count > 0
    ]
    if text_anomaly_cols:
        lines.extend(
            [
                "",
                "### Text & Encoding Observations",
                "",
                "| Dataset | Column | Whitespace Padding | Embedded Newlines | Replacement Chars | Case Variants | Non-ASCII Cells |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
        )
        for cp in text_anomaly_cols:
            lines.append(
                f"| `{cp.dataset_name}` | `{cp.column_name}` | {cp.whitespace_issue_count:,} | "
                f"{cp.newline_in_cell_count:,} | {cp.replacement_char_count:,} | "
                f"{cp.case_variant_count:,} | {cp.non_ascii_cell_count:,} |"
            )

    lines.extend(
        [
            "",
            "## 8. Important Limitations & Recommended Next Steps",
            "",
            "### Limitations",
            "- Distinct value tracking uses deterministic 64-bit hashes per run (`hash_pandas_object`); hash collisions are negligible at this scale but theoretically non-zero.",
            "- Top-value and case-variation tracking are bounded to columns with <= 50,000 / <= 500 distinct values respectively to preserve streaming memory efficiency.",
            "- Relationship discovery is heuristic (column-name similarity + value overlap) and requires domain review before enforcing SQL foreign keys.",
            "- Naive timestamps do not carry an explicit UTC offset; source timezone semantics are not assumed.",
            "",
            "### Recommended Next Steps (Phase 1B / Phase 2)",
            "1. Review `reports/relationship_candidates.csv` to confirm true PK/FK constraints vs non-unique reference tables (such as geolocation zip prefixes).",
            "2. Decide handling rules for orphan rows, null business attributes, chronological sequence inversions, and leading-zero codes (store as `TEXT`, not `INTEGER`).",
            "3. Design the `raw` staging DDL (lossless string/typed ingestion) and `core` 3NF relational schema with explicit grain separation.",
            "",
        ]
    )
    return "\n".join(lines)


def _render_data_dictionary(result: ProfilingResult) -> str:
    lines = [
        "# RetailPulse Phase 1A — Observed Data Dictionary",
        "",
        f"- **Generated (UTC):** {result.generated_at_utc}",
        f"- **Source Directory:** `{result.source_dir.as_posix()}`",
        "- **Method:** Automated schema-agnostic inspection of raw CSV files. Provisional descriptions require human confirmation.",
        "",
    ]

    fk_by_col: dict[tuple[str, str], list[CandidateForeignKey]] = {}
    for fk in result.candidate_foreign_keys:
        fk_by_col.setdefault((fk.child_dataset, fk.child_column), []).append(fk)

    for ds in result.datasets:
        single_keys = ", ".join(f"`{k}`" for k in ds.candidate_unique_keys) or "None"
        comp_keys = ", ".join(f"`{k}`" for k in ds.composite_candidate_keys) or "None"
        lines.extend(
            [
                f"## `{ds.file_name}` (`{ds.dataset_name}`)",
                "",
                f"- **Relative Path:** `{ds.file_path}`",
                f"- **Rows:** {ds.row_count:,} | **Columns:** {ds.column_count} | **Size:** {ds.file_size_bytes:,} bytes | **Encoding:** `{ds.detected_encoding}`",
                f"- **Exact Duplicate Rows:** {ds.exact_duplicate_rows:,} ({ds.exact_duplicate_pct:.2f}%)",
                f"- **Candidate Single-Column Unique Keys:** {single_keys}",
                f"- **Candidate Composite Keys:** {comp_keys}",
                "",
                "| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |",
                "|---:|---|---|---:|---:|---|---|---|",
            ]
        )
        for cp in ds.column_profiles:
            if cp.is_candidate_unique_key:
                key_cls = "Candidate PK"
            elif (ds.dataset_name, cp.column_name) in fk_by_col:
                targets = ", ".join(
                    f"{fk.parent_dataset}.{fk.parent_column} ({fk.cardinality_observed})"
                    for fk in fk_by_col[(ds.dataset_name, cp.column_name)]
                )
                key_cls = f"Candidate FK -> {targets}"
            elif "BROKEN_UNIQUE_KEY_CANDIDATE" in cp.quality_flags:
                key_cls = "Broken Key Candidate"
            elif _is_identifier_name(cp.column_name):
                key_cls = "Non-Unique Identifier"
            else:
                key_cls = "Attribute / Measure"

            examples = cp.sample_values.replace("|", "\\|") if cp.sample_values else "—"
            desc = cp.provisional_description.replace("|", "\\|")
            lines.append(
                f"| {cp.ordinal_position} | `{cp.column_name}` | `{cp.inferred_type}` | "
                f"{cp.null_pct:.2f}% | {cp.distinct_count:,} | {key_cls} | "
                f"{examples} | {desc} |"
            )
        lines.append("")

    return "\n".join(lines)


def profile_directory(
    raw_dir: Path = DATA_RAW_DIR,
    *,
    reports_dir: Path = REPORTS_DIR,
    docs_dir: Path = DOCS_DIR,
    project_root: Path = PROJECT_ROOT,
    chunksize: int = DEFAULT_CHUNKSIZE,
    reference_now_utc: pd.Timestamp | None = None,
) -> ProfilingResult:
    """Recursively inspect CSVs in ``raw_dir`` and write all five Phase 1A deliverables."""
    csv_files = discover_csv_files(raw_dir)
    logger.info("Discovered %d CSV file(s) in %s", len(csv_files), raw_dir)

    stem_counts = Counter(p.stem for p in csv_files)
    datasets: list[DatasetProfile] = []
    hashes_by_dataset: dict[str, dict[str, set[int]]] = {}
    source_paths: dict[str, Path] = {}

    for csv_path in csv_files:
        ds_name = (
            csv_path.stem
            if stem_counts[csv_path.stem] == 1
            else csv_path.relative_to(raw_dir).with_suffix("").as_posix()
        )
        ds_profile, col_hashes = profile_csv_file(
            csv_path,
            dataset_name=ds_name,
            project_root=project_root,
            chunksize=chunksize,
            reference_now_utc=reference_now_utc,
        )
        datasets.append(ds_profile)
        hashes_by_dataset[ds_profile.dataset_name] = col_hashes
        source_paths[ds_profile.dataset_name] = csv_path

    candidate_fks = suggest_candidate_foreign_keys(
        datasets,
        hashes_by_dataset,
        source_paths,
        chunksize=chunksize,
    )
    rel_candidates = _build_relationship_candidates(tuple(datasets), candidate_fks)

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reports_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    inventory_path = reports_dir / "data_inventory.csv"
    column_profile_path = reports_dir / "column_profile.csv"
    rel_candidates_path = reports_dir / "relationship_candidates.csv"
    quality_report_path = reports_dir / "data_quality_report.md"
    data_dictionary_path = docs_dir / "data_dictionary.md"

    result = ProfilingResult(
        generated_at_utc=generated_at,
        source_dir=raw_dir,
        chunksize=chunksize,
        datasets=tuple(datasets),
        candidate_foreign_keys=candidate_fks,
        relationship_candidates=rel_candidates,
        inventory_csv_path=inventory_path,
        column_profile_csv_path=column_profile_path,
        relationship_candidates_csv_path=rel_candidates_path,
        quality_report_path=quality_report_path,
        data_dictionary_path=data_dictionary_path,
    )

    _write_inventory_csv(result.datasets, inventory_path)
    _write_column_profile_csv(result.datasets, column_profile_path)
    _write_relationship_candidates_csv(result.relationship_candidates, rel_candidates_path)
    quality_report_path.write_text(_render_data_quality_report(result), encoding="utf-8", newline="\n")
    data_dictionary_path.write_text(_render_data_dictionary(result), encoding="utf-8", newline="\n")

    logger.info("Generated all 5 profiling deliverables in %s and %s", reports_dir, docs_dir)
    return result
