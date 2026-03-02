-- Mart: Final consumption mart with all dimensions joined, ready for BI
-- Note: The tariff join is simplified for POC - in production you'd join on tariff_key with date range overlap
CREATE TABLE IF NOT EXISTS mart_energy_consumption AS
SELECT
    d.full_date,
    d.month,
    d.quarter,
    d.year,
    d.is_weekend,
    c.client_name,
    c.region,
    c.country,
    c.tier AS client_tier,
    t.tariff_name,
    t.rate_type,
    t.price_per_kwh,
    dc.total_kwh,
    dc.peak_kwh,
    dc.off_peak_kwh,
    dc.reading_count,
    ROUND(dc.total_kwh * t.price_per_kwh, 2) AS estimated_cost_gbp,
    ROUND(dc.peak_kwh / NULLIF(dc.total_kwh, 0) * 100, 1) AS peak_pct
FROM int_daily_consumption dc
JOIN {{ ref('dim_client') }} c ON dc.client_key = c.client_key
JOIN {{ ref('dim_date') }} d ON dc.consumption_date = d.full_date
JOIN {{ ref('dim_meter') }} m ON dc.meter_id = m.meter_id
JOIN {{ ref('dim_tariff') }} t ON m.client_key = c.client_key;
