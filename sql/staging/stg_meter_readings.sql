-- Staging: Clean and deduplicate meter readings
CREATE TABLE IF NOT EXISTS stg_meter_readings_clean AS
WITH deduplicated AS (
    SELECT *,
        ROW_NUMBER() OVER (PARTITION BY meter_id, timestamp ORDER BY reading_id DESC) AS rn
    FROM {{ ref('stg_meter_readings') }}
    WHERE quality_flag != 'INVALID'
      AND kwh_reading IS NOT NULL
)
SELECT
    reading_id,
    meter_id,
    timestamp,
    CAST(kwh_reading AS REAL) AS kwh_reading,
    quality_flag
FROM deduplicated
WHERE rn = 1;
