-- Intermediate: Aggregate meter readings to daily client-level consumption with peak/off-peak split
CREATE TABLE IF NOT EXISTS int_daily_consumption AS
SELECT
    m.client_key,
    DATE(r.timestamp) AS consumption_date,
    r.meter_id,
    COUNT(*) AS reading_count,
    SUM(r.kwh_reading) AS total_kwh,
    SUM(CASE
        WHEN CAST(strftime('%H', r.timestamp) AS INTEGER) BETWEEN 7 AND 19
        THEN r.kwh_reading ELSE 0
    END) AS peak_kwh,
    SUM(CASE
        WHEN CAST(strftime('%H', r.timestamp) AS INTEGER) NOT BETWEEN 7 AND 19
        THEN r.kwh_reading ELSE 0
    END) AS off_peak_kwh
FROM stg_meter_readings_clean r
JOIN {{ ref('dim_meter') }} m ON r.meter_id = m.meter_id
GROUP BY m.client_key, DATE(r.timestamp), r.meter_id;
