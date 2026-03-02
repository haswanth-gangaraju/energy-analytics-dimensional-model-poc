-- Intermediate: Summarise billing by client and month
CREATE TABLE IF NOT EXISTS int_billing_summary AS
SELECT
    c.client_key,
    strftime('%Y-%m', b.event_date) AS billing_month,
    SUM(CASE WHEN b.event_type = 'energy_charge' THEN b.amount ELSE 0 END) AS energy_charges,
    SUM(CASE WHEN b.event_type = 'standing_charge' THEN b.amount ELSE 0 END) AS standing_charges,
    SUM(b.amount) AS total_charges,
    COUNT(DISTINCT b.event_date) AS billing_events
FROM stg_billing_events_clean b
JOIN {{ ref('dim_client') }} c ON b.client_id = c.client_id
GROUP BY c.client_key, strftime('%Y-%m', b.event_date);
