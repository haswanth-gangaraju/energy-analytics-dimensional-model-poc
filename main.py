"""
Energy Analytics Dimensional Model - CLI Entry Point
=====================================================
Provides a command-line interface for all toolkit capabilities including
schema creation, data generation, dbt-style SQL transformations, data
quality testing, advanced analytics queries, and reporting.

Usage:
    python main.py demo
    python main.py schema
    python main.py generate
    python main.py transform
    python main.py quality
    python main.py query --name client_consumption_ranking
    python main.py report
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import yaml

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
    from rich.table import Table
    from rich.text import Text
    from rich.tree import Tree
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

from src.schema_builder import create_schema, drop_schema, ALL_TABLES, INDEXES
from src.data_generator import generate_all
from src.transformation_engine import TransformationEngine
from src.query_engine import QueryEngine
from src.data_quality import DataQualityRunner
from src.analytics_reporter import AnalyticsReporter


def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    """Load configuration from YAML file.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        Parsed configuration dictionary.
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    full_path = os.path.join(script_dir, config_path)
    with open(full_path, "r") as f:
        return yaml.safe_load(f)


def get_console() -> Console:
    """Get a Rich console instance with safe encoding for Windows."""
    if HAS_RICH:
        if sys.platform == "win32":
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except (AttributeError, OSError):
                pass
        return Console(force_terminal=True)
    raise RuntimeError("The 'rich' library is required. Install with: pip install rich")


def _get_db_path(config: Dict[str, Any]) -> str:
    """Resolve the database path from configuration."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    db_rel = config.get("database", {}).get("path", "energy_analytics.db")
    return os.path.join(script_dir, db_rel)


def _get_sql_dir(config: Dict[str, Any]) -> str:
    """Resolve the SQL directory from configuration."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    sql_rel = config.get("sql", {}).get("directory", "sql")
    return os.path.join(script_dir, sql_rel)


def _count_table_columns(db_path: str, table_name: str) -> int:
    """Count the number of columns in a table."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(f"PRAGMA table_info({table_name});")
        return len(cursor.fetchall())
    finally:
        conn.close()


def _count_table_rows(db_path: str, table_name: str) -> int:
    """Count rows in a table."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(f"SELECT COUNT(*) FROM {table_name};")
        return cursor.fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        conn.close()


