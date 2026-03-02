"""
Tests for the Data Quality Runner.

Validates the dbt-inspired data quality checks: test_not_null, test_unique,
test_referential_integrity, test_accepted_values, test_metric_bounds, and
the aggregate run_all_tests method.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from src.schema_builder import create_schema
from src.data_quality import DataQualityRunner


class TestNotNullCheck(unittest.TestCase):
    """Test the not_null data quality check."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)
        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_not_null_passes_on_valid_data(self) -> None:
        """test_not_null should return PASS when no NULLs exist in the column."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C1', 'Client One', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_not_null("dim_client", "client_id")
        self.assertEqual(result["status"], "PASS")

    def test_not_null_fails_on_null_values(self) -> None:
        """test_not_null should return FAIL when NULLs exist in the column."""
        conn = sqlite3.connect(self.db_path)
        try:
            # stg tables allow NULLs on most columns
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES (NULL, '2025-01-01 00:00:00', 5.0, 'valid');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_not_null("stg_meter_readings", "meter_id")
        self.assertEqual(result["status"], "FAIL")

    def test_not_null_on_empty_table_passes(self) -> None:
        """test_not_null on an empty table should return PASS (no nulls to find)."""
        result = self.runner.test_not_null("dim_client", "client_id")
        self.assertEqual(result["status"], "PASS")

    def test_not_null_result_has_expected_keys(self) -> None:
        """test_not_null should return dict with test, table, column, status, details."""
        result = self.runner.test_not_null("dim_client", "client_id")
        for key in ("test", "table", "column", "status", "details"):
            with self.subTest(key=key):
                self.assertIn(key, result)


class TestUniqueCheck(unittest.TestCase):
    """Test the unique data quality check."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)
        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_unique_passes_on_unique_values(self) -> None:
        """test_unique should return PASS when all values are distinct."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C1', 'One', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C2', 'Two', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_unique("dim_client", "client_id")
        self.assertEqual(result["status"], "PASS")

    def test_unique_fails_on_duplicates(self) -> None:
        """test_unique should return FAIL when duplicate values exist."""
        conn = sqlite3.connect(self.db_path)
        try:
            # stg tables don't have UNIQUE constraints, so we can insert duplicates
            conn.execute(
                "INSERT INTO stg_billing_events "
                "(client_id, event_date, amount, event_type) "
                "VALUES ('C1', '2025-01-01', 100.0, 'energy_charge');"
            )
            conn.execute(
                "INSERT INTO stg_billing_events "
                "(client_id, event_date, amount, event_type) "
                "VALUES ('C1', '2025-01-01', 100.0, 'energy_charge');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_unique("stg_billing_events", "client_id")
        self.assertEqual(result["status"], "FAIL")

    def test_unique_on_empty_table_passes(self) -> None:
        """test_unique on an empty table should return PASS."""
        result = self.runner.test_unique("dim_client", "client_id")
        self.assertEqual(result["status"], "PASS")


class TestReferentialIntegrity(unittest.TestCase):
    """Test referential integrity checks."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)
        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_referential_integrity_passes_when_valid(self) -> None:
        """Referential integrity should PASS when all FK values exist in parent table."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C1', 'Client One', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.execute(
                "INSERT INTO dim_meter "
                "(meter_id, client_key, meter_type, install_date, firmware_version, is_active) "
                "VALUES ('M1', 1, 'smart', '2025-01-01', '1.0.0', 1);"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_referential_integrity(
            child_table="dim_meter",
            child_col="client_key",
            parent_table="dim_client",
            parent_col="client_key",
        )
        self.assertEqual(result["status"], "PASS")

    def test_referential_integrity_fails_on_orphan(self) -> None:
        """Referential integrity should FAIL when child references non-existent parent."""
        conn = sqlite3.connect(self.db_path)
        try:
            # Insert meter with client_key=999 but no matching dim_client row
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute(
                "INSERT INTO dim_meter "
                "(meter_id, client_key, meter_type, install_date, firmware_version, is_active) "
                "VALUES ('M-ORPHAN', 999, 'smart', '2025-01-01', '1.0.0', 1);"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_referential_integrity(
            child_table="dim_meter",
            child_col="client_key",
            parent_table="dim_client",
            parent_col="client_key",
        )
        self.assertEqual(result["status"], "FAIL")


class TestAcceptedValues(unittest.TestCase):
    """Test the accepted_values data quality check."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)
        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_accepted_values_passes_for_valid_set(self) -> None:
        """test_accepted_values should PASS when all values are in the allowed set."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C1', 'One', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_accepted_values(
            "dim_client", "tier", ["enterprise", "business", "residential"]
        )
        self.assertEqual(result["status"], "PASS")

    def test_accepted_values_fails_for_unexpected_value(self) -> None:
        """test_accepted_values should FAIL when a value is not in the allowed set."""
        conn = sqlite3.connect(self.db_path)
        try:
            # stg_meter_readings quality_flag allows arbitrary text
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2025-01-01', 5.0, 'UNKNOWN_FLAG');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_accepted_values(
            "stg_meter_readings", "quality_flag", ["valid", "missing", "suspect", "duplicate"]
        )
        self.assertEqual(result["status"], "FAIL")

    def test_accepted_values_on_empty_table_passes(self) -> None:
        """test_accepted_values on an empty table should PASS."""
        result = self.runner.test_accepted_values(
            "dim_client", "tier", ["enterprise", "business"]
        )
        self.assertEqual(result["status"], "PASS")


class TestMetricBounds(unittest.TestCase):
    """Test the metric_bounds (range) data quality check."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)
        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_metric_bounds_passes_in_range(self) -> None:
        """test_metric_bounds should PASS when all values are within min/max."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2025-01-01 00:00:00', 5.0, 'valid');"
            )
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2025-01-01 00:30:00', 10.0, 'valid');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_metric_bounds(
            "stg_meter_readings", "kwh_reading", min_val=0.0, max_val=50.0
        )
        self.assertEqual(result["status"], "PASS")

    def test_metric_bounds_fails_above_max(self) -> None:
        """test_metric_bounds should FAIL when a value exceeds the max."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2025-01-01 00:00:00', 999.0, 'valid');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_metric_bounds(
            "stg_meter_readings", "kwh_reading", min_val=0.0, max_val=50.0
        )
        self.assertEqual(result["status"], "FAIL")

    def test_metric_bounds_fails_below_min(self) -> None:
        """test_metric_bounds should FAIL when a value is below the min."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2025-01-01 00:00:00', -5.0, 'valid');"
            )
            conn.commit()
        finally:
            conn.close()

        result = self.runner.test_metric_bounds(
            "stg_meter_readings", "kwh_reading", min_val=0.0, max_val=50.0
        )
        self.assertEqual(result["status"], "FAIL")

    def test_metric_bounds_on_empty_table_passes(self) -> None:
        """test_metric_bounds on an empty table should PASS (no outliers)."""
        result = self.runner.test_metric_bounds(
            "stg_meter_readings", "kwh_reading", min_val=0.0, max_val=50.0
        )
        self.assertEqual(result["status"], "PASS")


class TestRunAllTests(unittest.TestCase):
    """Test the run_all_tests aggregate method."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_quality.db")
        create_schema(self.db_path)

        # Insert some valid data so tests have something to check
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO dim_client "
                "(client_id, client_name, region, country, onboarded_date, tier, is_active) "
                "VALUES ('C1', 'Client One', 'UK', 'United Kingdom', '2025-01-01', 'enterprise', 1);"
            )
            conn.execute(
                "INSERT INTO dim_date "
                "(date_key, full_date, day_of_week, week_number, month, quarter, year, is_weekend, is_holiday) "
                "VALUES (20241231, '2024-12-31', 'Tuesday', 53, 12, 4, 2024, 0, 0);"
            )
            conn.execute(
                "INSERT INTO dim_tariff "
                "(tariff_id, tariff_name, rate_type, price_per_kwh, standing_charge, valid_from) "
                "VALUES ('T1', 'Test Tariff', 'fixed', 0.25, 0.50, '2025-01-01');"
            )
            conn.execute(
                "INSERT INTO dim_meter "
                "(meter_id, client_key, meter_type, install_date, firmware_version, is_active) "
                "VALUES ('M1', 1, 'smart', '2025-01-01', '1.0.0', 1);"
            )
            conn.execute(
                "INSERT INTO fact_energy_consumption "
                "(date_key, client_key, meter_key, tariff_key, kwh_consumed, peak_kwh, off_peak_kwh, reading_count) "
                "VALUES (20241231, 1, 1, 1, 100.0, 60.0, 40.0, 48);"
            )
            conn.execute(
                "INSERT INTO fact_billing "
                "(date_key, client_key, tariff_key, energy_charge_gbp, standing_charge_gbp, "
                "total_charge_gbp, kwh_billed, payment_status) "
                "VALUES (20241231, 1, 1, 25.00, 15.50, 40.50, 100.0, 'paid');"
            )
            conn.execute(
                "INSERT INTO stg_meter_readings "
                "(meter_id, timestamp, kwh_reading, quality_flag) "
                "VALUES ('M1', '2024-12-31 00:00:00', 2.5, 'valid');"
            )
            conn.execute(
                "INSERT INTO stg_billing_events "
                "(client_id, event_date, amount, event_type) "
                "VALUES ('C1', '2024-12-28', 40.50, 'invoice_generated');"
            )
            conn.execute(
                "INSERT INTO stg_client_accounts "
                "(client_name, region, country, signup_date, tariff_id) "
                "VALUES ('Client One', 'UK', 'United Kingdom', '2025-01-01', 'T1');"
            )
            conn.commit()
        finally:
            conn.close()

        self.runner = DataQualityRunner(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_run_all_tests_returns_list(self) -> None:
        """run_all_tests should return a list of result dicts."""
        results = self.runner.run_all_tests()
        self.assertIsInstance(results, list)

    def test_run_all_tests_has_expected_fields(self) -> None:
        """Each result dict should contain test, table, status, details."""
        results = self.runner.run_all_tests()
        self.assertGreater(len(results), 0, "Expected quality tests to run")
        for r in results:
            with self.subTest(test=r.get("test")):
                self.assertIn("test", r)
                self.assertIn("table", r)
                self.assertIn("status", r)
                self.assertIn("details", r)

    def test_run_all_tests_returns_multiple_results(self) -> None:
        """run_all_tests should return more than one test result."""
        results = self.runner.run_all_tests()
        self.assertGreater(len(results), 1, "Expected multiple quality test results")

    def test_run_all_tests_all_have_valid_status(self) -> None:
        """Every result's 'status' field should be either PASS or FAIL."""
        results = self.runner.run_all_tests()
        for r in results:
            with self.subTest(test=r.get("test")):
                self.assertIn(r["status"], ("PASS", "FAIL"))

    def test_run_all_tests_includes_not_null_checks(self) -> None:
        """run_all_tests should include not_null test types."""
        results = self.runner.run_all_tests()
        test_types = {r["test"] for r in results}
        self.assertIn("not_null", test_types)

    def test_run_all_tests_includes_unique_checks(self) -> None:
        """run_all_tests should include unique test types."""
        results = self.runner.run_all_tests()
        test_types = {r["test"] for r in results}
        self.assertIn("unique", test_types)

    def test_run_all_tests_includes_referential_integrity(self) -> None:
        """run_all_tests should include referential_integrity test types."""
        results = self.runner.run_all_tests()
        test_types = {r["test"] for r in results}
        self.assertIn("referential_integrity", test_types)

    def test_run_all_tests_includes_accepted_values(self) -> None:
        """run_all_tests should include accepted_values test types."""
        results = self.runner.run_all_tests()
        test_types = {r["test"] for r in results}
        self.assertIn("accepted_values", test_types)

    def test_run_all_tests_includes_metric_bounds(self) -> None:
        """run_all_tests should include metric_bounds test types."""
        results = self.runner.run_all_tests()
        test_types = {r["test"] for r in results}
        self.assertIn("metric_bounds", test_types)


if __name__ == "__main__":
    unittest.main()
