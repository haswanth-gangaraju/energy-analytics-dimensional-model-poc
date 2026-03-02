"""
Tests for the Transformation Engine.

Validates that SQL transformations execute correctly across staging,
intermediate, and mart layers, including {{ ref() }} template replacement
and metadata tracking.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.schema_builder import create_schema
from src.data_generator import generate_all
from src.transformation_engine import TransformationEngine, _resolve_refs


class TestTransformationEngine(unittest.TestCase):
    """Test the SQL transformation engine across all layers."""

    @classmethod
    def setUpClass(cls) -> None:
        """Create a temp DB, schema, and generate test data once for all tests."""
        cls.temp_dir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.temp_dir, "test_transforms.db")

        # Locate the sql/ directory relative to the project root
        project_root = Path(__file__).resolve().parent.parent
        cls.sql_dir = str(project_root / "sql")

        # Build schema and generate data
        create_schema(cls.db_path)
        generate_all(cls.db_path)

        cls.engine = TransformationEngine(cls.db_path)

    @classmethod
    def tearDownClass(cls) -> None:
        """Clean up the temporary database."""
        if os.path.exists(cls.db_path):
            os.remove(cls.db_path)

    def _table_exists(self, table_name: str) -> bool:
        """Check if a table exists in the database."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?;",
                (table_name,),
            )
            return cursor.fetchone() is not None
        finally:
            conn.close()

    def _count_rows(self, table_name: str) -> int:
        """Count rows in a table."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute(f"SELECT COUNT(*) FROM {table_name};")
            return cursor.fetchone()[0]
        except sqlite3.OperationalError:
            return -1
        finally:
            conn.close()

    # -----------------------------------------------------------------
    # Staging transform tests
    # -----------------------------------------------------------------

    def test_staging_transforms_create_clean_tables(self) -> None:
        """Running staging transforms should create *_clean tables."""
        results = self.engine.run_staging(self.sql_dir)
        self.assertGreater(len(results), 0, "Expected staging SQL files to execute")
        # At least one of the clean tables should exist
        clean_tables = [
            "stg_meter_readings_clean",
            "stg_billing_events_clean",
            "stg_client_accounts_clean",
        ]
        found = [t for t in clean_tables if self._table_exists(t)]
        self.assertGreater(len(found), 0, "Expected at least one clean staging table")

    def test_staging_meter_readings_clean_exists(self) -> None:
        """stg_meter_readings_clean should exist after staging transforms."""
        # Transforms may have been run in setUpClass via previous test
        if not self._table_exists("stg_meter_readings_clean"):
            self.engine.run_staging(self.sql_dir)
        self.assertTrue(self._table_exists("stg_meter_readings_clean"))

    def test_staging_billing_events_clean_exists(self) -> None:
        """stg_billing_events_clean should exist after staging transforms."""
        if not self._table_exists("stg_billing_events_clean"):
            self.engine.run_staging(self.sql_dir)
        self.assertTrue(self._table_exists("stg_billing_events_clean"))

    def test_staging_client_accounts_clean_exists(self) -> None:
        """stg_client_accounts_clean should exist after staging transforms."""
        if not self._table_exists("stg_client_accounts_clean"):
            self.engine.run_staging(self.sql_dir)
        self.assertTrue(self._table_exists("stg_client_accounts_clean"))

    def test_staging_removes_invalid_readings(self) -> None:
        """Staging transform should exclude INVALID quality_flag rows."""
        if not self._table_exists("stg_meter_readings_clean"):
            self.engine.run_staging(self.sql_dir)

        conn = sqlite3.connect(self.db_path)
        try:
            # The staging SQL filters WHERE quality_flag != 'INVALID'
            cursor = conn.execute(
                "SELECT COUNT(*) FROM stg_meter_readings WHERE quality_flag = 'INVALID';"
            )
            raw_invalid = cursor.fetchone()[0]

            # There should be no invalid rows in clean table
            # (stg_meter_readings_clean uses quality_flag != 'INVALID' filter)
            cursor = conn.execute(
                "SELECT COUNT(*) FROM stg_meter_readings_clean "
                "WHERE quality_flag = 'INVALID';"
            )
            clean_invalid = cursor.fetchone()[0]
            self.assertEqual(clean_invalid, 0)
        finally:
            conn.close()

    def test_staging_clean_has_fewer_or_equal_rows(self) -> None:
        """Clean staging tables should have <= rows compared to raw staging tables."""
        if not self._table_exists("stg_meter_readings_clean"):
            self.engine.run_staging(self.sql_dir)
        raw_count = self._count_rows("stg_meter_readings")
        clean_count = self._count_rows("stg_meter_readings_clean")
        self.assertLessEqual(clean_count, raw_count)

    # -----------------------------------------------------------------
    # Intermediate transform tests
    # -----------------------------------------------------------------

    def test_intermediate_creates_daily_consumption(self) -> None:
        """Running intermediate transforms should create int_daily_consumption."""
        # Ensure staging is done first
        if not self._table_exists("stg_meter_readings_clean"):
            self.engine.run_staging(self.sql_dir)
        results = self.engine.run_intermediate(self.sql_dir)
        self.assertGreater(len(results), 0, "Expected intermediate SQL files to execute")
        self.assertTrue(self._table_exists("int_daily_consumption"))

    def test_intermediate_creates_billing_summary(self) -> None:
        """Running intermediate transforms should create int_billing_summary."""
        if not self._table_exists("int_billing_summary"):
            if not self._table_exists("stg_billing_events_clean"):
                self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
        self.assertTrue(self._table_exists("int_billing_summary"))

    def test_daily_consumption_has_rows(self) -> None:
        """int_daily_consumption should have aggregated rows."""
        if not self._table_exists("int_daily_consumption"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
        rows = self._count_rows("int_daily_consumption")
        self.assertGreater(rows, 0, "int_daily_consumption should have rows")

    def test_billing_summary_has_monthly_granularity(self) -> None:
        """int_billing_summary should have a billing_month column."""
        if not self._table_exists("int_billing_summary"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute("PRAGMA table_info(int_billing_summary);")
            col_names = [row[1] for row in cursor.fetchall()]
            self.assertIn("billing_month", col_names)
        finally:
            conn.close()

    # -----------------------------------------------------------------
    # Mart transform tests
    # -----------------------------------------------------------------

    def test_mart_creates_energy_consumption(self) -> None:
        """Running mart transforms should create mart_energy_consumption."""
        if not self._table_exists("int_daily_consumption"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
        results = self.engine.run_mart(self.sql_dir)
        self.assertGreater(len(results), 0, "Expected mart SQL files to execute")
        self.assertTrue(self._table_exists("mart_energy_consumption"))

    def test_mart_creates_billing_analytics(self) -> None:
        """Running mart transforms should create mart_billing_analytics."""
        if not self._table_exists("mart_billing_analytics"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
            self.engine.run_mart(self.sql_dir)
        self.assertTrue(self._table_exists("mart_billing_analytics"))

    def test_mart_creates_client_performance(self) -> None:
        """Running mart transforms should create mart_client_performance."""
        if not self._table_exists("mart_client_performance"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
            self.engine.run_mart(self.sql_dir)
        self.assertTrue(self._table_exists("mart_client_performance"))

    def test_mart_consumption_has_dimension_columns(self) -> None:
        """mart_energy_consumption should include dimension columns like client_name, region."""
        if not self._table_exists("mart_energy_consumption"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
            self.engine.run_mart(self.sql_dir)
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute("PRAGMA table_info(mart_energy_consumption);")
            col_names = [row[1] for row in cursor.fetchall()]
            for expected_col in ["client_name", "region", "tariff_name"]:
                with self.subTest(col=expected_col):
                    self.assertIn(expected_col, col_names)
        finally:
            conn.close()

    def test_mart_billing_has_mom_growth(self) -> None:
        """mart_billing_analytics should include month-over-month growth column."""
        if not self._table_exists("mart_billing_analytics"):
            self.engine.run_staging(self.sql_dir)
            self.engine.run_intermediate(self.sql_dir)
            self.engine.run_mart(self.sql_dir)
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute("PRAGMA table_info(mart_billing_analytics);")
            col_names = [row[1] for row in cursor.fetchall()]
            self.assertIn("mom_growth_pct", col_names)
        finally:
            conn.close()

    # -----------------------------------------------------------------
    # Template replacement tests
    # -----------------------------------------------------------------

    def test_ref_template_replacement(self) -> None:
        """The engine should replace {{ ref('table') }} with just 'table'."""
        sql_with_ref = "SELECT * FROM {{ ref('dim_client') }} WHERE 1=1;"
        resolved = _resolve_refs(sql_with_ref)
        self.assertNotIn("{{", resolved)
        self.assertNotIn("}}", resolved)
        self.assertIn("dim_client", resolved)

    def test_ref_template_multiple_replacements(self) -> None:
        """Multiple {{ ref() }} calls in one SQL should all be replaced."""
        sql_with_refs = (
            "SELECT * FROM {{ ref('dim_client') }} c "
            "JOIN {{ ref('dim_tariff') }} t ON c.client_key = t.tariff_key;"
        )
        resolved = _resolve_refs(sql_with_refs)
        self.assertNotIn("{{", resolved)
        self.assertIn("dim_client", resolved)
        self.assertIn("dim_tariff", resolved)

    def test_ref_template_with_double_quotes(self) -> None:
        """{{ ref() }} with double quotes should also be resolved."""
        sql = 'SELECT * FROM {{ ref("dim_date") }};'
        resolved = _resolve_refs(sql)
        self.assertIn("dim_date", resolved)
        self.assertNotIn("{{", resolved)

    def test_ref_template_with_extra_spaces(self) -> None:
        """{{ ref() }} with varying whitespace should still be resolved."""
        sql_variants = [
            "SELECT * FROM {{ref('dim_date')}};",
            "SELECT * FROM {{ ref('dim_date') }};",
            "SELECT * FROM {{  ref( 'dim_date' )  }};",
        ]
        for sql in sql_variants:
            with self.subTest(sql=sql):
                resolved = _resolve_refs(sql)
                self.assertIn("dim_date", resolved)
                self.assertNotIn("{{", resolved)

    # -----------------------------------------------------------------
    # Metadata tracking tests
    # -----------------------------------------------------------------

    def test_result_has_status_field(self) -> None:
        """TransformationResult should have a status field."""
        # Run a fresh staging pass to get results
        engine2 = TransformationEngine(self.db_path)
        # Drop clean tables to allow re-creation
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("DROP TABLE IF EXISTS stg_client_accounts_clean;")
            conn.commit()
        finally:
            conn.close()

        results = engine2.run_staging(self.sql_dir)
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertIn(r.status, ("success", "error"))

    def test_result_has_duration(self) -> None:
        """TransformationResult should track execution duration."""
        results = self.engine.results
        if not results:
            self.engine.run_staging(self.sql_dir)
            results = self.engine.results
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertIsInstance(r.duration_seconds, float)

    def test_result_has_rows_affected(self) -> None:
        """TransformationResult should include rows_affected."""
        results = self.engine.results
        if not results:
            self.engine.run_staging(self.sql_dir)
            results = self.engine.results
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertIsInstance(r.rows_affected, int)

    def test_result_has_file_name(self) -> None:
        """TransformationResult should record the source SQL file name."""
        results = self.engine.results
        if not results:
            self.engine.run_staging(self.sql_dir)
            results = self.engine.results
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertTrue(r.file_name.endswith(".sql"))

    def test_results_as_dicts(self) -> None:
        """results_as_dicts should return list of plain dicts."""
        if not self.engine.results:
            self.engine.run_staging(self.sql_dir)
        dicts = self.engine.results_as_dicts()
        self.assertIsInstance(dicts, list)
        self.assertGreater(len(dicts), 0)
        for d in dicts:
            self.assertIsInstance(d, dict)
            self.assertIn("status", d)
            self.assertIn("duration_seconds", d)
            self.assertIn("rows_affected", d)

    def test_run_all_executes_all_layers(self) -> None:
        """run_all should execute staging, intermediate, and mart layers."""
        # Use a fresh temp DB
        temp_db = os.path.join(self.temp_dir, "test_run_all.db")
        create_schema(temp_db)
        generate_all(temp_db)

        engine = TransformationEngine(temp_db)
        results = engine.run_all(self.sql_dir)

        layers_seen = {r.layer for r in results}
        self.assertIn("staging", layers_seen)
        self.assertIn("intermediate", layers_seen)
        self.assertIn("mart", layers_seen)

        # Clean up
        if os.path.exists(temp_db):
            os.remove(temp_db)


if __name__ == "__main__":
    unittest.main()
