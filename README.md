# Energy Analytics Dimensional Model

A proof-of-concept multi-tenant dimensional model for energy consumption and billing analytics. Built to demonstrate core competencies for Analytics Engineer roles -- star schema design, dbt-style transformation layers, data quality testing, and advanced SQL analytics.

## Architecture

```
+-----------------------------------------------------------------------------+
|                  Energy Analytics Dimensional Model                           |
+-----------------------------------------------------------------------------+
|                                                                              |
|   RAW DATA               STAGING                INTERMEDIATE       MART      |
|   (Ingestion)            (Cleaning)             (Aggregation)      (BI-Ready)|
|                                                                              |
|   +---------------+    +------------------+    +----------------+            |
|   | stg_meter     |    | stg_meter        |    | int_daily      |            |
|   | _readings     |--->| _readings_clean  |--->| _consumption   |--+         |
|   +---------------+    +------------------+    +----------------+  |         |
|                          - Deduplication                           |         |
|   +---------------+    +------------------+    +----------------+  |         |
|   | stg_billing   |    | stg_billing      |    | int_billing    |  |         |
|   | _events       |--->| _events_clean    |--->| _summary       |--+         |
|   +---------------+    +------------------+    +----------------+  |         |
|                          - Validation                              |         |
|   +---------------+    +------------------+                        |         |
|   | stg_client    |    | stg_client       |                        |         |
|   | _accounts     |--->| _accounts_clean  |                        |         |
|   +---------------+    +------------------+                        |         |
|                          - Standardisation                         |         |
|                                                                    v         |
|   DIMENSIONS                                          +--------------------+ |
|   +-----------+  +-----------+  +----------+          | mart_energy        | |
|   | dim_client|  | dim_date  |  | dim      |   JOIN   |  _consumption      | |
|   | - region  |  | - quarter |  | _tariff  |--------->| mart_billing       | |
|   | - tier    |  | - weekend |  | - rate   |          |  _analytics        | |
|   | - country |  | - holiday |  | - price  |          | mart_client        | |
|   +-----------+  +-----------+  +----------+          |  _performance      | |
|        |                                              +--------------------+ |
|   +-----------+                                                              |
|   | dim_meter |                                                              |
|   | - type    |                                                              |
|   | - firmware|                                                              |
|   +-----------+                                                              |
|                                                                              |
+----------------------------------+-------------------------------------------+
                                   |
                                   v
                   +-------------------------------+
                   |  main.py CLI                   |
                   |  - demo (full pipeline)        |
                   |  - schema / generate / transform|
                   |  - quality / query / report     |
                   +-------------------------------+
```

## Features

| Feature | Module | Description |
|---------|--------|-------------|
| Star Schema Builder | `schema_builder.py` | Creates 4 dimension tables, 2 fact tables, 3 staging tables, and 17 performance indexes in SQLite |
| Synthetic Data Generator | `data_generator.py` | Generates realistic smart meter readings (half-hourly), billing events, and client accounts for 5 multi-region clients |
| Transformation Engine | `transformation_engine.py` | Executes SQL files through staging/intermediate/mart layers with `{{ ref() }}` template resolution (dbt-inspired) |
| Advanced Query Engine | `query_engine.py` | Runs analytics queries demonstrating window functions, CTEs, running totals, RANK/DENSE_RANK, and LAG/LEAD |
| Data Quality Runner | `data_quality.py` | dbt-inspired test framework: not_null, unique, referential_integrity, accepted_values, metric_bounds |
| Analytics Reporter | `analytics_reporter.py` | Generates executive summaries, client performance scorecards, and regional breakdowns |

## Technology Stack

- **Python 3.10+** -- Core language with type hints and dataclasses
- **SQLite** -- Embedded analytics database (star schema)
- **PyYAML** -- Configuration file parsing
- **Rich** -- Terminal UI with colored output, tables, progress bars, and tree views

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd energy-analytics-dimensional-model-poc

# Create a virtual environment (recommended)
python -m venv venv
source venv/bin/activate        # Linux/macOS
venv\Scripts\activate           # Windows

