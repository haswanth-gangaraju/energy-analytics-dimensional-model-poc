-- Staging: Clean client accounts - standardise region names, validate required fields
CREATE TABLE IF NOT EXISTS stg_client_accounts_clean AS
SELECT
    account_id,
    TRIM(client_name) AS client_name,
    CASE
        WHEN UPPER(region) IN ('UK', 'UNITED KINGDOM', 'GB') THEN 'UK'
        WHEN UPPER(region) IN ('AU', 'AUSTRALIA', 'AUS') THEN 'Australia'
        WHEN UPPER(region) IN ('JP', 'JAPAN', 'JPN') THEN 'Japan'
        ELSE UPPER(region)
    END AS region,
    country,
    signup_date,
    tariff_id
FROM {{ ref('stg_client_accounts') }}
WHERE client_name IS NOT NULL
  AND signup_date IS NOT NULL;
