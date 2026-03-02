"""
Advanced SQL Query Engine for Energy Analytics.

Demonstrates key SQL techniques expected of an Analytics Engineer:
- Window functions (RANK, AVG OVER, LAG)
- Common Table Expressions (CTEs)
- Multi-CTE chains with final aggregation
- CASE expressions for business-rule classification

All queries run against the star schema in SQLite and return results as
lists of dicts for easy consumption by the Rich-based UI or reporting
layer.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


class QueryEngine:
    """Executes advanced analytical queries against the energy data warehouse.

    Args:
        db_path: Filesystem path to the SQLite database.
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Execute *sql* and return every row as a dict.

        Args:
            sql: The SQL statement to execute.
            params: Bind parameters for the query.

        Returns:
            List of dicts with column-name keys.
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 1. Window function: RANK clients by quarterly consumption
    # ------------------------------------------------------------------

    def client_consumption_ranking(self) -> list[dict[str, Any]]:
        """Rank clients by total energy consumption per quarter.

        **SQL technique:** ``RANK() OVER (PARTITION BY ... ORDER BY ...)``

        The query partitions consumption by calendar quarter and ranks
        each client within that partition by descending total kWh.  This
        is useful for identifying top-consuming clients each quarter and
        spotting seasonal shifts in the leaderboard.

        Returns:
            List of dicts with keys: quarter, year, client_name,
            total_kwh, consumption_rank.
        """
        sql = """
        SELECT
            d.quarter,
            d.year,
            c.client_name,
            ROUND(SUM(f.kwh_consumed), 2)  AS total_kwh,
            RANK() OVER (
                PARTITION BY d.year, d.quarter
                ORDER BY SUM(f.kwh_consumed) DESC
            ) AS consumption_rank
        FROM fact_energy_consumption f
        JOIN dim_date   d ON f.date_key   = d.date_key
        JOIN dim_client c ON f.client_key = c.client_key
        GROUP BY d.year, d.quarter, c.client_name
        ORDER BY d.year, d.quarter, consumption_rank;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 2. Window function: rolling 7-day average consumption
    # ------------------------------------------------------------------

    def rolling_average_consumption(
        self,
        client_id: str,
        window_days: int = 7,
    ) -> list[dict[str, Any]]:
        """Compute a rolling average of daily consumption for a client.

        **SQL technique:** ``AVG() OVER (ORDER BY ... ROWS BETWEEN N PRECEDING AND CURRENT ROW)``

        The window frame looks back *window_days - 1* preceding rows plus
        the current row to produce a moving average.  This smooths out
        day-to-day noise and reveals underlying consumption trends —
        critical for demand forecasting.

        Args:
            client_id: The client identifier (e.g. ``"CLT-001"``).
            window_days: Size of the rolling window in days (default 7).

        Returns:
            List of dicts with keys: full_date, daily_kwh,
            rolling_avg_kwh.
        """
        preceding = window_days - 1
        sql = f"""
        WITH daily AS (
            SELECT
                d.full_date,
                ROUND(SUM(f.kwh_consumed), 2) AS daily_kwh
            FROM fact_energy_consumption f
            JOIN dim_date   d ON f.date_key   = d.date_key
            JOIN dim_client c ON f.client_key = c.client_key
            WHERE c.client_id = ?
            GROUP BY d.full_date
        )
        SELECT
            full_date,
            daily_kwh,
            ROUND(
                AVG(daily_kwh) OVER (
                    ORDER BY full_date
                    ROWS BETWEEN {preceding} PRECEDING AND CURRENT ROW
                ), 2
            ) AS rolling_avg_kwh
        FROM daily
        ORDER BY full_date;
        """
        return self._query(sql, (client_id,))

    # ------------------------------------------------------------------
    # 3. CTE: peak vs off-peak ratio per client
    # ------------------------------------------------------------------

    def peak_vs_offpeak_ratio(self) -> list[dict[str, Any]]:
        """Calculate the peak-to-off-peak consumption ratio per client.

        **SQL technique:** Common Table Expression (CTE) with conditional
        classification.

        A CTE aggregates total peak and off-peak kWh per client, then the
        outer query computes the ratio and flags clients whose ratio
        exceeds 2.0 as *high peak dependency*.  This insight drives
        tariff optimisation and demand-response targeting.

        Returns:
            List of dicts with keys: client_name, total_peak_kwh,
            total_offpeak_kwh, peak_offpeak_ratio, dependency_flag.
        """
        sql = """
        WITH consumption_split AS (
            SELECT
                c.client_name,
                ROUND(SUM(f.peak_kwh), 2)     AS total_peak_kwh,
                ROUND(SUM(f.off_peak_kwh), 2)  AS total_offpeak_kwh
            FROM fact_energy_consumption f
            JOIN dim_client c ON f.client_key = c.client_key
            GROUP BY c.client_name
        )
        SELECT
            client_name,
            total_peak_kwh,
            total_offpeak_kwh,
            ROUND(
                CASE
                    WHEN total_offpeak_kwh = 0 THEN NULL
                    ELSE total_peak_kwh * 1.0 / total_offpeak_kwh
                END, 3
            ) AS peak_offpeak_ratio,
            CASE
                WHEN total_offpeak_kwh > 0
                     AND (total_peak_kwh * 1.0 / total_offpeak_kwh) > 2.0
                THEN 'high peak dependency'
                ELSE 'normal'
            END AS dependency_flag
        FROM consumption_split
        ORDER BY peak_offpeak_ratio DESC;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 4. Window function: month-over-month revenue growth
    # ------------------------------------------------------------------

    def revenue_growth_mom(self) -> list[dict[str, Any]]:
        """Compute month-over-month revenue growth per client.

        **SQL technique:** ``LAG() OVER (PARTITION BY ... ORDER BY ...)``

        The query uses LAG to compare each month's total billing with the
        previous month for the same client.  Growth percentage reveals
        revenue trends and seasonality effects on billing.

        Returns:
            List of dicts with keys: client_name, year, month,
            monthly_revenue, prev_month_revenue, growth_pct.
        """
        sql = """
        WITH monthly_rev AS (
            SELECT
                c.client_name,
                c.client_key,
                d.year,
                d.month,
                ROUND(SUM(b.total_charge_gbp), 2) AS monthly_revenue
            FROM fact_billing b
            JOIN dim_date   d ON b.date_key   = d.date_key
            JOIN dim_client c ON b.client_key = c.client_key
            GROUP BY c.client_key, d.year, d.month
        )
        SELECT
            client_name,
            year,
            month,
            monthly_revenue,
            LAG(monthly_revenue) OVER (
                PARTITION BY client_key
                ORDER BY year, month
            ) AS prev_month_revenue,
            ROUND(
                CASE
                    WHEN LAG(monthly_revenue) OVER (
                        PARTITION BY client_key ORDER BY year, month
                    ) IS NULL THEN NULL
                    WHEN LAG(monthly_revenue) OVER (
                        PARTITION BY client_key ORDER BY year, month
                    ) = 0 THEN NULL
                    ELSE (
                        (monthly_revenue - LAG(monthly_revenue) OVER (
                            PARTITION BY client_key ORDER BY year, month
                        )) * 100.0
                        / LAG(monthly_revenue) OVER (
                            PARTITION BY client_key ORDER BY year, month
                        )
                    )
                END, 2
            ) AS growth_pct
        FROM monthly_rev
        ORDER BY client_name, year, month;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 5. CTE + CASE: client billing health classification
    # ------------------------------------------------------------------

    def client_billing_health(self) -> list[dict[str, Any]]:
        """Categorise clients by payment health based on overdue ratio.

        **SQL technique:** CTE with CASE expression for business-rule
        classification.

        The CTE computes each client's total bills and overdue count.
        The outer query derives an overdue ratio and classifies clients:
        - *excellent*: 0 % overdue
        - *good*: 1-10 % overdue
        - *at_risk*: 11-25 % overdue
        - *critical*: > 25 % overdue

        Returns:
            List of dicts with keys: client_name, total_bills,
            overdue_count, overdue_ratio_pct, health_category.
        """
        sql = """
        WITH billing_stats AS (
            SELECT
                c.client_name,
                COUNT(*)                                          AS total_bills,
                SUM(CASE WHEN b.payment_status = 'overdue' THEN 1 ELSE 0 END) AS overdue_count
            FROM fact_billing b
            JOIN dim_client c ON b.client_key = c.client_key
            GROUP BY c.client_name
        )
        SELECT
            client_name,
            total_bills,
            overdue_count,
            ROUND(overdue_count * 100.0 / total_bills, 1) AS overdue_ratio_pct,
            CASE
                WHEN overdue_count = 0 THEN 'excellent'
                WHEN overdue_count * 100.0 / total_bills <= 10 THEN 'good'
                WHEN overdue_count * 100.0 / total_bills <= 25 THEN 'at_risk'
                ELSE 'critical'
            END AS health_category
        FROM billing_stats
        ORDER BY overdue_ratio_pct;
        """
        return self._query(sql)

    # ------------------------------------------------------------------
    # 6. Complex CTE chain: multi-tenant performance summary
    # ------------------------------------------------------------------

    def multi_tenant_performance_summary(self) -> list[dict[str, Any]]:
        """Generate a comprehensive per-client performance scorecard.

        **SQL technique:** Multi-CTE chain (3+ CTEs) with final ranking.

        Three CTEs compute independent KPIs per client:
        1. **consumption_kpis** — average daily consumption, total kWh
        2. **billing_kpis** — total revenue, average monthly bill,
           billing accuracy (energy vs total charge ratio)
        3. **payment_kpis** — paid/pending/overdue counts, payment
           timeliness score (paid% * 100)

        The final SELECT joins all three CTEs and ranks clients by a
        composite score.  This demonstrates the kind of multi-tenant
        analytics dashboard that Kaluza's platform delivers.

        Returns:
            List of dicts with keys: client_name, region,
            avg_daily_kwh, total_kwh, total_revenue_gbp,
            avg_monthly_bill_gbp, billing_accuracy_pct,
            paid_count, overdue_count, timeliness_score,
            overall_rank.
        """
        sql = """
        WITH consumption_kpis AS (
            SELECT
                c.client_key,
                c.client_name,
                c.region,
                ROUND(AVG(daily_total.daily_kwh), 2)  AS avg_daily_kwh,
                ROUND(SUM(daily_total.daily_kwh), 2)  AS total_kwh
            FROM dim_client c
            JOIN (
                SELECT
                    client_key,
                    date_key,
                    SUM(kwh_consumed) AS daily_kwh
                FROM fact_energy_consumption
                GROUP BY client_key, date_key
            ) daily_total ON c.client_key = daily_total.client_key
            GROUP BY c.client_key
        ),
        billing_kpis AS (
            SELECT
                b.client_key,
                ROUND(SUM(b.total_charge_gbp), 2)                       AS total_revenue_gbp,
                ROUND(AVG(b.total_charge_gbp), 2)                       AS avg_monthly_bill_gbp,
                ROUND(
                    SUM(b.energy_charge_gbp) * 100.0 / SUM(b.total_charge_gbp), 1
                )                                                        AS billing_accuracy_pct
            FROM fact_billing b
            GROUP BY b.client_key
        ),
        payment_kpis AS (
            SELECT
                b.client_key,
                SUM(CASE WHEN b.payment_status = 'paid'    THEN 1 ELSE 0 END) AS paid_count,
                SUM(CASE WHEN b.payment_status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                SUM(CASE WHEN b.payment_status = 'overdue' THEN 1 ELSE 0 END) AS overdue_count,
                ROUND(
                    SUM(CASE WHEN b.payment_status = 'paid' THEN 1 ELSE 0 END)
                    * 100.0 / COUNT(*), 1
                ) AS timeliness_score
            FROM fact_billing b
            GROUP BY b.client_key
        )
        SELECT
            ck.client_name,
            ck.region,
            ck.avg_daily_kwh,
            ck.total_kwh,
            bk.total_revenue_gbp,
            bk.avg_monthly_bill_gbp,
            bk.billing_accuracy_pct,
            pk.paid_count,
            pk.overdue_count,
            pk.timeliness_score,
            RANK() OVER (
                ORDER BY pk.timeliness_score DESC, bk.total_revenue_gbp DESC
            ) AS overall_rank
        FROM consumption_kpis ck
        JOIN billing_kpis  bk ON ck.client_key = bk.client_key
        JOIN payment_kpis  pk ON ck.client_key = pk.client_key
        ORDER BY overall_rank;
        """
        return self._query(sql)
