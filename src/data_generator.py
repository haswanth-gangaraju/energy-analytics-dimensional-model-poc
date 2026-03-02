"""
Synthetic Data Generator for Energy Analytics Dimensional Model.

Generates realistic energy-sector data that mirrors Kaluza's actual client
base (OVO Energy — UK, AGL — Australia, ENGIE — Japan) with:
- 5 clients across 3 regions
- 3 tariff types (fixed, variable, time-of-use)
- 12 months of daily consumption with seasonal patterns
- Multi-meter per client (2-4 smart/traditional/prepay meters)
- Billing records correlated with consumption
- Staging data with deliberate quality issues for testing
"""
from __future__ import annotations

import math
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Seed for reproducibility
# ---------------------------------------------------------------------------
RANDOM_SEED = 42

# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

CLIENTS: list[dict[str, Any]] = [
    {
        "client_id": "CLT-001",
        "client_name": "OVO Energy",
        "region": "UK",
        "country": "United Kingdom",
        "onboarded_date": "2022-03-15",
        "tier": "enterprise",
    },
    {
        "client_id": "CLT-002",
        "client_name": "Kaluza Home UK",
        "region": "UK",
        "country": "United Kingdom",
        "onboarded_date": "2023-01-10",
        "tier": "business",
    },
    {
        "client_id": "CLT-003",
        "client_name": "AGL Energy",
        "region": "Australia",
        "country": "Australia",
        "onboarded_date": "2023-06-01",
        "tier": "enterprise",
    },
    {
        "client_id": "CLT-004",
        "client_name": "ENGIE Japan",
        "region": "Japan",
        "country": "Japan",
        "onboarded_date": "2024-01-20",
        "tier": "enterprise",
    },
    {
        "client_id": "CLT-005",
        "client_name": "AGL Residential",
        "region": "Australia",
        "country": "Australia",
        "onboarded_date": "2024-04-05",
        "tier": "residential",
    },
]

TARIFFS: list[dict[str, Any]] = [
    {
        "tariff_id": "TAR-FIX-01",
        "tariff_name": "Fixed Saver 2024",
        "rate_type": "fixed",
        "price_per_kwh": 0.28,
        "standing_charge": 0.46,
        "valid_from": "2024-01-01",
        "valid_to": "2024-12-31",
    },
    {
        "tariff_id": "TAR-VAR-01",
        "tariff_name": "Flexible Variable",
        "rate_type": "variable",
        "price_per_kwh": 0.245,
        "standing_charge": 0.52,
        "valid_from": "2024-01-01",
        "valid_to": None,
    },
    {
        "tariff_id": "TAR-TOU-01",
        "tariff_name": "Time-of-Use Smart",
        "rate_type": "time_of_use",
        "price_per_kwh": 0.22,
        "standing_charge": 0.48,
        "valid_from": "2024-01-01",
        "valid_to": None,
    },
]

# Meter allocation per client — (count, types)
METER_ALLOCATION: dict[str, list[str]] = {
    "CLT-001": ["smart", "smart", "smart", "traditional"],
    "CLT-002": ["smart", "smart"],
    "CLT-003": ["smart", "smart", "traditional"],
    "CLT-004": ["smart", "smart", "prepay"],
    "CLT-005": ["smart", "traditional"],
}

FIRMWARE_VERSIONS = ["v3.1.0", "v3.2.1", "v4.0.0", "v4.1.2"]

# Base daily kWh per client (enterprise consumes more)
BASE_DAILY_KWH: dict[str, float] = {
    "CLT-001": 4200.0,
    "CLT-002": 1800.0,
    "CLT-003": 3500.0,
    "CLT-004": 3000.0,
    "CLT-005": 850.0,
}

# Seasonal adjustment: month -> multiplier.
# Northern hemisphere (UK, Japan): higher in winter (Dec-Feb)
# Southern hemisphere (Australia): higher in Jun-Aug (their winter)
SEASONAL_NH: dict[int, float] = {
    1: 1.35, 2: 1.30, 3: 1.15, 4: 1.00,
    5: 0.85, 6: 0.80, 7: 0.78, 8: 0.80,
    9: 0.90, 10: 1.00, 11: 1.15, 12: 1.35,
}
SEASONAL_SH: dict[int, float] = {
    1: 0.80, 2: 0.78, 3: 0.85, 4: 1.00,
    5: 1.15, 6: 1.30, 7: 1.35, 8: 1.30,
    9: 1.15, 10: 1.00, 11: 0.85, 12: 0.80,
}