def _get_all_tables(db_path: str) -> List[str]:
    """Get all table names in the database."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        )
        return [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()


# Map of named queries to QueryEngine methods
QUERY_REGISTRY = {
    "client_consumption_ranking": "client_consumption_ranking",
    "peak_vs_offpeak_ratio": "peak_vs_offpeak_ratio",
    "revenue_growth_mom": "revenue_growth_mom",
    "client_billing_health": "client_billing_health",
    "multi_tenant_performance_summary": "multi_tenant_performance_summary",
}


# ============================================================================
# Demo Command - Full Showcase
# ============================================================================

def run_demo(config: Dict[str, Any]) -> None:
    """Run a full demonstration of all toolkit capabilities.

    This produces an impressive terminal walkthrough of the complete
    energy analytics pipeline from schema creation through reporting.
    """
    console = get_console()
    db_path = _get_db_path(config)
    sql_dir = _get_sql_dir(config)
    project_name = config.get("project", {}).get("name", "Energy Analytics")
    project_version = config.get("project", {}).get("version", "1.0.0")

    # --- Title Banner ---
    banner = Text()
    banner.append("ENERGY ANALYTICS DIMENSIONAL MODEL", style="bold cyan")
    banner.append("\n")
    banner.append("Multi-Tenant Star Schema for Energy Intelligence", style="dim")
    banner.append("\n\n")
    banner.append(f"Project: {project_name} v{project_version}", style="green")
    banner.append("\n")
    banner.append(
        f"Clients: 5 | "
        f"Tariffs: 3 | "
        f"Database: {os.path.basename(db_path)}",
        style="green",
    )
    console.print(Panel(banner, border_style="cyan", padding=(1, 2)))
    console.print()

    # Track totals for final summary
    total_tables_created = 0
    total_indexes_created = 0
    total_rows_generated = 0
    total_transforms_run = 0
    total_quality_tests = 0
    quality_passed = 0
    quality_failed = 0

    # =====================================================================
    # PHASE 1: Schema Creation
    # =====================================================================
    console.print(Panel(
        "[bold yellow]PHASE 1: Star Schema Creation[/bold yellow]\n"
        "[dim]Building dimension, fact, and staging tables[/dim]",
        border_style="yellow",
    ))

    # Drop existing to start fresh
    drop_schema(db_path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Creating star schema...", total=len(ALL_TABLES) + len(INDEXES))

        create_schema(db_path)

        # Simulate per-table progress
        for i, _ in enumerate(ALL_TABLES):
            progress.update(task, advance=1)
            time.sleep(0.08)
        for _ in INDEXES:
            progress.update(task, advance=1)
            time.sleep(0.03)

    # Show schema table
    schema_table = Table(
        title="Star Schema Tables Created",
        box=box.ROUNDED,
        border_style="yellow",
    )
    schema_table.add_column("Table", style="bold")
    schema_table.add_column("Type", style="dim")
    schema_table.add_column("Columns", justify="right")

    table_types = {
        "dim_client": "Dimension", "dim_date": "Dimension",
        "dim_tariff": "Dimension", "dim_meter": "Dimension",
        "fact_energy_consumption": "Fact", "fact_billing": "Fact",
        "stg_meter_readings": "Staging", "stg_billing_events": "Staging",
        "stg_client_accounts": "Staging",
    }

    for tbl_name, tbl_type in table_types.items():
        cols = _count_table_columns(db_path, tbl_name)
        type_style = {
            "Dimension": "cyan", "Fact": "green", "Staging": "yellow",
        }.get(tbl_type, "white")
        schema_table.add_row(
            tbl_name,
            f"[{type_style}]{tbl_type}[/{type_style}]",
            str(cols),
        )
        total_tables_created += 1

    total_indexes_created = len(INDEXES)
    console.print(schema_table)
    console.print(
        f"\n  [dim]Tables: {total_tables_created} | "
        f"Indexes: {total_indexes_created}[/dim]\n"
    )

    # Show schema as tree
    schema_tree = Tree("[bold yellow]Dimensional Model[/bold yellow]")
    dim_branch = schema_tree.add("[cyan]Dimensions[/cyan]")
    dim_branch.add("dim_client  (client_key, client_id, region, tier, ...)")
    dim_branch.add("dim_date    (date_key, full_date, quarter, is_weekend, ...)")
    dim_branch.add("dim_tariff  (tariff_key, tariff_id, rate_type, price_per_kwh, ...)")
    dim_branch.add("dim_meter   (meter_key, meter_id, client_key, meter_type, ...)")
    fact_branch = schema_tree.add("[green]Facts[/green]")
    fact_branch.add("fact_energy_consumption  (date_key, client_key, meter_key, kwh_consumed, ...)")
    fact_branch.add("fact_billing            (date_key, client_key, tariff_key, total_charge_gbp, ...)")
    stg_branch = schema_tree.add("[yellow]Staging[/yellow]")
    stg_branch.add("stg_meter_readings   (meter_id, timestamp, kwh_reading, quality_flag)")
    stg_branch.add("stg_billing_events   (client_id, event_date, amount, event_type)")
    stg_branch.add("stg_client_accounts  (client_name, region, country, tariff_id)")
    console.print(schema_tree)
    console.print()

    # =====================================================================
    # PHASE 2: Data Generation
    # =====================================================================
    console.print(Panel(
        "[bold blue]PHASE 2: Synthetic Data Generation[/bold blue]\n"
        "[dim]Generating smart meter readings, billing events, and client accounts[/dim]",
        border_style="blue",
    ))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating synthetic data...", total=None)
        gen_stats = generate_all(db_path)
        progress.update(task, completed=True)

    # Show data generation results
    gen_table = Table(
        title="Data Generated",
        box=box.ROUNDED,
        border_style="blue",
    )
    gen_table.add_column("Table", style="bold")
    gen_table.add_column("Rows", justify="right", style="green")
    gen_table.add_column("Description", style="dim")

    gen_descriptions = {
        "dim_client": "Energy provider client accounts",
        "dim_date": "Calendar dimension for 2024",
        "dim_tariff": "Energy tariff rate cards",
        "dim_meter": "Smart meter installations",
        "fact_energy_consumption": "Daily consumption per meter",
        "fact_billing": "Monthly billing records",
        "stg_meter_readings": "Half-hourly smart meter readings (raw)",
        "stg_billing_events": "Billing charge events (raw)",
        "stg_client_accounts": "Raw client account records",
    }

    for tbl_name, desc in gen_descriptions.items():
        rows = gen_stats.get(tbl_name, 0)
        gen_table.add_row(tbl_name, f"{rows:,}", desc)
        total_rows_generated += rows

    console.print(gen_table)
    console.print(f"\n  [dim]Total rows generated: {total_rows_generated:,}[/dim]\n")

    # =====================================================================
    # PHASE 3: Staging Transformations
    # =====================================================================
    console.print(Panel(
        "[bold magenta]PHASE 3: Staging Transformations[/bold magenta]\n"
        "[dim]Cleaning, deduplicating, and standardising raw data[/dim]",
        border_style="magenta",
    ))

    engine = TransformationEngine(db_path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Running staging transforms...", total=None)
        staging_results = engine.run_staging(sql_dir)
        total_transforms_run += len(staging_results)
        progress.update(task, completed=True)

    stg_results_table = Table(
        title="Staging Layer Results",
        box=box.ROUNDED,
        border_style="magenta",
    )
    stg_results_table.add_column("SQL File", style="bold")
    stg_results_table.add_column("Rows Affected", justify="right", style="green")
    stg_results_table.add_column("Duration", justify="right", style="dim")
    stg_results_table.add_column("Status", justify="center")

    for result in staging_results:
        status = "[green]OK[/green]" if result.status == "success" else "[red]FAIL[/red]"
        stg_results_table.add_row(
            result.file_name,
            f"{result.rows_affected:,}",
            f"{result.duration_seconds:.3f}s",
            status,
        )

    console.print(stg_results_table)
    console.print()

    # =====================================================================
    # PHASE 4: Intermediate Transformations
    # =====================================================================
    console.print(Panel(
        "[bold green]PHASE 4: Intermediate Transformations[/bold green]\n"
        "[dim]Aggregating daily consumption and monthly billing summaries[/dim]",
        border_style="green",
    ))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Running intermediate transforms...", total=None)
        int_results = engine.run_intermediate(sql_dir)
        total_transforms_run += len(int_results)
        progress.update(task, completed=True)

    int_results_table = Table(
        title="Intermediate Layer Results",
        box=box.ROUNDED,
        border_style="green",
    )
    int_results_table.add_column("SQL File", style="bold")
    int_results_table.add_column("Rows Affected", justify="right", style="green")
    int_results_table.add_column("Duration", justify="right", style="dim")
    int_results_table.add_column("Status", justify="center")

    for result in int_results:
        status = "[green]OK[/green]" if result.status == "success" else "[red]FAIL[/red]"
        int_results_table.add_row(
            result.file_name,
            f"{result.rows_affected:,}",
            f"{result.duration_seconds:.3f}s",
            status,
        )

    console.print(int_results_table)
    console.print()

    # =====================================================================
    # PHASE 5: Mart Transformations
    # =====================================================================
    console.print(Panel(
        "[bold red]PHASE 5: Mart Layer - BI-Ready Tables[/bold red]\n"
        "[dim]Joining dimensions to facts for analytics-ready output[/dim]",
        border_style="red",
    ))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Running mart transforms...", total=None)
        mart_results = engine.run_mart(sql_dir)
        total_transforms_run += len(mart_results)
        progress.update(task, completed=True)

    mart_results_table = Table(
        title="Mart Layer Results",
        box=box.ROUNDED,
        border_style="red",
    )
    mart_results_table.add_column("SQL File", style="bold")
    mart_results_table.add_column("Rows Affected", justify="right", style="green")
    mart_results_table.add_column("Duration", justify="right", style="dim")
    mart_results_table.add_column("Status", justify="center")

    for result in mart_results:
        status = "[green]OK[/green]" if result.status == "success" else "[red]FAIL[/red]"
        mart_results_table.add_row(
            result.file_name,
            f"{result.rows_affected:,}",
            f"{result.duration_seconds:.3f}s",
            status,
        )

    console.print(mart_results_table)

    # Show transformation lineage tree
    lineage_tree = Tree("[bold red]Transformation Lineage[/bold red]")
    raw = lineage_tree.add("[yellow]Raw (Staging Tables)[/yellow]")
    raw.add("stg_meter_readings")
    raw.add("stg_billing_events")
    raw.add("stg_client_accounts")
    clean = lineage_tree.add("[magenta]Staging (Cleaned)[/magenta]")
    clean.add("stg_meter_readings_clean")
    clean.add("stg_billing_events_clean")
    clean.add("stg_client_accounts_clean")
    inter = lineage_tree.add("[green]Intermediate (Aggregated)[/green]")
    inter.add("int_daily_consumption")
    inter.add("int_billing_summary")
    mart = lineage_tree.add("[red]Mart (BI-Ready)[/red]")
    mart.add("mart_energy_consumption")
    mart.add("mart_billing_analytics")
    mart.add("mart_client_performance")
    console.print(lineage_tree)
    console.print()

    # =====================================================================
    # PHASE 6: Data Quality Tests
    # =====================================================================
    console.print(Panel(
        "[bold white]PHASE 6: Data Quality Testing[/bold white]\n"
        "[dim]dbt-inspired validation: not_null, unique, referential integrity, bounds[/dim]",
        border_style="white",
    ))

    quality_runner = DataQualityRunner(db_path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Running data quality tests...", total=None)
        quality_results = quality_runner.run_all_tests()
        progress.update(task, completed=True)

    quality_table = Table(
        title="Data Quality Test Results",
        box=box.ROUNDED,
        border_style="white",
    )
    quality_table.add_column("Test Type", style="bold")
    quality_table.add_column("Table")
    quality_table.add_column("Column")
    quality_table.add_column("Result", justify="center")
    quality_table.add_column("Details", style="dim")

    for qr in quality_results:
        total_quality_tests += 1
        passed = qr.get("status") == "PASS"
        if passed:
            quality_passed += 1
            result_display = "[green]PASS[/green]"
        else:
            quality_failed += 1
            result_display = "[red]FAIL[/red]"
        quality_table.add_row(
            qr.get("test", "-"),
            qr.get("table", "-"),
            qr.get("column", "-"),
            result_display,
            qr.get("details", "-"),
        )

    console.print(quality_table)
    console.print(
        f"\n  [green]Passed: {quality_passed}[/green]  "
        f"[red]Failed: {quality_failed}[/red]  "
        f"Total: {total_quality_tests}\n"
    )

    # =====================================================================
    # PHASE 7: Advanced Analytics Queries
    # =====================================================================
    console.print(Panel(
        "[bold cyan]PHASE 7: Advanced Analytics Queries[/bold cyan]\n"
        "[dim]Window functions, CTEs, running totals, and ranking[/dim]",
        border_style="cyan",
    ))

    query_engine = QueryEngine(db_path)
    query_count = 0

    # 1. Client Consumption Ranking
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Running analytics queries...", total=4)

        progress.update(task, description="Client Consumption Ranking...")
        ranking_data = query_engine.client_consumption_ranking()
        query_count += 1
        progress.update(task, advance=1)

        progress.update(task, description="Peak vs Off-Peak Ratio...")
        peak_data = query_engine.peak_vs_offpeak_ratio()
        query_count += 1
        progress.update(task, advance=1)

        progress.update(task, description="Client Billing Health...")
        billing_health = query_engine.client_billing_health()
        query_count += 1
        progress.update(task, advance=1)

        progress.update(task, description="Multi-Tenant Performance Summary...")
        perf_summary = query_engine.multi_tenant_performance_summary()
        query_count += 1
        progress.update(task, advance=1)

    # Display Client Consumption Ranking (top 10 rows)
    if ranking_data:
        rank_table = Table(
            title="Query: Client Consumption Ranking (RANK OVER)",
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
        )
        rank_table.add_column("Year")
        rank_table.add_column("Quarter")
        rank_table.add_column("Client")
        rank_table.add_column("Total kWh", justify="right")
        rank_table.add_column("Rank", justify="center")
        for row in ranking_data[:10]:
            rank_table.add_row(
                str(row.get("year", "")),
                str(row.get("quarter", "")),
                str(row.get("client_name", "")),
                f"{row.get('total_kwh', 0):,.2f}",
                str(row.get("consumption_rank", "")),
            )
        console.print(rank_table)
        console.print(f"  [dim]{len(ranking_data)} rows returned[/dim]\n")

    # Display Peak vs Off-Peak Ratio
    if peak_data:
        peak_table = Table(
            title="Query: Peak vs Off-Peak Ratio (CTE + CASE)",
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
        )
        peak_table.add_column("Client")
        peak_table.add_column("Peak kWh", justify="right")
        peak_table.add_column("Off-Peak kWh", justify="right")
        peak_table.add_column("Ratio", justify="right")
        peak_table.add_column("Flag")
        for row in peak_data:
            peak_table.add_row(
                str(row.get("client_name", "")),
                f"{row.get('total_peak_kwh', 0):,.2f}",
                f"{row.get('total_offpeak_kwh', 0):,.2f}",
                str(row.get("peak_offpeak_ratio", "-")),
                str(row.get("dependency_flag", "")),
            )
        console.print(peak_table)
        console.print(f"  [dim]{len(peak_data)} rows returned[/dim]\n")

    # Display Client Billing Health
    if billing_health:
        bh_table = Table(
            title="Query: Client Billing Health (CTE + CASE Classification)",
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
        )
        bh_table.add_column("Client")
        bh_table.add_column("Total Bills", justify="right")
        bh_table.add_column("Overdue", justify="right")
        bh_table.add_column("Overdue %", justify="right")
        bh_table.add_column("Health")
        for row in billing_health:
            health = row.get("health_category", "")
            h_style = {"excellent": "green", "good": "green", "at_risk": "yellow", "critical": "red"}.get(health, "white")
            bh_table.add_row(
                str(row.get("client_name", "")),
                str(row.get("total_bills", 0)),
                str(row.get("overdue_count", 0)),
                f"{row.get('overdue_ratio_pct', 0):.1f}%",
                f"[{h_style}]{health}[/{h_style}]",
            )
        console.print(bh_table)
        console.print(f"  [dim]{len(billing_health)} rows returned[/dim]\n")

    # Display Multi-Tenant Performance Summary
    if perf_summary:
        perf_table = Table(
            title="Query: Multi-Tenant Performance (3-CTE Chain + RANK)",
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
        )
        perf_table.add_column("Client")
        perf_table.add_column("Region")
        perf_table.add_column("Avg Daily kWh", justify="right")
        perf_table.add_column("Revenue GBP", justify="right")
        perf_table.add_column("Timeliness", justify="right")
        perf_table.add_column("Rank", justify="center")
        for row in perf_summary:
            perf_table.add_row(
                str(row.get("client_name", "")),
                str(row.get("region", "")),
                f"{row.get('avg_daily_kwh', 0):,.2f}",
                f"{row.get('total_revenue_gbp', 0):,.2f}",
                f"{row.get('timeliness_score', 0):.1f}%",
                str(row.get("overall_rank", "")),
            )
        console.print(perf_table)
        console.print(f"  [dim]{len(perf_summary)} rows returned[/dim]\n")

    console.print(
        f"  [dim]Queries executed: {query_count} | "
        f"Techniques: Window Functions, CTEs, LAG/LEAD, RANK, CASE[/dim]\n"
    )

    # =====================================================================
    # PHASE 8: Client Performance Report
    # =====================================================================
    console.print(Panel(
        "[bold green]PHASE 8: Client Performance Report[/bold green]\n"
        "[dim]Executive summary across all energy provider clients[/dim]",
        border_style="green",
    ))

    reporter = AnalyticsReporter(db_path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating analytics report...", total=3)

        progress.update(task, description="Executive summary...")
        exec_summary = reporter.executive_summary()
        progress.update(task, advance=1)

        progress.update(task, description="Client performance...")
        client_perf = reporter.client_performance_report()
        progress.update(task, advance=1)

        progress.update(task, description="Regional comparison...")
        regional = reporter.regional_comparison()
        progress.update(task, advance=1)

    # Executive summary
    if exec_summary:
        exec_table = Table(
            title="Executive Summary",
            box=box.ROUNDED,
            border_style="green",
        )
        exec_table.add_column("Metric", style="bold")
        exec_table.add_column("Value", justify="right", style="green")

        display_keys = [
            ("total_clients", "Total Clients"),
            ("total_meters", "Total Meters"),
            ("total_tariffs", "Total Tariffs"),
            ("total_kwh_consumed", "Total kWh Consumed"),
            ("avg_daily_kwh_platform", "Avg Daily kWh (Platform)"),
            ("total_revenue_gbp", "Total Revenue (GBP)"),
            ("avg_revenue_per_client", "Avg Revenue per Client"),
            ("overall_paid_pct", "Payment Rate (%)"),
            ("overall_overdue_pct", "Overdue Rate (%)"),
            ("data_period_start", "Data Period Start"),
            ("data_period_end", "Data Period End"),
        ]
        for key, label in display_keys:
            val = exec_summary.get(key, "-")
            if isinstance(val, float):
                display_val = f"{val:,.2f}"
            elif isinstance(val, list):
                display_val = ", ".join(str(v) for v in val)
            else:
                display_val = str(val)
            exec_table.add_row(label, display_val)

        regions = exec_summary.get("regions_served", [])
        if regions:
            exec_table.add_row("Regions Served", ", ".join(regions))

        console.print(exec_table)
        console.print()

    # Client performance breakdown
    if client_perf:
        cp_table = Table(
            title="Client Performance Scorecard",
            box=box.ROUNDED,
            border_style="green",
        )
        cp_table.add_column("Client", style="bold")
        cp_table.add_column("Region")
        cp_table.add_column("Tier")
        cp_table.add_column("Total kWh", justify="right")
        cp_table.add_column("Avg Daily kWh", justify="right")
        cp_table.add_column("Revenue GBP", justify="right")
        cp_table.add_column("Paid %", justify="right")
        cp_table.add_column("Meters", justify="center")

        for cp in client_perf:
            cp_table.add_row(
                str(cp.get("client_name", "-")),
                str(cp.get("region", "-")),
                str(cp.get("tier", "-")),
                f"{cp.get('total_kwh', 0):,.2f}",
                f"{cp.get('avg_daily_kwh', 0):,.2f}",
                f"{cp.get('total_revenue_gbp', 0):,.2f}",
                f"{cp.get('paid_pct', 0):.1f}%",
                str(cp.get("meter_count", 0)),
            )

        console.print(cp_table)
        console.print()

    # Regional breakdown
    if regional:
        reg_table = Table(
            title="Regional Comparison",
            box=box.ROUNDED,
            border_style="green",
        )
        reg_table.add_column("Region", style="bold")
        reg_table.add_column("Clients", justify="right")
        reg_table.add_column("Total kWh", justify="right")
        reg_table.add_column("Avg kWh/Client", justify="right")
        reg_table.add_column("Revenue GBP", justify="right")
        reg_table.add_column("Overdue %", justify="right")

        for rg in regional:
            reg_table.add_row(
                str(rg.get("region", "-")),
                str(rg.get("client_count", 0)),
                f"{rg.get('total_kwh', 0):,.2f}",
                f"{rg.get('avg_kwh_per_client', 0):,.2f}",
                f"{rg.get('total_revenue_gbp', 0):,.2f}",
                f"{rg.get('avg_overdue_pct', 0):.1f}%",
            )

        console.print(reg_table)
        console.print()

    # =====================================================================
    # Final Summary
    # =====================================================================
    all_tables = _get_all_tables(db_path)
    total_db_rows = sum(_count_table_rows(db_path, t) for t in all_tables)

    summary = Text()
    summary.append("PIPELINE COMPLETE", style="bold green")
    summary.append("\n\n")
    summary.append(f"  Schema Tables:          {total_tables_created}\n")
    summary.append(f"  Performance Indexes:    {total_indexes_created}\n")
    summary.append(f"  Rows Generated:         {total_rows_generated:,}\n")
    summary.append(f"  Transformations Run:    {total_transforms_run}\n")
    summary.append(f"  Total DB Tables:        {len(all_tables)}\n")
    summary.append(f"  Total DB Rows:          {total_db_rows:,}\n")
    summary.append(f"  Quality Tests:          {quality_passed}/{total_quality_tests} passed\n")
    summary.append(f"  Analytics Queries:      {query_count}\n")
    summary.append(f"  Database:               {os.path.basename(db_path)}\n")
    console.print(Panel(summary, title="Summary", border_style="green", padding=(1, 2)))

    console.print(
        "\n[dim]Tip: Run individual commands for specific operations. "
        "Use --help for details.[/dim]\n"
    )


# ============================================================================
# Individual Subcommand Handlers
# ============================================================================

def handle_schema(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'schema' subcommand - create star schema tables."""
    console = get_console()
    db_path = _get_db_path(config)

    console.print(Panel("[bold yellow]Creating Star Schema[/bold yellow]", border_style="yellow"))

    if getattr(args, "drop", False):
        drop_schema(db_path)
        console.print("  [dim]Dropped existing tables[/dim]")

    create_schema(db_path)

    table = Table(title="Schema Created", box=box.ROUNDED)
    table.add_column("Table", style="bold")
    table.add_column("Columns", justify="right")

    for tbl_name in [
        "dim_client", "dim_date", "dim_tariff", "dim_meter",
        "fact_energy_consumption", "fact_billing",
        "stg_meter_readings", "stg_billing_events", "stg_client_accounts",
    ]:
        cols = _count_table_columns(db_path, tbl_name)
        table.add_row(tbl_name, str(cols))

    console.print(table)
    console.print(f"\n  [green]Schema created at: {db_path}[/green]\n")


