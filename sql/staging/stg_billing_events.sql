-- Staging: Clean billing events - remove duplicates, validate amounts > 0
CREATE TABLE IF NOT EXISTS stg_billing_events_clean AS
WITH deduplicated AS (
    SELECT *,
        ROW_NUMBER() OVER (PARTITION BY client_id, event_date, event_type ORDER BY event_id DESC) AS rn
    FROM {{ ref('stg_billing_events') }}
    WHERE amount > 0
)
SELECT
    event_id,
    client_id,
    event_date,
    CAST(amount AS REAL) AS amount,
    event_type
FROM deduplicated
WHERE rn = 1;