# Install dependencies
pip install -r requirements.txt
```

## Usage

### Run the Full Demo

The demo command showcases the entire analytics pipeline end-to-end:

```bash
python main.py demo
```

This walks through all 8 phases:
1. **Star Schema Creation** -- dimension, fact, and staging tables with indexes
2. **Synthetic Data Generation** -- smart meter readings, billing events, client accounts
3. **Staging Transformations** -- cleaning, deduplication, standardisation
4. **Intermediate Transformations** -- daily consumption aggregation, monthly billing summaries
5. **Mart Transformations** -- BI-ready tables with all dimensions joined
6. **Data Quality Testing** -- not_null, unique, referential integrity, bounds checks
7. **Advanced Analytics Queries** -- window functions, CTEs, ranking
8. **Client Performance Report** -- executive summary and scorecards

### Individual Commands

```bash
# Create the star schema
python main.py schema
python main.py schema --drop          # Drop and recreate

# Generate synthetic data
python main.py generate

# Run SQL transformations
python main.py transform              # All layers
python main.py transform --layer staging
python main.py transform --layer intermediate
python main.py transform --layer mart

# Run data quality tests
python main.py quality

# Run a specific analytics query
python main.py query --name top_consumers
python main.py query                  # List available queries

# Generate analytics report
python main.py report
```

### Configuration

All settings are managed in `config.yaml`:

- **Clients** -- 5 energy providers across UK, Australia, and Japan
- **Tariffs** -- Fixed, variable, and time-of-use rate cards
- **Data generation** -- Date range, readings per day, random seed
- **Quality thresholds** -- Max/min kWh per reading, daily limits, freshness

## Dimensional Model

### Star Schema Design

The model follows Kimball-style star schema design with surrogate keys and conformed dimensions:

**Dimension Tables:**
- `dim_client` -- Energy provider clients with region, country, tier, and active status
- `dim_date` -- Calendar dimension with day_of_week, quarter, is_weekend, is_holiday
- `dim_tariff` -- Energy rate cards with fixed, variable, and time-of-use pricing
- `dim_meter` -- Smart meter installations linked to clients with meter type and firmware

**Fact Tables:**
- `fact_energy_consumption` -- Daily consumption metrics: kWh consumed, peak/off-peak split, reading counts
- `fact_billing` -- Billing charges: energy charge, standing charge, total, payment status

### Multi-Tenant Design

Each client represents an energy provider operating in a specific region. The model supports:
- Cross-region analytics (UK vs Australia vs Japan)
- Client tier comparisons (enterprise vs growth)
- Tariff rate type analysis (fixed vs variable vs time-of-use)

## Transformation Layers

Inspired by dbt's staging/intermediate/mart pattern:

```
Raw Staging Tables          Cleaned Staging            Intermediate            Mart (BI-Ready)
-------------------         ----------------           --------------          ---------------
stg_meter_readings    -->   stg_meter_readings_clean   int_daily_consumption   mart_energy_consumption
stg_billing_events    -->   stg_billing_events_clean   int_billing_summary     mart_billing_analytics
stg_client_accounts   -->   stg_client_accounts_clean                          mart_client_performance
```

**Staging Layer:** Deduplication (ROW_NUMBER window), NULL filtering, type casting, region standardisation

**Intermediate Layer:** Daily consumption aggregation with peak/off-peak split, monthly billing summaries with charge type breakdowns

**Mart Layer:** Full dimension joins producing analytics-ready tables with calculated fields (estimated_cost_gbp, peak_pct, mom_growth_pct, revenue_per_kwh, consumption_rank)

SQL files use `{{ ref('table_name') }}` syntax, resolved at runtime by the transformation engine.

## Data Quality

dbt-inspired data quality tests:

| Check Type | Description | Example |
|------------|-------------|---------|
| `not_null` | Column has no NULL values | dim_client.client_id is not null |
| `unique` | Column values are distinct | dim_client.client_id is unique |
| `referential_integrity` | FK values exist in parent table | dim_meter.client_key exists in dim_client |
| `accepted_values` | Column values in allowed set | dim_client.tier in (enterprise, business, residential) |
| `metric_bounds` | Numeric values within min/max range | stg_meter_readings.kwh_reading between 0 and 50 |

## Advanced SQL Techniques

The query engine demonstrates:

- **Window Functions** -- `ROW_NUMBER`, `RANK`, `DENSE_RANK`, `LAG`, `LEAD` for month-over-month comparisons
- **Common Table Expressions (CTEs)** -- Multi-step query decomposition in mart and performance queries
- **Running Totals** -- Cumulative kWh consumption with `SUM() OVER (ORDER BY ...)`
- **Peak/Off-Peak Analysis** -- CASE expressions within aggregations for time-of-use splits
- **NULLIF / COALESCE** -- Safe division and default value handling
- **Conditional Aggregation** -- `SUM(CASE WHEN ... THEN ... END)` for pivot-style reporting

## Running Tests

```bash
# Run all tests
python -m pytest tests/ -v