# Average daily temperature by month (Celsius) — UK baseline
TEMP_NH: dict[int, float] = {
    1: 4.5, 2: 5.0, 3: 7.5, 4: 10.0,
    5: 13.5, 6: 16.5, 7: 18.5, 8: 18.0,
    9: 15.0, 10: 11.5, 11: 7.5, 12: 5.0,
}
TEMP_SH: dict[int, float] = {
    1: 26.0, 2: 26.0, 3: 24.5, 4: 21.0,
    5: 17.0, 6: 14.0, 7: 13.0, 8: 14.5,
    9: 17.0, 10: 20.0, 11: 23.0, 12: 25.5,
}

PAYMENT_STATUS_WEIGHTS = {
    "enterprise": {"paid": 0.85, "pending": 0.10, "overdue": 0.05},
    "business":   {"paid": 0.75, "pending": 0.15, "overdue": 0.10},
    "residential": {"paid": 0.65, "pending": 0.20, "overdue": 0.15},
}

# Date range for data generation — 12 months
DATA_START = date(2024, 1, 1)
DATA_END = date(2024, 12, 31)


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _date_range(start: date, end: date) -> list[date]:
    """Return a list of dates from *start* to *end* inclusive."""
    days = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(days)]


def _date_key(d: date) -> int:
    """Convert a date to an integer date key (YYYYMMDD)."""
    return int(d.strftime("%Y%m%d"))


def _day_of_week(d: date) -> str:
    """Return the English day-of-week name."""
    return d.strftime("%A")


def _is_weekend(d: date) -> int:
    """Return 1 if the date falls on Saturday or Sunday."""
    return 1 if d.weekday() >= 5 else 0


def _quarter(month: int) -> int:
    """Return the quarter number (1-4) for a given month."""
    return (month - 1) // 3 + 1


def _seasonal_factor(region: str, month: int) -> float:
    """Return the seasonal multiplier for a region and month."""
    if region == "Australia":
        return SEASONAL_SH[month]
    return SEASONAL_NH[month]


def _avg_temp(region: str, month: int) -> float:
    """Return a realistic average daily temperature for region/month."""
    if region == "Australia":
        return TEMP_SH[month]
    return TEMP_NH[month]


def _choose_payment_status(tier: str, rng: random.Random) -> str:
    """Randomly choose a payment status weighted by client tier."""
    weights = PAYMENT_STATUS_WEIGHTS[tier]
    return rng.choices(
        list(weights.keys()),
        weights=list(weights.values()),
        k=1,
    )[0]


# ---------------------------------------------------------------------------
# Generator functions
# ---------------------------------------------------------------------------

def _populate_dim_date(conn: sqlite3.Connection) -> int:
    """Populate dim_date for every day in the data range.

    Returns:
        Number of rows inserted.
    """
    rows: list[tuple[Any, ...]] = []
    for d in _date_range(DATA_START, DATA_END):
        rows.append((
            _date_key(d),
            d.isoformat(),
            _day_of_week(d),
            int(d.strftime("%W")),
            d.month,
            _quarter(d.month),
            d.year,
            _is_weekend(d),
            0,  # is_holiday — simplified, no holiday calendar
        ))
    conn.executemany(
        """INSERT OR IGNORE INTO dim_date
           (date_key, full_date, day_of_week, week_number, month, quarter, year, is_weekend, is_holiday)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    return len(rows)


def _populate_dim_client(conn: sqlite3.Connection) -> dict[str, int]:
    """Populate dim_client and return a mapping of client_id -> client_key."""
    for c in CLIENTS:
        conn.execute(
            """INSERT OR IGNORE INTO dim_client
               (client_id, client_name, region, country, onboarded_date, tier, is_active)
               VALUES (?, ?, ?, ?, ?, ?, 1)""",
            (c["client_id"], c["client_name"], c["region"], c["country"],
             c["onboarded_date"], c["tier"]),
        )
    conn.commit()

    cur = conn.execute("SELECT client_id, client_key FROM dim_client")
    return {row[0]: row[1] for row in cur.fetchall()}


def _populate_dim_tariff(conn: sqlite3.Connection) -> dict[str, int]:
    """Populate dim_tariff and return a mapping of tariff_id -> tariff_key."""
    for t in TARIFFS:
        conn.execute(
            """INSERT OR IGNORE INTO dim_tariff
               (tariff_id, tariff_name, rate_type, price_per_kwh, standing_charge, valid_from, valid_to)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (t["tariff_id"], t["tariff_name"], t["rate_type"],
             t["price_per_kwh"], t["standing_charge"], t["valid_from"], t["valid_to"]),
        )
    conn.commit()

    cur = conn.execute("SELECT tariff_id, tariff_key FROM dim_tariff")
    return {row[0]: row[1] for row in cur.fetchall()}


