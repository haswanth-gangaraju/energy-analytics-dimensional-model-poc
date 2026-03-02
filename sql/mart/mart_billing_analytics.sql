-- Mart: Billing analytics with month-over-month comparisons
CREATE TABLE IF NOT EXISTS mart_billing_analytics AS
SELECT
    bs.billing_month,
    c.client_name,
    c.region,
    c.tier AS client_tier,
    bs.energy_charges,
    bs.standing_charges,
    bs.total_charges,
    bs.billing_events,
    LAG(bs.total_charges) OVER (
        PARTITION BY bs.client_key ORDER BY bs.billing_month
    ) AS prev_month_charges,
    ROUND(
        (bs.total_charges - LAG(bs.total_charges) OVER (
            PARTITION BY bs.client_key ORDER BY bs.billing_month
        )) / NULLIF(LAG(bs.total_charges) OVER (
            PARTITION BY bs.client_key ORDER BY bs.billing_month
        ), 0) * 100, 1
    ) AS mom_growth_pct
FROM int_billing_summary bs
JOIN {{ ref('dim_client') }} c ON bs.client_key = c.client_key
ORDER BY c.client_name, bs.billing_month;
