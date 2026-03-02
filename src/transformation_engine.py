"""
dbt-style Transformation Engine for Energy Analytics.

Executes SQL transformation files through a layered pipeline:
  staging -> intermediate -> mart

Supports a simplified ``{{ ref('table_name') }}`` template syntax that
mimics dbt's ``ref()`` function — each occurrence is replaced with the
literal table name before execution.

Transformation metadata (start time, end time, rows affected, status) is
tracked for every SQL file executed.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class TransformationResult:
    """Metadata for a single SQL transformation execution."""

    layer: str
    file_name: str
    start_time: str
    end_time: str
    duration_seconds: float
    rows_affected: int
    status: str  # "success" or "error"
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a plain-dict representation of this result."""
        return {
            "layer": self.layer,
            "file_name": self.file_name,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_seconds": round(self.duration_seconds, 4),
            "rows_affected": self.rows_affected,
            "status": self.status,
            "error_message": self.error_message,
        }


# Regex that matches {{ ref('some_table') }} or {{ ref("some_table") }}
_REF_PATTERN = re.compile(r"\{\{\s*ref\(\s*['\"](\w+)['\"]\s*\)\s*\}\}")


def _resolve_refs(sql: str) -> str:
    """Replace ``{{ ref('table_name') }}`` with the literal table name.

    This mimics dbt's ref() function in a lightweight way.  In a real
    pipeline the resolver would consult a manifest, but for this POC we
    simply substitute the captured table name.

    Args:
        sql: Raw SQL text possibly containing ref() templates.

    Returns:
        SQL text with all ref() calls replaced.
    """
    return _REF_PATTERN.sub(r"\1", sql)


class TransformationEngine:
    """Runs layered SQL transformations against an SQLite database.

    The engine reads ``.sql`` files from sub-folders named ``staging``,
    ``intermediate``, and ``mart`` under a given SQL directory, resolves
    ``{{ ref() }}`` templates, and executes each statement while recording
    metadata.

    Args:
        db_path: Filesystem path to the SQLite database.
    """

    LAYER_ORDER = ("staging", "intermediate", "mart")

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._results: list[TransformationResult] = []

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _execute_sql_file(
        self,
        conn: sqlite3.Connection,
        layer: str,
        sql_file: Path,
    ) -> TransformationResult:
        """Execute a single SQL file and return its metadata.

        The file may contain multiple statements separated by semicolons.
        All statements run inside the same transaction.

        Args:
            conn: An open SQLite connection.
            layer: Name of the transformation layer (staging/intermediate/mart).
            sql_file: Path to the ``.sql`` file.

        Returns:
            A ``TransformationResult`` with execution stats.
        """
        raw_sql = sql_file.read_text(encoding="utf-8")
        resolved_sql = _resolve_refs(raw_sql)

        start = time.perf_counter()
        start_ts = datetime.utcnow().isoformat(timespec="seconds")
        total_rows = 0
        status = "success"
        error_msg: str | None = None

        try:
            # Split on semicolons but skip empty statements
            statements = [
                stmt.strip()
                for stmt in resolved_sql.split(";")
                if stmt.strip()
            ]
            for stmt in statements:
                cur = conn.execute(stmt)
                total_rows += cur.rowcount if cur.rowcount > 0 else 0
            conn.commit()
        except Exception as exc:
            conn.rollback()
            status = "error"
            error_msg = str(exc)

        end = time.perf_counter()
        end_ts = datetime.utcnow().isoformat(timespec="seconds")

        result = TransformationResult(
            layer=layer,
            file_name=sql_file.name,
            start_time=start_ts,
            end_time=end_ts,
            duration_seconds=end - start,
            rows_affected=total_rows,
            status=status,
            error_message=error_msg,
        )
        self._results.append(result)
        return result

    def _run_layer(
        self,
        sql_dir: str | Path,
        layer: str,
    ) -> list[TransformationResult]:
        """Run all SQL files for a single layer.

        Files are sorted alphabetically so numeric prefixes (e.g.
        ``001_``, ``002_``) control execution order.

        Args:
            sql_dir: Root SQL directory containing layer sub-folders.
            layer: Name of the sub-folder / layer.

        Returns:
            List of ``TransformationResult`` objects for this layer.
        """
        layer_dir = Path(sql_dir) / layer
        if not layer_dir.is_dir():
            return []

        sql_files = sorted(layer_dir.glob("*.sql"))
        if not sql_files:
            return []

        results: list[TransformationResult] = []
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            for sf in sql_files:
                res = self._execute_sql_file(conn, layer, sf)
                results.append(res)
        finally:
            conn.close()

        return results

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run_staging(self, sql_dir: str | Path) -> list[TransformationResult]:
        """Run all staging-layer SQL transformations.

        Args:
            sql_dir: Root SQL directory containing a ``staging/`` sub-folder.

        Returns:
            List of transformation results.
        """
        return self._run_layer(sql_dir, "staging")

    def run_intermediate(self, sql_dir: str | Path) -> list[TransformationResult]:
        """Run all intermediate-layer SQL transformations.

        Args:
            sql_dir: Root SQL directory containing an ``intermediate/`` sub-folder.

        Returns:
            List of transformation results.
        """
        return self._run_layer(sql_dir, "intermediate")

    def run_mart(self, sql_dir: str | Path) -> list[TransformationResult]:
        """Run all mart-layer SQL transformations.

        Args:
            sql_dir: Root SQL directory containing a ``mart/`` sub-folder.

        Returns:
            List of transformation results.
        """
        return self._run_layer(sql_dir, "mart")

    def run_all(self, sql_dir: str | Path) -> list[TransformationResult]:
        """Run the full transformation pipeline: staging -> intermediate -> mart.

        Args:
            sql_dir: Root SQL directory with ``staging/``, ``intermediate/``,
                and ``mart/`` sub-folders.

        Returns:
            Combined list of transformation results across all layers.
        """
        all_results: list[TransformationResult] = []
        for layer in self.LAYER_ORDER:
            all_results.extend(self._run_layer(sql_dir, layer))
        return all_results

    @property
    def results(self) -> list[TransformationResult]:
        """Return all transformation results accumulated so far."""
        return list(self._results)

    def results_as_dicts(self) -> list[dict[str, Any]]:
        """Return all accumulated results as a list of plain dicts."""
        return [r.to_dict() for r in self._results]

    def clear_results(self) -> None:
        """Clear accumulated transformation results."""
        self._results.clear()