def _populate_dim_meter(
    conn: sqlite3.Connection,
    client_keys: dict[str, int],
    rng: random.Random,
) -> dict[str, int]:
    """Populate dim_meter and return a mapping of meter_id -> meter_key."""
    meter_counter = 0
    for client_id, meter_types in METER_ALLOCATION.items():
        ck = client_keys[client_id]
        for mtype in meter_types:
            meter_counter += 1
            meter_id = f"MTR-{meter_counter:04d}"
            install_date = (
                DATA_START - timedelta(days=rng.randint(60, 365))
            ).isoformat()
            firmware = rng.choice(FIRMWARE_VERSIONS)
            conn.execute(
                """INSERT OR IGNORE INTO dim_meter
                   (meter_id, client_key, meter_type, install_date, firmware_version, is_active)
                   VALUES (?, ?, ?, ?, ?, 1)""",
                (meter_id, ck, mtype, install_date, firmware),
            )
    conn.commit()

    cur = conn.execute("SELECT meter_id, meter_key FROM dim_meter")
    return {row[0]: row[1] for row in cur.fetchall()}


def _populate_fact_energy_consumption(
    conn: sqlite3.Connection,
    client_keys: dict[str, int],
    tariff_keys: dict[str, int],
    rng: random.Random,
) -> int:
    """Populate fact_energy_consumption with 12 months of daily data.

    Applies seasonal patterns and distributes consumption across meters.
    Returns the number of rows inserted.
    """
    # Build meter lookup: client_key -> [(meter_key, meter_id), ...]
    cur = conn.execute("SELECT meter_key, meter_id, client_key FROM dim_meter")
    meters_by_client: dict[int, list[int]] = {}
    for mk, _mid, ck in cur.fetchall():
        meters_by_client.setdefault(ck, []).append(mk)

    # Assign a tariff to each client
    tariff_ids = list(tariff_keys.keys())
    client_tariff: dict[str, str] = {}
    for i, c in enumerate(CLIENTS):
        client_tariff[c["client_id"]] = tariff_ids[i % len(tariff_ids)]

    rows: list[tuple[Any, ...]] = []
    for c in CLIENTS:
        cid = c["client_id"]
        ck = client_keys[cid]
        tk = tariff_keys[client_tariff[cid]]
        base_kwh = BASE_DAILY_KWH[cid]
        meter_keys = meters_by_client[ck]
        num_meters = len(meter_keys)

        for d in _date_range(DATA_START, DATA_END):
            dk = _date_key(d)
            seasonal = _seasonal_factor(c["region"], d.month)
            # Weekend bump — residential uses ~10% more on weekends
            weekend_factor = 1.10 if (_is_weekend(d) and c["tier"] == "residential") else 1.0
            daily_noise = rng.gauss(1.0, 0.08)  # +/- 8% random variation
            total_kwh = base_kwh * seasonal * weekend_factor * daily_noise
            total_kwh = max(total_kwh, 0.0)

            # Distribute across meters (roughly equal with noise)
            shares = [rng.random() for _ in meter_keys]
            share_total = sum(shares)
            shares = [s / share_total for s in shares]

            for idx, mk in enumerate(meter_keys):
                meter_kwh = total_kwh * shares[idx]
                # Peak / off-peak split: ~60% peak, ~40% off-peak
                peak_ratio = rng.uniform(0.55, 0.70)
                peak_kwh = meter_kwh * peak_ratio
                off_peak_kwh = meter_kwh - peak_kwh
                reading_count = rng.randint(44, 50)  # half-hourly readings ~48/day
                temp = _avg_temp(c["region"], d.month) + rng.gauss(0, 2.0)

                rows.append((
                    dk, ck, mk, tk,
                    round(meter_kwh, 2),
                    round(peak_kwh, 2),
                    round(off_peak_kwh, 2),
                    reading_count,
                    round(temp, 1),
                ))

    conn.executemany(
        """INSERT INTO fact_energy_consumption
           (date_key, client_key, meter_key, tariff_key,
            kwh_consumed, peak_kwh, off_peak_kwh, reading_count, avg_daily_temp_c)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    return len(rows)


def _populate_fact_billing(
    conn: sqlite3.Connection,
    client_keys: dict[str, int],
    tariff_keys: dict[str, int],
    rng: random.Random,
) -> int:
    """Populate fact_billing with monthly billing records derived from consumption.

    Each client gets one billing row per month, correlated with their total
    monthly consumption.  Returns the number of rows inserted.
    """
    # Assign tariffs (same mapping as consumption)
    tariff_ids = list(tariff_keys.keys())
    tariff_lookup = {t["tariff_id"]: t for t in TARIFFS}
    client_tariff: dict[str, str] = {}
    for i, c in enumerate(CLIENTS):
        client_tariff[c["client_id"]] = tariff_ids[i % len(tariff_ids)]

    rows: list[tuple[Any, ...]] = []
    for c in CLIENTS:
        cid = c["client_id"]
        ck = client_keys[cid]
        tid = client_tariff[cid]
        tk = tariff_keys[tid]
        tariff = tariff_lookup[tid]

        for month in range(1, 13):
            # Sum consumption for the month
            first_day = date(2024, month, 1)
            if month == 12:
                last_day = date(2024, 12, 31)
            else:
                last_day = date(2024, month + 1, 1) - timedelta(days=1)

            dk_start = _date_key(first_day)
            dk_end = _date_key(last_day)
            billing_dk = _date_key(last_day)  # bill date = last day of month

            cur = conn.execute(
                """SELECT COALESCE(SUM(kwh_consumed), 0)
                   FROM fact_energy_consumption
                   WHERE client_key = ? AND date_key BETWEEN ? AND ?""",
                (ck, dk_start, dk_end),
            )
            total_kwh = cur.fetchone()[0]

            days_in_month = (last_day - first_day).days + 1
            energy_charge = round(total_kwh * tariff["price_per_kwh"], 2)
            standing = round(days_in_month * tariff["standing_charge"], 2)
            total_charge = round(energy_charge + standing, 2)

            status = _choose_payment_status(c["tier"], rng)

            rows.append((
                billing_dk, ck, tk,
                energy_charge, standing, total_charge,
                round(total_kwh, 2),
                status,
            ))

    conn.executemany(
        """INSERT INTO fact_billing
           (date_key, client_key, tariff_key,
            energy_charge_gbp, standing_charge_gbp, total_charge_gbp,
            kwh_billed, payment_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    return len(rows)


def _populate_staging_meter_readings(
    conn: sqlite3.Connection,
    rng: random.Random,
) -> int:
    """Populate stg_meter_readings with raw half-hourly readings.

    Deliberately introduces quality issues:
    - ~2% null kwh_reading values
    - ~1% duplicate timestamps per meter
    - ~0.5% extreme outlier readings (10x normal)

    Returns the number of rows inserted.
    """
    cur = conn.execute("SELECT meter_id FROM dim_meter")
    meter_ids = [row[0] for row in cur.fetchall()]

    rows: list[tuple[Any, ...]] = []
    # Generate 7 days of half-hourly readings for demonstration
    start = datetime(2024, 6, 1, 0, 0, 0)

    for meter_id in meter_ids:
        for day_offset in range(7):
            for half_hour in range(48):
                ts = start + timedelta(days=day_offset, minutes=30 * half_hour)
                ts_str = ts.isoformat()

                # Normal reading: 0.5-3.0 kWh per half-hour
                reading = round(rng.uniform(0.5, 3.0), 3)
                quality = "valid"

                roll = rng.random()
                if roll < 0.02:
                    # Null reading (~2%)
                    reading = None
                    quality = "missing"
                elif roll < 0.03:
                    # Duplicate — insert same timestamp again below
                    quality = "valid"
                elif roll < 0.035:
                    # Outlier (~0.5%)
                    reading = round(reading * 10, 3)
                    quality = "suspect"

                rows.append((meter_id, ts_str, reading, quality))

                # Insert duplicate for ~1% of readings
                if 0.02 <= roll < 0.03:
                    rows.append((meter_id, ts_str, reading, "duplicate"))

    conn.executemany(
        "INSERT INTO stg_meter_readings (meter_id, timestamp, kwh_reading, quality_flag) VALUES (?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def _populate_staging_billing_events(
    conn: sqlite3.Connection,
    rng: random.Random,
) -> int:
    """Populate stg_billing_events with raw billing event data.

    Returns the number of rows inserted.
    """
    event_types = ["invoice_generated", "payment_received", "payment_failed", "credit_applied", "refund"]
    rows: list[tuple[Any, ...]] = []

    for c in CLIENTS:
        for month in range(1, 13):
            event_date = date(2024, month, 28).isoformat()
            amount = round(rng.uniform(100, 5000), 2)
            etype = rng.choice(event_types[:3])  # mostly invoices/payments
            rows.append((c["client_id"], event_date, amount, etype))

            # Sometimes a secondary event (credit/refund)
            if rng.random() < 0.15:
                rows.append((
                    c["client_id"],
                    event_date,
                    round(amount * rng.uniform(0.01, 0.1), 2),
                    rng.choice(event_types[3:]),
                ))

    conn.executemany(
        "INSERT INTO stg_billing_events (client_id, event_date, amount, event_type) VALUES (?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def _populate_staging_client_accounts(conn: sqlite3.Connection) -> int:
    """Populate stg_client_accounts with raw account data.

    Returns the number of rows inserted.
    """
    tariff_ids = [t["tariff_id"] for t in TARIFFS]
    rows: list[tuple[Any, ...]] = []
    for i, c in enumerate(CLIENTS):
        rows.append((
            c["client_name"],
            c["region"],
            c["country"],
            c["onboarded_date"],
            tariff_ids[i % len(tariff_ids)],
        ))
    conn.executemany(
        "INSERT INTO stg_client_accounts (client_name, region, country, signup_date, tariff_id) VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_all(db_path: str | Path) -> dict[str, int]:
    """Generate all synthetic data and populate every table in the schema.

    The schema must already exist (call ``schema_builder.create_schema``
    first).

    Args:
        db_path: Filesystem path to the SQLite database file.

    Returns:
        A dict mapping table names to the number of rows inserted.
    """
    rng = random.Random(RANDOM_SEED)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")

    stats: dict[str, int] = {}
    try:
        stats["dim_date"] = _populate_dim_date(conn)
        client_keys = _populate_dim_client(conn)
        stats["dim_client"] = len(client_keys)
        tariff_keys = _populate_dim_tariff(conn)
        stats["dim_tariff"] = len(tariff_keys)
        meter_keys = _populate_dim_meter(conn, client_keys, rng)
        stats["dim_meter"] = len(meter_keys)
        stats["fact_energy_consumption"] = _populate_fact_energy_consumption(
            conn, client_keys, tariff_keys, rng,
        )
        stats["fact_billing"] = _populate_fact_billing(
            conn, client_keys, tariff_keys, rng,
        )
        stats["stg_meter_readings"] = _populate_staging_meter_readings(conn, rng)
        stats["stg_billing_events"] = _populate_staging_billing_events(conn, rng)
        stats["stg_client_accounts"] = _populate_staging_client_accounts(conn)
    finally:
        conn.close()

    return stats
