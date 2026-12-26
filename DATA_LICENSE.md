# RetailPulse — Data Attribution & Licensing Notice

## 1. Source Dataset Attribution

RetailPulse is built on the **Brazilian E-Commerce Public Dataset by Olist**, published publicly by **Olist** on **Kaggle**:

- **Dataset Author / Publisher:** Olist (<https://olist.com>)
- **Original Source:** Kaggle — *Brazilian E-Commerce Public Dataset by Olist* (<https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce>)
- **Dataset License:** **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (`CC BY-NC-SA 4.0`)** (<https://creativecommons.org/licenses/by-nc-sa/4.0/>)

Raw source CSV files (`data/raw/*.csv` and `data/raw/archive.zip`) are kept locally for pipeline execution and are **excluded from this Git repository** via [`.gitignore`](.gitignore). Users reproducing the pipeline must obtain the dataset directly from the official Olist / Kaggle distribution in compliance with `CC BY-NC-SA 4.0`.

---

## 2. Dataset-Derived Artifacts (`CC BY-NC-SA 4.0`)

Under **CC BY-NC-SA 4.0**, artifacts that incorporate, import, aggregate, or directly reflect the Olist dataset carry Olist attribution, **Non-Commercial (`NC`)**, and **ShareAlike (`SA`)** obligations:

1. **Power BI Workbook ([`bi/RetailPulse.pbix`](bi/RetailPulse.pbix)):**
   - Uses **Import mode**, embedding a compressed VertiPaq in-memory model (`DataModel`) populated from the `11` PostgreSQL `analytics.*` views derived from Olist transactional data.
   - Distribution or reuse of [`bi/RetailPulse.pbix`](bi/RetailPulse.pbix) constitutes distribution of dataset-derived information and remains subject to `CC BY-NC-SA 4.0`.
2. **Dashboard Screenshots ([`bi/screenshots/`](bi/screenshots/)):**
   - `page1_executive_overview.png` through `page4_delivery_logistics.png` render aggregated metrics, seller/product/category rankings, and order/delivery figures derived from the imported dataset.
3. **Profiling, ETL, and Analytical Outputs ([`reports/`](reports/), dataset-specific metadata in [`docs/data_dictionary.md`](docs/data_dictionary.md)):**
   - `reports/data_inventory.csv`, `reports/column_profile.csv`, `reports/relationship_candidates.csv`, `reports/data_quality_report.md`, `reports/etl_run_report.md`, `reports/phase3_analytics_report.md`, and `reports/phase4_bi_validation_report.md` report statistics, sample values, identifiers, and measurements observed in the Olist dataset.

---

## 3. Independently Authored Project Code & Specifications

The following components in this repository were **independently engineered** for RetailPulse and do **not** redistribute Olist source records:

- **Python Modules, CLI Scripts & Tests:** [`src/retailpulse/`](src/retailpulse/), [`scripts/`](scripts/), [`tests/`](tests/), [`pyproject.toml`](pyproject.toml), [`requirements.txt`](requirements.txt)
- **PostgreSQL Schema DDL, ETL SQL & Analytical Views:** [`sql/`](sql/) (`00_init_db_and_role.sql` through `04_create_analytics_views.sql`)
- **Configuration Templates & Architecture Specifications:** [`.env.example`](.env.example), [`.gitignore`](.gitignore), [`docs/database_design.md`](docs/database_design.md), [`docs/er_diagram.mmd`](docs/er_diagram.mmd), [`docs/data_relationships.md`](docs/data_relationships.md), [`docs/business_rules.md`](docs/business_rules.md), [`docs/analytics_metric_dictionary.md`](docs/analytics_metric_dictionary.md), [`docs/powerbi_setup_and_connection.md`](docs/powerbi_setup_and_connection.md), [`docs/dashboard_specification.md`](docs/dashboard_specification.md), [`docs/bi_kpi_mapping.md`](docs/bi_kpi_mapping.md)

*(Any brief numeric examples or observed row counts cited in architecture/BI docs reflect empirical benchmark verification of the SQL/DAX logic against the public Olist dataset under the attribution terms above.)*
