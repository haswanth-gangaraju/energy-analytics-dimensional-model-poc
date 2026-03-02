"""
Star Schema Builder for Energy Analytics Dimensional Model.

Creates a multi-tenant dimensional model in SQLite with:
- 4 Dimension tables (dim_client, dim_date, dim_tariff, dim_meter)
- 2 Fact tables (fact_energy_consumption, fact_billing)
- 3 Staging tables (stg_meter_readings, stg_billing_events, stg_client_accounts)

The schema follows Kimball-style star schema design principles with proper
surrogate keys, foreign key relationships, and performance indexes.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path


# ---------------------------------------------------------------------------
# Dimension table DDL
# ---------------------------------------------------------------------------

DIM_CLIENT = """
CREATE TABLE IF NOT EXISTS dim_client (
    client_key   INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id    TEXT    NOT NULL UNIQUE,
    client_name  TEXT    NOT NULL,
    region       TEXT    NOT NULL,
    country      TEXT    NOT NULL,
    onboarded_date TEXT  NOT NULL,
    tier         TEXT    NOT NULL CHECK (tier IN ('enterprise', 'business', 'residential')),
    is_active    INTEGER NOT NULL DEFAULT 1
);
"""

DIM_DATE = """
CREATE TABLE IF NOT EXISTS dim_date (
    date_key    INTEGER PRIMARY KEY,
    full_date   TEXT    NOT NULL UNIQUE,
    day_of_week TEXT    NOT NULL,
    week_number INTEGER NOT NULL,
    month       INTEGER NOT NULL,
    quarter     INTEGER NOT NULL,
    year        INTEGER NOT NULL,
    is_weekend  INTEGER NOT NULL DEFAULT 0,
    is_holiday  INTEGER NOT NULL DEFAULT 0
);
"""

DIM_TARIFF = """
CREATE TABLE IF NOT EXISTS dim_tariff (
    tariff_key     INTEGER PRIMARY KEY AUTOINCREMENT,
    tariff_id      TEXT    NOT NULL UNIQUE,
    tariff_name    TEXT    NOT NULL,
    rate_type      TEXT    NOT NULL CHECK (rate_type IN ('fixed', 'variable', 'time_of_use')),
    price_per_kwh  REAL   NOT NULL,
    standing_charge REAL  NOT NULL,
    valid_from     TEXT   NOT NULL,
    valid_to       TEXT
);
"""

DIM_METER = """
CREATE TABLE IF NOT EXISTS dim_meter (
    meter_key        INTEGER PRIMARY KEY AUTOINCREMENT,
    meter_id         TEXT    NOT NULL UNIQUE,
    client_key       INTEGER NOT NULL,
    meter_type       TEXT    NOT NULL CHECK (meter_type IN ('smart', 'traditional', 'prepay')),
    install_date     TEXT    NOT NULL,
    firmware_version TEXT    NOT NULL,
    is_active        INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (client_key) REFERENCES dim_client (client_key)
);
"""

# ---------------------------------------------------------------------------
# Fact table DDL
# ---------------------------------------------------------------------------

FACT_ENERGY_CONSUMPTION = """
CREATE TABLE IF NOT EXISTS fact_energy_consumption (
    consumption_key INTEGER PRIMARY KEY AUTOINCREMENT,
    date_key        INTEGER NOT NULL,
    client_key      INTEGER NOT NULL,
    meter_key       INTEGER NOT NULL,
    tariff_key      INTEGER NOT NULL,
    kwh_consumed    REAL    NOT NULL,
    peak_kwh        REAL    NOT NULL,
    off_peak_kwh    REAL    NOT NULL,
    reading_count   INTEGER NOT NULL,
    avg_daily_temp_c REAL,
    FOREIGN KEY (date_key)   REFERENCES dim_date   (date_key),
    FOREIGN KEY (client_key) REFERENCES dim_client  (client_key),
    FOREIGN KEY (meter_key)  REFERENCES dim_meter   (meter_key),
    FOREIGN KEY (tariff_key) REFERENCES dim_tariff  (tariff_key)
);
"""

FACT_BILLING = """
CREATE TABLE IF NOT EXISTS fact_billing (
    billing_key         INTEGER PRIMARY KEY AUTOINCREMENT,
    date_key            INTEGER NOT NULL,
    client_key          INTEGER NOT NULL,
    tariff_key          INTEGER NOT NULL,
    energy_charge_gbp   REAL    NOT NULL,
    standing_charge_gbp REAL    NOT NULL,
    total_charge_gbp    REAL    NOT NULL,
    kwh_billed          REAL    NOT NULL,
    payment_status      TEXT    NOT NULL CHECK (payment_status IN ('paid', 'pending', 'overdue')),
    FOREIGN KEY (date_key)   REFERENCES dim_date   (date_key),
    FOREIGN KEY (client_key) REFERENCES dim_client  (client_key),
    FOREIGN KEY (tariff_key) REFERENCES dim_tariff  (tariff_key)
);
"""

# ---------------------------------------------------------------------------
# Staging table DDL
# ---------------------------------------------------------------------------

STG_METER_READINGS = """
CREATE TABLE IF NOT EXISTS stg_meter_readings (
    reading_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    meter_id     TEXT,
    timestamp    TEXT,
    kwh_reading  REAL,
    quality_flag TEXT
);
"""

STG_BILLING_EVENTS = """
CREATE TABLE IF NOT EXISTS stg_billing_events (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id  TEXT,
    event_date TEXT,
    amount     REAL,
    event_type TEXT
);
"""

STG_CLIENT_ACCOUNTS = """
CREATE TABLE IF NOT EXISTS stg_client_accounts (
    account_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    client_name TEXT,
    region      TEXT,
    country     TEXT,
    signup_date TEXT,
    tariff_id   TEXT
);
"""

# ---------------------------------------------------------------------------
# Performance indexes
# ---------------------------------------------------------------------------

INDEXES = [
    # Fact table indexes — speed up joins and aggregations
    "CREATE INDEX IF NOT EXISTS idx_fact_consumption_date    ON fact_energy_consumption (date_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_consumption_client  ON fact_energy_consumption (client_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_consumption_meter   ON fact_energy_consumption (meter_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_consumption_tariff  ON fact_energy_consumption (tariff_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_billing_date        ON fact_billing (date_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_billing_client      ON fact_billing (client_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_billing_tariff      ON fact_billing (tariff_key);",
    "CREATE INDEX IF NOT EXISTS idx_fact_billing_status      ON fact_billing (payment_status);",
    # Dimension indexes — support lookups
    "CREATE INDEX IF NOT EXISTS idx_dim_date_year_quarter    ON dim_date (year, quarter);",
    "CREATE INDEX IF NOT EXISTS idx_dim_date_month           ON dim_date (year, month);",
    "CREATE INDEX IF NOT EXISTS idx_dim_meter_client         ON dim_meter (client_key);",
    "CREATE INDEX IF NOT EXISTS idx_dim_tariff_rate_type     ON dim_tariff (rate_type);",
    "CREATE INDEX IF NOT EXISTS idx_dim_client_region        ON dim_client (region);",
    # Staging indexes — speed up transformation lookups
    "CREATE INDEX IF NOT EXISTS idx_stg_readings_meter       ON stg_meter_readings (meter_id);",
    "CREATE INDEX IF NOT EXISTS idx_stg_readings_ts          ON stg_meter_readings (timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_stg_billing_client       ON stg_billing_events (client_id);",
    "CREATE INDEX IF NOT EXISTS idx_stg_accounts_tariff      ON stg_client_accounts (tariff_id);",
]

# Ordered list of all DDL statements
ALL_TABLES = [
    DIM_CLIENT,
    DIM_DATE,
    DIM_TARIFF,
    DIM_METER,
    FACT_ENERGY_CONSUMPTION,
    FACT_BILLING,
    STG_METER_READINGS,
    STG_BILLING_EVENTS,
    STG_CLIENT_ACCOUNTS,
]

# Table names in dependency-safe drop order (children first)
DROP_ORDER = [
    "fact_energy_consumption",
    "fact_billing",
    "dim_meter",
    "stg_meter_readings",
    "stg_billing_events",
    "stg_client_accounts",
    "dim_tariff",
    "dim_date",
    "dim_client",
]


def create_schema(db_path: str | Path) -> None:
    """Create the full star schema in the SQLite database at *db_path*.

    This creates all dimension tables, fact tables, staging tables and
    performance indexes.  Tables are created with IF NOT EXISTS so the
    function is idempotent.

    Args:
        db_path: Filesystem path to the SQLite database file.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        cur = conn.cursor()

        # Create tables
        for ddl in ALL_TABLES:
            cur.executescript(ddl)

        # Create indexes
        for idx_sql in INDEXES:
            cur.execute(idx_sql)

        conn.commit()
    finally:
        conn.close()


def drop_schema(db_path: str | Path) -> None:
    """Drop all tables from the SQLite database at *db_path*.

    Tables are dropped in reverse-dependency order so foreign key
    constraints are not violated.

    Args:
        db_path: Filesystem path to the SQLite database file.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        return

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        for table in DROP_ORDER:
            cur.execute(f"DROP TABLE IF EXISTS {table};")
        conn.commit()
    finally:
        conn.close()
