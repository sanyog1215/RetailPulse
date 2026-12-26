# RetailPulse

**RetailPulse** is an E-commerce Business Performance and Customer Intelligence Platform built on the Brazilian Olist E-Commerce Public Dataset using **Python 3.12**, **Pandas**, **NumPy**, **PostgreSQL 17**, **Advanced SQL**, **Jupyter Notebook**, **Power BI**, and **`pytest`**.

> *Note:* Streamlit is intentionally deferred until a clear interactive Python use case beyond Jupyter and Power BI is established.

---

## Architecture Overview

PostgreSQL 17 (`retailpulse` database) serves as the central analytical and relational engine across three separated schemas:

1. **`raw`** — Source-fidelity staging tables with ingestion metadata.
2. **`core`** — Normalized 3NF relational tables with explicit primary/foreign keys, `CHECK` constraints, and indexes.
3. **`analytics`** — Consumption-ready star-schema views and analytical marts with explicitly defined fact grains.

### Analytical & Data Governance Principles

- **Explicit Fact-Table Grain:** Facts are separated at their true business grain (`fact_orders`, `fact_order_items`, `fact_order_payments`, `fact_order_reviews`) to prevent *N × M* join inflation across items and payments.
- **Financial Metric Separation:** `merchandise_value` (item price), `freight_value` (shipping), `GMV`, and `payment_value` (tendered amount) are modeled as distinct measures. Differences between item-level totals and payment totals are **audited and explained** (e.g., vouchers, rounding, partial payments, cancellations) rather than automatically treated as data errors.
- **Timezone Policy:** Source timestamps are not assigned an invented timezone; `core` preserves raw timestamp precision without unsupported UTC/offset assumptions unless verified in Phase 1.
- **Defensible Review-to-Seller Attribution:** Reviews in Olist are recorded at the order level while orders can include multiple sellers. Order-level reviews are never blindly attributed to individual sellers on multi-seller orders; multi-seller exposure is flagged explicitly alongside objective seller operational SLA metrics.

---

## Database Ownership & Privilege Boundaries

RetailPulse uses a dedicated non-superuser PostgreSQL role (`retailpulse_user`) for all application, ETL, notebook, testing, and BI queries:

| Scope | Permission / Boundary |
|---|---|
| **Cluster Role** | `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOREPLICATION`, `NOBYPASSRLS` |
| **Database** | Owns `retailpulse` only (`REVOKE ALL ON DATABASE retailpulse FROM PUBLIC`); no privileges on `postgres` or other databases |
| **Schemas** | Owns `raw`, `core`, and `analytics` inside `retailpulse`; `PUBLIC` `CREATE` on `public` schema is revoked |
| **Cluster Provisioning** | `CREATE DATABASE` runs outside transactional migrations (`autocommit`) via [`scripts/provision_postgres.py`](scripts/provision_postgres.py) or [`sql/00_init_db_and_role.sql`](sql/00_init_db_and_role.sql) |

Administrator credentials are **never** stored in source code, `.env`, prompts, or repository logs.

---

## Phase 0 Setup

1. Create and activate the Python `3.12.10` virtual environment and install pinned dependencies:
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. Provision PostgreSQL interactively (prompts for admin credentials in memory only, provisions `retailpulse_user` + `retailpulse` + schemas, and writes `.env` for `retailpulse_user`):
   ```powershell
   .\.venv\Scripts\python.exe scripts\provision_postgres.py
   ```
3. Run the Phase 0 validation gate:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
