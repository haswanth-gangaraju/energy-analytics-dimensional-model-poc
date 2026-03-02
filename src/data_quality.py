"""
Data Quality Testing Framework for Energy Analytics.

Inspired by dbt's built-in test primitives, this module provides a suite
of generic data-quality assertions that can be run against any table in
the star schema.  A pre-configured ``run_all_tests()`` method executes a
comprehensive test plan covering the entire dimensional model.

Test categories:
- **not_null** — required columns contain no NULL values
- **unique** — key columns have no duplicate values
- **referential_integrity** — every FK value exists in the parent table
- **accepted_values** — column values belong to a known enum set
- **row_count_positive** — table has at least one row
- **freshness** — most recent date is within an acceptable window
- **metric_bounds** — numeric column falls within expected bounds
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any


class DataQualityRunner:
    """Runs data-quality tests against the energy analytics SQLite database.

    Args:
        db_path: Filesystem path to the SQLite database.
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        """Return a new connection with row-factory enabled."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------------
    # Individual test methods
    # ------------------------------------------------------------------

    def test_not_null(self, table: str, column: str) -> dict[str, Any]:
        """Assert that *column* in *table* contains no NULL values.

        Args:
            table: Table name.
            column: Column name to check.

        Returns:
            Test result dict with keys: test, table, column, status, details.
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM {table} WHERE {column} IS NULL"
            )
            null_count = cur.fetchone()["cnt"]
        finally:
            conn.close()

        passed = null_count == 0
        return {
            "test": "not_null",
            "table": table,
            "column": column,
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"No nulls found in {table}.{column}"
                if passed
                else f"{null_count} null(s) found in {table}.{column}"
            ),
        }

    def test_unique(self, table: str, column: str) -> dict[str, Any]:
        """Assert that *column* in *table* has no duplicate values.

        Args:
            table: Table name.
            column: Column name to check.

        Returns:
            Test result dict.
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                f"""SELECT COUNT(*) - COUNT(DISTINCT {column}) AS dup_count
                    FROM {table}"""
            )
            dup_count = cur.fetchone()["dup_count"]
        finally:
            conn.close()

        passed = dup_count == 0
        return {
            "test": "unique",
            "table": table,
            "column": column,
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"All values in {table}.{column} are unique"
                if passed
                else f"{dup_count} duplicate(s) in {table}.{column}"
            ),
        }

    def test_referential_integrity(
        self,
        child_table: str,
        child_col: str,
        parent_table: str,
        parent_col: str,
    ) -> dict[str, Any]:
        """Assert every value in *child_col* exists in *parent_col*.

        Args:
            child_table: Child (referencing) table name.
            child_col: Foreign-key column in the child table.
            parent_table: Parent (referenced) table name.
            parent_col: Primary-key column in the parent table.

        Returns:
            Test result dict.
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                f"""SELECT COUNT(*) AS orphan_count
                    FROM {child_table} c
                    WHERE c.{child_col} NOT IN (
                        SELECT p.{parent_col} FROM {parent_table} p
                    )"""
            )
            orphan_count = cur.fetchone()["orphan_count"]
        finally:
            conn.close()

        passed = orphan_count == 0
        return {
            "test": "referential_integrity",
            "table": f"{child_table} -> {parent_table}",
            "column": f"{child_col} -> {parent_col}",
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"All {child_table}.{child_col} values exist in {parent_table}.{parent_col}"
                if passed
                else f"{orphan_count} orphan record(s) in {child_table}.{child_col}"
            ),
        }

    def test_accepted_values(
        self,
        table: str,
        column: str,
        values: list[str],
    ) -> dict[str, Any]:
        """Assert every value in *column* is one of the *values*.

        Args:
            table: Table name.
            column: Column name to check.
            values: List of accepted string values.

        Returns:
            Test result dict.
        """
        placeholders = ", ".join("?" for _ in values)
        conn = self._connect()
        try:
            cur = conn.execute(
                f"""SELECT DISTINCT {column} AS val
                    FROM {table}
                    WHERE {column} NOT IN ({placeholders})""",
                values,
            )
            bad_values = [row["val"] for row in cur.fetchall()]
        finally:
            conn.close()

        passed = len(bad_values) == 0
        return {
            "test": "accepted_values",
            "table": table,
            "column": column,
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"All values in {table}.{column} are within accepted set"
                if passed
                else f"Unexpected values in {table}.{column}: {bad_values}"
            ),
        }

    def test_row_count_positive(self, table: str) -> dict[str, Any]:
        """Assert that *table* has at least one row.

        Args:
            table: Table name.

        Returns:
            Test result dict.
        """
        conn = self._connect()
        try:
            cur = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}")
            row_count = cur.fetchone()["cnt"]
        finally:
            conn.close()

        passed = row_count > 0
        return {
            "test": "row_count_positive",
            "table": table,
            "column": "-",
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"{table} has {row_count} row(s)"
                if passed
                else f"{table} is empty"
            ),
        }

    def test_freshness(
        self,
        table: str,
        date_column: str,
        max_days: int,
    ) -> dict[str, Any]:
        """Assert the most recent date in *date_column* is within *max_days* of today.

        This test is adapted for the POC's static dataset: it checks that
        the latest date key is within *max_days* of 2024-12-31 (the data
        generation end date) rather than ``date.today()``, so the test
        remains meaningful with synthetic data.

        Args:
            table: Table name.
            date_column: Column containing date keys (YYYYMMDD ints) or
                ISO-format date strings.
            max_days: Maximum acceptable age in days.

        Returns:
            Test result dict.
        """
        conn = self._connect()
        try:
            cur = conn.execute(f"SELECT MAX({date_column}) AS latest FROM {table}")
            latest_raw = cur.fetchone()["latest"]
        finally:
            conn.close()

        if latest_raw is None:
            return {
                "test": "freshness",
                "table": table,
                "column": date_column,
                "status": "FAIL",
                "details": f"No data in {table}.{date_column}",
            }

        # Handle both YYYYMMDD int keys and ISO date strings
        if isinstance(latest_raw, int):
            latest_str = str(latest_raw)
            latest_date = date(
                int(latest_str[:4]), int(latest_str[4:6]), int(latest_str[6:8])
            )
        else:
            latest_date = date.fromisoformat(str(latest_raw)[:10])

        # Reference date = end of generated data (2024-12-31)
        reference_date = date(2024, 12, 31)
        age_days = (reference_date - latest_date).days

        passed = age_days <= max_days
        return {
            "test": "freshness",
            "table": table,
            "column": date_column,
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"Latest date in {table}.{date_column} is {latest_date.isoformat()} "
                f"({age_days} day(s) old, max {max_days})"
            ),
        }

    def test_metric_bounds(
        self,
        table: str,
        column: str,
        min_val: float,
        max_val: float,
    ) -> dict[str, Any]:
        """Assert all values in a numeric *column* fall within [min_val, max_val].

        Args:
            table: Table name.
            column: Numeric column to validate.
            min_val: Minimum acceptable value (inclusive).
            max_val: Maximum acceptable value (inclusive).

        Returns:
            Test result dict.
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                f"""SELECT COUNT(*) AS outlier_count
                    FROM {table}
                    WHERE {column} IS NOT NULL
                      AND ({column} < ? OR {column} > ?)""",
                (min_val, max_val),
            )
            outlier_count = cur.fetchone()["outlier_count"]
        finally:
            conn.close()

        passed = outlier_count == 0
        return {
            "test": "metric_bounds",
            "table": table,
            "column": column,
            "status": "PASS" if passed else "FAIL",
            "details": (
                f"All {table}.{column} values within [{min_val}, {max_val}]"
                if passed
                else f"{outlier_count} value(s) outside [{min_val}, {max_val}] in {table}.{column}"
            ),
        }

    # ------------------------------------------------------------------
    # Comprehensive test suite
    # ------------------------------------------------------------------

    def run_all_tests(self) -> list[dict[str, Any]]:
        """Run the full pre-defined data-quality test suite.

        This exercises every test type against the star schema and staging
        tables, providing a comprehensive health check of the data
        warehouse.

        Returns:
            List of test result dicts, each with keys: test, table,
            column, status, details.
        """
        results: list[dict[str, Any]] = []

        # --- Row count tests (every table should have data) ---
        for tbl in [
            "dim_client", "dim_date", "dim_tariff", "dim_meter",
            "fact_energy_consumption", "fact_billing",
            "stg_meter_readings", "stg_billing_events", "stg_client_accounts",
        ]:
            results.append(self.test_row_count_positive(tbl))

        # --- Not-null tests on critical columns ---
        not_null_checks = [
            ("dim_client", "client_id"),
            ("dim_client", "client_name"),
            ("dim_client", "region"),
            ("dim_date", "full_date"),
            ("dim_tariff", "tariff_id"),
            ("dim_tariff", "rate_type"),
            ("dim_meter", "meter_id"),
            ("dim_meter", "client_key"),
            ("fact_energy_consumption", "kwh_consumed"),
            ("fact_energy_consumption", "date_key"),
            ("fact_billing", "total_charge_gbp"),
            ("fact_billing", "payment_status"),
        ]
        for tbl, col in not_null_checks:
            results.append(self.test_not_null(tbl, col))

        # --- Uniqueness tests on surrogate / natural keys ---
        unique_checks = [
            ("dim_client", "client_id"),
            ("dim_date", "date_key"),
            ("dim_tariff", "tariff_id"),
            ("dim_meter", "meter_id"),
        ]
        for tbl, col in unique_checks:
            results.append(self.test_unique(tbl, col))

        # --- Referential integrity tests ---
        fk_checks = [
            ("dim_meter", "client_key", "dim_client", "client_key"),
            ("fact_energy_consumption", "date_key", "dim_date", "date_key"),
            ("fact_energy_consumption", "client_key", "dim_client", "client_key"),
            ("fact_energy_consumption", "meter_key", "dim_meter", "meter_key"),
            ("fact_energy_consumption", "tariff_key", "dim_tariff", "tariff_key"),
            ("fact_billing", "date_key", "dim_date", "date_key"),
            ("fact_billing", "client_key", "dim_client", "client_key"),
            ("fact_billing", "tariff_key", "dim_tariff", "tariff_key"),
        ]
        for child_t, child_c, parent_t, parent_c in fk_checks:
            results.append(
                self.test_referential_integrity(child_t, child_c, parent_t, parent_c)
            )

        # --- Accepted-values tests ---
        results.append(
            self.test_accepted_values(
                "dim_client", "tier", ["enterprise", "business", "residential"]
            )
        )
        results.append(
            self.test_accepted_values(
                "dim_tariff", "rate_type", ["fixed", "variable", "time_of_use"]
            )
        )
        results.append(
            self.test_accepted_values(
                "dim_meter", "meter_type", ["smart", "traditional", "prepay"]
            )
        )
        results.append(
            self.test_accepted_values(
                "fact_billing", "payment_status", ["paid", "pending", "overdue"]
            )
        )

        # --- Freshness tests ---
        results.append(
            self.test_freshness("fact_energy_consumption", "date_key", max_days=1)
        )
        results.append(
            self.test_freshness("fact_billing", "date_key", max_days=31)
        )

        # --- Metric bounds tests ---
        results.append(
            self.test_metric_bounds(
                "fact_energy_consumption", "kwh_consumed", min_val=0.0, max_val=50000.0
            )
        )
        results.append(
            self.test_metric_bounds(
                "fact_billing", "total_charge_gbp", min_val=0.0, max_val=500000.0
            )
        )
        results.append(
            self.test_metric_bounds(
                "dim_tariff", "price_per_kwh", min_val=0.01, max_val=5.0
            )
        )

        # --- Staging quality checks (intentionally may FAIL to demonstrate) ---
        results.append(
            self.test_not_null("stg_meter_readings", "kwh_reading")
        )
        results.append(
            self.test_unique("stg_meter_readings", "reading_id")
        )
        results.append(
            self.test_accepted_values(
                "stg_meter_readings", "quality_flag",
                ["valid", "missing", "suspect", "duplicate"],
            )
        )

        return results
