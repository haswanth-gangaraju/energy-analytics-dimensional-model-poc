"""
Analytics Reporter for Energy Dimensional Model.

Generates structured reports from the star schema mart tables that are
ready for display via a Rich terminal UI.  Each report method returns
data as structured dicts (or lists of dicts) so the presentation layer
can render them as Rich Tables, Panels, or export to JSON.

Report types:
- Client performance report
- Regional comparison
- Tariff analysis
- Executive summary
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


class AnalyticsReporter:
    """Generates analytics reports from the energy data warehouse.

    Args:
        db_path: Filesystem path to the SQLite database.
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Execute *sql* and return rows as a list of dicts."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    def _query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
        """Execute *sql* and return a single row as a dict (or empty dict)."""
        rows = self._query(sql, params)
        return rows[0] if rows else {}

    # ------------------------------------------------------------------
    # 1. Client Performance Report
    # ------------------------------------------------------------------

    def client_performance_report(self) -> list[dict[str, Any]]:
        """Generate a per-client performance summary.

        Aggregates consumption, billing, and payment statistics across
        the full date range for each client.

        Returns:
            List of dicts with keys:
            - client_name, region, tier
            - total_kwh, avg_daily_kwh
            - total_revenue_gbp, avg_monthly_bill_gbp
            - paid_pct, pending_pct, overdue_pct
            - meter_count
        """
        sql = """
        WITH consumption AS (
            SELECT
                c.client_key,
                c.client_name,
                c.region,
                c.tier,
                ROUND(SUM(f.kwh_consumed), 2)                         AS total_kwh,
                ROUND(SUM(f.kwh_consumed) / COUNT(DISTINCT f.date_key), 2) AS avg_daily_kwh
            FROM dim_client c
            JOIN fact_energy_consumption f ON c.client_key = f.client_key
            GROUP BY c.client_key
        ),
        billing AS (
            SELECT
                b.client_key,
                ROUND(SUM(b.total_charge_gbp), 2)   AS total_revenue_gbp,
                ROUND(AVG(b.total_charge_gbp), 2)   AS avg_monthly_bill_gbp,
                COUNT(*)                             AS total_bills,
                SUM(CASE WHEN b.payment_status = 'paid'    THEN 1 ELSE 0 END) AS paid_count,
                SUM(CASE WHEN b.payment_status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                SUM(CASE WHEN b.payment_status = 'overdue' THEN 1 ELSE 0 END) AS overdue_count
            FROM fact_billing b
            GROUP BY b.client_key
        ),
        meters AS (
            SELECT client_key, COUNT(*) AS meter_count
            FROM dim_meter
            GROUP BY client_key
        )
        SELECT
            co.client_name,
            co.region,
            co.tier,
            co.total_kwh,
            co.avg_daily_kwh,
            bi.total_revenue_gbp,
            bi.avg_monthly_bill_gbp,
            ROUND(bi.paid_count    * 100.0 / bi.total_bills, 1) AS paid_pct,
            ROUND(bi.pending_count * 100.0 / bi.total_bills, 1) AS pending_pct,
            ROUND(bi.overdue_count * 100.0 / bi.total_bills, 1) AS overdue_pct,
            m.meter_count
        FROM consumption co
        JOIN billing bi  ON co.client_key = bi.client_key
        JOIN meters  m   ON co.client_key = m.client_key
        ORDER BY co.total_kwh DESC;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 2. Regional Comparison
    # ------------------------------------------------------------------

    def regional_comparison(self) -> list[dict[str, Any]]:
        """Compare aggregated performance across regions.

        Returns:
            List of dicts with keys:
            - region, client_count
            - total_kwh, avg_kwh_per_client
            - total_revenue_gbp, avg_revenue_per_client
            - avg_overdue_pct
        """
        sql = """
        WITH region_consumption AS (
            SELECT
                c.region,
                COUNT(DISTINCT c.client_key)                    AS client_count,
                ROUND(SUM(f.kwh_consumed), 2)                   AS total_kwh
            FROM dim_client c
            JOIN fact_energy_consumption f ON c.client_key = f.client_key
            GROUP BY c.region
        ),
        region_billing AS (
            SELECT
                c.region,
                ROUND(SUM(b.total_charge_gbp), 2)              AS total_revenue_gbp,
                COUNT(*)                                        AS total_bills,
                SUM(CASE WHEN b.payment_status = 'overdue' THEN 1 ELSE 0 END) AS overdue_count
            FROM dim_client c
            JOIN fact_billing b ON c.client_key = b.client_key
            GROUP BY c.region
        )
        SELECT
            rc.region,
            rc.client_count,
            rc.total_kwh,
            ROUND(rc.total_kwh / rc.client_count, 2)                     AS avg_kwh_per_client,
            rb.total_revenue_gbp,
            ROUND(rb.total_revenue_gbp / rc.client_count, 2)             AS avg_revenue_per_client,
            ROUND(rb.overdue_count * 100.0 / rb.total_bills, 1)          AS avg_overdue_pct
        FROM region_consumption rc
        JOIN region_billing rb ON rc.region = rb.region
        ORDER BY rc.total_kwh DESC;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 3. Tariff Analysis
    # ------------------------------------------------------------------

    def tariff_analysis(self) -> list[dict[str, Any]]:
        """Analyse tariff effectiveness and usage patterns.

        Returns:
            List of dicts with keys:
            - tariff_name, rate_type, price_per_kwh, standing_charge
            - clients_on_tariff
            - total_kwh_consumed, total_revenue_gbp
            - effective_rate (revenue / kwh — shows actual cost per kWh
              including standing charges)
            - avg_monthly_bill_gbp
        """
        sql = """
        WITH tariff_consumption AS (
            SELECT
                t.tariff_key,
                t.tariff_name,
                t.rate_type,
                t.price_per_kwh,
                t.standing_charge,
                COUNT(DISTINCT f.client_key)       AS clients_on_tariff,
                ROUND(SUM(f.kwh_consumed), 2)      AS total_kwh_consumed
            FROM dim_tariff t
            JOIN fact_energy_consumption f ON t.tariff_key = f.tariff_key
            GROUP BY t.tariff_key
        ),
        tariff_billing AS (
            SELECT
                b.tariff_key,
                ROUND(SUM(b.total_charge_gbp), 2)  AS total_revenue_gbp,
                ROUND(AVG(b.total_charge_gbp), 2)   AS avg_monthly_bill_gbp
            FROM fact_billing b
            GROUP BY b.tariff_key
        )
        SELECT
            tc.tariff_name,
            tc.rate_type,
            tc.price_per_kwh,
            tc.standing_charge,
            tc.clients_on_tariff,
            tc.total_kwh_consumed,
            tb.total_revenue_gbp,
            ROUND(tb.total_revenue_gbp / tc.total_kwh_consumed, 4) AS effective_rate,
            tb.avg_monthly_bill_gbp
        FROM tariff_consumption tc
        JOIN tariff_billing tb ON tc.tariff_key = tb.tariff_key
        ORDER BY tb.total_revenue_gbp DESC;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 4. Executive Summary
    # ------------------------------------------------------------------

    def executive_summary(self) -> dict[str, Any]:
        """Generate high-level KPIs for the entire energy platform.

        Returns:
            Dict with keys:
            - total_clients, total_meters, total_tariffs
            - total_kwh_consumed, avg_daily_kwh_platform
            - total_revenue_gbp, avg_revenue_per_client
            - overall_paid_pct, overall_overdue_pct
            - data_period_start, data_period_end
            - regions_served
        """
        summary: dict[str, Any] = {}

        # Client / meter / tariff counts
        counts = self._query_one("""
            SELECT
                (SELECT COUNT(*) FROM dim_client)  AS total_clients,
                (SELECT COUNT(*) FROM dim_meter)   AS total_meters,
                (SELECT COUNT(*) FROM dim_tariff)  AS total_tariffs
        """)
        summary.update(counts)

        # Consumption KPIs
        consumption = self._query_one("""
            SELECT
                ROUND(SUM(kwh_consumed), 2) AS total_kwh_consumed,
                ROUND(SUM(kwh_consumed) / COUNT(DISTINCT date_key), 2) AS avg_daily_kwh_platform
            FROM fact_energy_consumption
        """)
        summary.update(consumption)

        # Revenue KPIs
        revenue = self._query_one("""
            SELECT
                ROUND(SUM(total_charge_gbp), 2) AS total_revenue_gbp,
                COUNT(*) AS total_bills,
                SUM(CASE WHEN payment_status = 'paid'    THEN 1 ELSE 0 END) AS paid_bills,
                SUM(CASE WHEN payment_status = 'overdue' THEN 1 ELSE 0 END) AS overdue_bills
            FROM fact_billing
        """)
        total_bills = revenue.get("total_bills", 1) or 1
        summary["total_revenue_gbp"] = revenue.get("total_revenue_gbp", 0)
        summary["avg_revenue_per_client"] = round(
            summary["total_revenue_gbp"] / max(summary.get("total_clients", 1), 1), 2
        )
        summary["overall_paid_pct"] = round(
            revenue.get("paid_bills", 0) * 100.0 / total_bills, 1
        )
        summary["overall_overdue_pct"] = round(
            revenue.get("overdue_bills", 0) * 100.0 / total_bills, 1
        )

        # Date range
        date_range = self._query_one("""
            SELECT
                MIN(full_date) AS data_period_start,
                MAX(full_date) AS data_period_end
            FROM dim_date
        """)
        summary.update(date_range)

        # Regions served
        regions = self._query("SELECT DISTINCT region FROM dim_client ORDER BY region")
        summary["regions_served"] = [r["region"] for r in regions]

        return summary