# Or using unittest directly
python -m unittest discover -s tests -v

# Run a specific test file
python -m unittest tests.test_schema_builder -v
python -m unittest tests.test_transformation_engine -v
python -m unittest tests.test_data_quality -v
```

## Project Structure

```
energy-analytics-dimensional-model-poc/
├── README.md                               # This file
├── requirements.txt                        # Python dependencies
├── .gitignore                              # Git ignore rules
├── LICENSE                                 # MIT License
├── config.yaml                             # Global configuration
├── main.py                                 # CLI entry point
├── src/
│   ├── __init__.py                         # Package init with version info
│   ├── schema_builder.py                   # Star schema DDL and index creation
│   ├── data_generator.py                   # Synthetic data generation for 5 clients
│   ├── transformation_engine.py            # SQL file execution with {{ ref() }} resolution
│   ├── query_engine.py                     # Advanced analytics queries
│   ├── data_quality.py                     # dbt-inspired quality test runner
│   └── analytics_reporter.py              # Executive summary and client scorecards
├── sql/
│   ├── staging/
│   │   ├── stg_meter_readings.sql          # Deduplicate and clean meter readings
│   │   ├── stg_billing_events.sql          # Validate and clean billing events
│   │   └── stg_client_accounts.sql         # Standardise regions and trim names
│   ├── intermediate/
│   │   ├── int_daily_consumption.sql       # Daily aggregation with peak/off-peak
│   │   └── int_billing_summary.sql         # Monthly billing by client
│   └── mart/
│       ├── mart_energy_consumption.sql     # Full dimension join for consumption
│       ├── mart_billing_analytics.sql      # MoM billing with LAG window function
│       └── mart_client_performance.sql     # Client scorecard with RANK and CTE
└── tests/
    ├── __init__.py
    ├── test_schema_builder.py              # Schema creation and index tests
    ├── test_transformation_engine.py       # Transform execution and ref() tests
    └── test_data_quality.py                # Quality check pass/fail tests
```

## Key Design Decisions

1. **Kimball Star Schema** -- Surrogate keys, conformed dimensions, and clear fact/dimension separation make the model intuitive for BI tools and ad-hoc SQL analysis

2. **dbt-Style Transformation Layers** -- The staging/intermediate/mart pattern with `{{ ref() }}` templates mirrors real-world dbt workflows, demonstrating understanding of modern analytics engineering

3. **Multi-Tenant by Design** -- Client dimension with region and tier enables cross-tenant and cross-region analytics, reflecting Kaluza's multi-market energy platform

4. **SQLite for Portability** -- The entire pipeline runs locally with zero infrastructure dependencies, while the SQL patterns transfer directly to Snowflake, BigQuery, or Redshift

5. **Data Quality as First-Class Concern** -- The quality runner is modelled after dbt tests, checking not_null, unique, referential integrity, accepted_values, and metric_bounds at every layer

6. **Window Functions Throughout** -- ROW_NUMBER for deduplication, LAG for month-over-month growth, RANK for client scorecards -- demonstrating fluency with analytical SQL

## License

MIT License -- see [LICENSE](LICENSE) for details.
