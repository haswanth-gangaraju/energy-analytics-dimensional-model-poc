-- Mart: Client performance scorecard combining consumption and billing metrics
CREATE TABLE IF NOT EXISTS mart_client_performance AS
WITH consumption_stats AS (
    SELECT
        client_key,
        SUM(total_kwh) AS total_kwh,
        AVG(total_kwh) AS avg_daily_kwh,
        MAX(total_kwh) AS peak_daily_kwh,
        COUNT(DISTINCT consumption_date) AS active_days,
        SUM(peak_kwh) AS total_peak_kwh,
        SUM(off_peak_kwh) AS total_off_peak_kwh
    FROM int_daily_consumption
    GROUP BY client_key
),
billing_stats AS (
    SELECT
        client_key,
        SUM(total_charges) AS total_revenue,
        AVG(total_charges) AS avg_monthly_revenue,
        COUNT(DISTINCT billing_month) AS billing_months
    FROM int_billing_summary
    GROUP BY client_key
)
SELECT
    c.client_name,
    c.region,
    c.tier,
    c.onboarded_date,
    cs.total_kwh,
    ROUND(cs.avg_daily_kwh, 2) AS avg_daily_kwh,
    cs.peak_daily_kwh,
    cs.active_days,
    ROUND(cs.total_peak_kwh / NULLIF(cs.total_kwh, 0) * 100, 1) AS peak_dependency_pct,
    COALESCE(bs.total_revenue, 0) AS total_revenue,
    ROUND(COALESCE(bs.avg_monthly_revenue, 0), 2) AS avg_monthly_revenue,
    COALESCE(bs.billing_months, 0) AS billing_months,
    ROUND(COALESCE(bs.total_revenue, 0) / NULLIF(cs.total_kwh, 0), 4) AS revenue_per_kwh,
    RANK() OVER (ORDER BY cs.total_kwh DESC) AS consumption_rank,
    RANK() OVER (ORDER BY COALESCE(bs.total_revenue, 0) DESC) AS revenue_rank
FROM {{ ref('dim_client') }} c
LEFT JOIN consumption_stats cs ON c.client_key = cs.client_key
LEFT JOIN billing_stats bs ON c.client_key = bs.client_key
WHERE c.is_active = 1;
