"""
Tests for the Star Schema Builder.

Validates that all dimension, fact, and staging tables are created correctly
with proper column counts, foreign key columns, and performance indexes.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from src.schema_builder import (
    create_schema,
    drop_schema,
    ALL_TABLES,
    INDEXES,
    DROP_ORDER,
)


class TestSchemaCreation(unittest.TestCase):
    """Test that the star schema is created correctly in SQLite."""

    def setUp(self) -> None:
        """Create a temporary database and build the schema."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_schema.db")
        create_schema(self.db_path)

    def tearDown(self) -> None:
        """Remove the temporary database."""
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _get_tables(self) -> list[str]:
        """Return all table names in the database."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            )
            return [row[0] for row in cursor.fetchall()]
        finally:
            conn.close()

    def _get_columns(self, table_name: str) -> list[tuple]:
        """Return column info for a table as (cid, name, type, notnull, default, pk)."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute(f"PRAGMA table_info({table_name});")
            return cursor.fetchall()
        finally:
            conn.close()

    def _get_indexes(self) -> list[str]:
        """Return all user-created index names."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            )
            return [row[0] for row in cursor.fetchall()]
        finally:
            conn.close()

    # -----------------------------------------------------------------
    # Dimension table tests
    # -----------------------------------------------------------------

    def test_dim_client_exists(self) -> None:
        """dim_client table should exist after schema creation."""
        self.assertIn("dim_client", self._get_tables())

    def test_dim_date_exists(self) -> None:
        """dim_date table should exist after schema creation."""
        self.assertIn("dim_date", self._get_tables())

    def test_dim_tariff_exists(self) -> None:
        """dim_tariff table should exist after schema creation."""
        self.assertIn("dim_tariff", self._get_tables())

    def test_dim_meter_exists(self) -> None:
        """dim_meter table should exist after schema creation."""
        self.assertIn("dim_meter", self._get_tables())

    def test_all_dimension_tables_exist(self) -> None:
        """All four dimension tables should be present."""
        tables = self._get_tables()
        for dim in ["dim_client", "dim_date", "dim_tariff", "dim_meter"]:
            with self.subTest(table=dim):
                self.assertIn(dim, tables)

    # -----------------------------------------------------------------
    # Fact table tests
    # -----------------------------------------------------------------

    def test_fact_energy_consumption_exists(self) -> None:
        """fact_energy_consumption table should exist after schema creation."""
        self.assertIn("fact_energy_consumption", self._get_tables())

    def test_fact_billing_exists(self) -> None:
        """fact_billing table should exist after schema creation."""
        self.assertIn("fact_billing", self._get_tables())

    def test_all_fact_tables_exist(self) -> None:
        """Both fact tables should be present."""
        tables = self._get_tables()
        for fact in ["fact_energy_consumption", "fact_billing"]:
            with self.subTest(table=fact):
                self.assertIn(fact, tables)

    # -----------------------------------------------------------------
    # Staging table tests
    # -----------------------------------------------------------------

    def test_stg_meter_readings_exists(self) -> None:
        """stg_meter_readings table should exist after schema creation."""
        self.assertIn("stg_meter_readings", self._get_tables())

    def test_stg_billing_events_exists(self) -> None:
        """stg_billing_events table should exist after schema creation."""
        self.assertIn("stg_billing_events", self._get_tables())

    def test_stg_client_accounts_exists(self) -> None:
        """stg_client_accounts table should exist after schema creation."""
        self.assertIn("stg_client_accounts", self._get_tables())

    def test_all_staging_tables_exist(self) -> None:
        """All three staging tables should be present."""
        tables = self._get_tables()
        for stg in ["stg_meter_readings", "stg_billing_events", "stg_client_accounts"]:
            with self.subTest(table=stg):
                self.assertIn(stg, tables)

    # -----------------------------------------------------------------
    # Column count tests
    # -----------------------------------------------------------------

    def test_dim_client_column_count(self) -> None:
        """dim_client should have 8 columns."""
        cols = self._get_columns("dim_client")
        self.assertEqual(len(cols), 8)

    def test_dim_date_column_count(self) -> None:
        """dim_date should have 9 columns."""
        cols = self._get_columns("dim_date")
        self.assertEqual(len(cols), 9)

    def test_dim_tariff_column_count(self) -> None:
        """dim_tariff should have 8 columns."""
        cols = self._get_columns("dim_tariff")
        self.assertEqual(len(cols), 8)

    def test_dim_meter_column_count(self) -> None:
        """dim_meter should have 7 columns."""
        cols = self._get_columns("dim_meter")
        self.assertEqual(len(cols), 7)

    def test_fact_energy_consumption_column_count(self) -> None:
        """fact_energy_consumption should have 10 columns."""
        cols = self._get_columns("fact_energy_consumption")
        self.assertEqual(len(cols), 10)

    def test_fact_billing_column_count(self) -> None:
        """fact_billing should have 9 columns."""
        cols = self._get_columns("fact_billing")
        self.assertEqual(len(cols), 9)

    def test_stg_meter_readings_column_count(self) -> None:
        """stg_meter_readings should have 5 columns."""
        cols = self._get_columns("stg_meter_readings")
        self.assertEqual(len(cols), 5)

    def test_stg_billing_events_column_count(self) -> None:
        """stg_billing_events should have 5 columns."""
        cols = self._get_columns("stg_billing_events")
        self.assertEqual(len(cols), 5)

    def test_stg_client_accounts_column_count(self) -> None:
        """stg_client_accounts should have 6 columns."""
        cols = self._get_columns("stg_client_accounts")
        self.assertEqual(len(cols), 6)

    # -----------------------------------------------------------------
    # Foreign key column tests
    # -----------------------------------------------------------------

    def test_fact_consumption_has_foreign_keys(self) -> None:
        """fact_energy_consumption should have all four foreign key columns."""
        col_names = [c[1] for c in self._get_columns("fact_energy_consumption")]
        for fk in ["date_key", "client_key", "meter_key", "tariff_key"]:
            with self.subTest(fk=fk):
                self.assertIn(fk, col_names)

    def test_fact_billing_has_foreign_keys(self) -> None:
        """fact_billing should have date_key, client_key, and tariff_key."""
        col_names = [c[1] for c in self._get_columns("fact_billing")]
        for fk in ["date_key", "client_key", "tariff_key"]:
            with self.subTest(fk=fk):
                self.assertIn(fk, col_names)

    def test_dim_meter_references_client(self) -> None:
        """dim_meter should have client_key foreign key column."""
        col_names = [c[1] for c in self._get_columns("dim_meter")]
        self.assertIn("client_key", col_names)

    # -----------------------------------------------------------------
    # Index tests
    # -----------------------------------------------------------------

    def test_indexes_created(self) -> None:
        """All performance indexes should be created."""
        db_indexes = self._get_indexes()
        # We expect at least as many indexes as defined in INDEXES list
        self.assertGreaterEqual(len(db_indexes), len(INDEXES))

    def test_fact_consumption_date_index(self) -> None:
        """Index on fact_energy_consumption(date_key) should exist."""
        self.assertIn("idx_fact_consumption_date", self._get_indexes())

    def test_fact_consumption_client_index(self) -> None:
        """Index on fact_energy_consumption(client_key) should exist."""
        self.assertIn("idx_fact_consumption_client", self._get_indexes())

    def test_fact_billing_date_index(self) -> None:
        """Index on fact_billing(date_key) should exist."""
        self.assertIn("idx_fact_billing_date", self._get_indexes())

    def test_dim_client_region_index(self) -> None:
        """Index on dim_client(region) should exist."""
        self.assertIn("idx_dim_client_region", self._get_indexes())

    def test_stg_readings_meter_index(self) -> None:
        """Index on stg_meter_readings(meter_id) should exist."""
        self.assertIn("idx_stg_readings_meter", self._get_indexes())

    # -----------------------------------------------------------------
    # Schema idempotency and drop tests
    # -----------------------------------------------------------------

    def test_create_schema_is_idempotent(self) -> None:
        """Running create_schema twice should not raise errors."""
        create_schema(self.db_path)
        tables_after = self._get_tables()
        self.assertGreater(len(tables_after), 0)

    def test_drop_schema_removes_all_tables(self) -> None:
        """drop_schema should remove all tables."""
        drop_schema(self.db_path)
        tables = self._get_tables()
        for tbl in DROP_ORDER:
            self.assertNotIn(tbl, tables)

    def test_drop_nonexistent_database(self) -> None:
        """drop_schema on a non-existent file should not raise."""
        drop_schema(os.path.join(self.temp_dir, "nonexistent.db"))

    def test_total_table_count(self) -> None:
        """Schema should create exactly 9 tables (4 dim + 2 fact + 3 stg)."""
        tables = self._get_tables()
        self.assertEqual(len(tables), 9)

    def test_all_tables_constant_matches_drop_order(self) -> None:
        """ALL_TABLES and DROP_ORDER should reference the same 9 tables."""
        self.assertEqual(len(ALL_TABLES), len(DROP_ORDER))


if __name__ == "__main__":
    unittest.main()