def handle_generate(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'generate' subcommand - generate synthetic data."""
    console = get_console()
    db_path = _get_db_path(config)

    console.print(Panel("[bold blue]Generating Synthetic Data[/bold blue]", border_style="blue"))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating data...", total=None)
        gen_stats = generate_all(db_path)
        progress.update(task, completed=True)

    table = Table(title="Data Generated", box=box.ROUNDED)
    table.add_column("Table", style="bold")
    table.add_column("Rows", justify="right", style="green")

    for tbl, rows in gen_stats.items():
        table.add_row(tbl, f"{rows:,}")

    console.print(table)
    console.print()


def handle_transform(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'transform' subcommand - run SQL transformations."""
    console = get_console()
    db_path = _get_db_path(config)
    sql_dir = _get_sql_dir(config)

    console.print(Panel("[bold magenta]Running Transformations[/bold magenta]", border_style="magenta"))

    engine = TransformationEngine(db_path)
    layer = getattr(args, "layer", None)

    if layer:
        layers = [layer]
    else:
        layers = ["staging", "intermediate", "mart"]

    for lyr in layers:
        runner_method = {
            "staging": engine.run_staging,
            "intermediate": engine.run_intermediate,
            "mart": engine.run_mart,
        }.get(lyr)

        if runner_method:
            results = runner_method(sql_dir)
            console.print(f"\n  [bold]{lyr.title()} Layer[/bold] ({len(results)} files)")
            for r in results:
                status = "[green]OK[/green]" if r.status == "success" else "[red]FAIL[/red]"
                console.print(f"    {r.file_name}: {status} ({r.rows_affected:,} rows, {r.duration_seconds:.3f}s)")

    console.print()


def handle_quality(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'quality' subcommand - run data quality tests."""
    console = get_console()
    db_path = _get_db_path(config)

    console.print(Panel("[bold white]Data Quality Tests[/bold white]", border_style="white"))

    runner = DataQualityRunner(db_path)
    results = runner.run_all_tests()

    table = Table(title="Quality Test Results", box=box.ROUNDED)
    table.add_column("Test Type", style="bold")
    table.add_column("Table")
    table.add_column("Column")
    table.add_column("Result", justify="center")
    table.add_column("Details", style="dim")

    passed = 0
    failed = 0
    for qr in results:
        is_pass = qr.get("status") == "PASS"
        if is_pass:
            passed += 1
            result_display = "[green]PASS[/green]"
        else:
            failed += 1
            result_display = "[red]FAIL[/red]"
        table.add_row(
            qr.get("test", "-"),
            qr.get("table", "-"),
            qr.get("column", "-"),
            result_display,
            qr.get("details", "-"),
        )

    console.print(table)
    console.print(f"\n  [green]Passed: {passed}[/green]  [red]Failed: {failed}[/red]\n")


def handle_query(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'query' subcommand - run a specific analytics query."""
    console = get_console()
    db_path = _get_db_path(config)

    query_engine = QueryEngine(db_path)
    query_name = getattr(args, "name", None)

    if query_name and query_name in QUERY_REGISTRY:
        method = getattr(query_engine, QUERY_REGISTRY[query_name])
        rows = method()

        if rows:
            columns = list(rows[0].keys())
            table = Table(title=f"Query: {query_name}", box=box.ROUNDED, border_style="cyan")
            for col in columns:
                table.add_column(col)
            for row in rows[:25]:
                table.add_row(*[str(v) for v in row.values()])
            console.print(table)
            console.print(f"\n  [dim]{len(rows)} rows returned[/dim]\n")
        else:
            console.print(f"[yellow]No results for query: {query_name}[/yellow]")
    else:
        console.print("[bold]Available queries:[/bold]")
        for q in QUERY_REGISTRY:
            console.print(f"  - {q}")
        console.print(f"\n  Use: python main.py query --name <query_name>\n")


def handle_report(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    """Handle the 'report' subcommand - generate analytics report."""
    console = get_console()
    db_path = _get_db_path(config)

    console.print(Panel("[bold green]Analytics Report[/bold green]", border_style="green"))

    reporter = AnalyticsReporter(db_path)

    # Executive summary
    exec_summary = reporter.executive_summary()
    if exec_summary:
        table = Table(title="Executive Summary", box=box.ROUNDED)
        table.add_column("Metric", style="bold")
        table.add_column("Value", justify="right", style="green")
        for key, value in exec_summary.items():
            if isinstance(value, float):
                display = f"{value:,.2f}"
            elif isinstance(value, list):
                display = ", ".join(str(v) for v in value)
            else:
                display = str(value)
            table.add_row(key.replace("_", " ").title(), display)
        console.print(table)

    # Client breakdown
    clients = reporter.client_performance_report()
    if clients:
        table = Table(title="Client Performance", box=box.ROUNDED)
        table.add_column("Client", style="bold")
        table.add_column("Region")
        table.add_column("Total kWh", justify="right")
        table.add_column("Revenue GBP", justify="right")
        for cp in clients:
            table.add_row(
                str(cp.get("client_name", "-")),
                str(cp.get("region", "-")),
                f"{cp.get('total_kwh', 0):,.2f}",
                f"{cp.get('total_revenue_gbp', 0):,.2f}",
            )
        console.print(table)

    console.print()


# ============================================================================
# CLI Argument Parser
# ============================================================================

def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="energy-analytics",
        description="Energy Analytics Dimensional Model - "
                    "Multi-Tenant Star Schema Analytics Pipeline",
    )
    parser.add_argument(
        "--config", default="config.yaml",
        help="Path to configuration file (default: config.yaml)",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # demo
    subparsers.add_parser("demo", help="Run full demo - all phases end to end")

    # schema
    schema_parser = subparsers.add_parser("schema", help="Create star schema tables")
    schema_parser.add_argument("--drop", action="store_true",
                               help="Drop existing tables before creating")

    # generate
    subparsers.add_parser("generate", help="Generate synthetic energy data")

    # transform
    transform_parser = subparsers.add_parser("transform", help="Run SQL transformations")
    transform_parser.add_argument("--layer",
                                  choices=["staging", "intermediate", "mart"],
                                  help="Run transforms for a specific layer only")

    # quality
    subparsers.add_parser("quality", help="Run data quality tests")

    # query
    query_parser = subparsers.add_parser("query", help="Run an analytics query")
    query_parser.add_argument("--name", help="Query name to execute")

    # report
    subparsers.add_parser("report", help="Generate analytics report")

    return parser


def main() -> None:
    """Main CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    try:
        config = load_config(args.config)
    except FileNotFoundError:
        print(f"Error: Configuration file '{args.config}' not found.")
        sys.exit(1)
    except yaml.YAMLError as e:
        print(f"Error parsing configuration: {e}")
        sys.exit(1)

    handlers = {
        "demo": lambda a, c: run_demo(c),
        "schema": handle_schema,
        "generate": handle_generate,
        "transform": handle_transform,
        "quality": handle_quality,
        "query": handle_query,
        "report": handle_report,
    }

    handler = handlers.get(args.command)
    if handler:
        handler(args, config)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
