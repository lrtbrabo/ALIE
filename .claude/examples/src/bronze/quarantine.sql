-- Bronze Layer: Quarantine Tables
-- Captures invalid rows that fail data quality validations for review and remediation
-- Reads from *_validated tables where validation logic is defined once

-- Quarantine table for invalid customer CDC events
-- Simply filters customers_validated where is_valid = false
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.customers_quarantine
  COMMENT "Quarantined customer records that failed data quality validations"
  TBLPROPERTIES (
    "quality" = "quarantine",
    "pipelines.reset.allowed" = true
  )
AS
SELECT
  *,
  current_timestamp() AS quarantined_at
FROM STREAM ${catalog}.${bronze_schema}.customers_validated
WHERE is_valid = false;


-- Quarantine table for invalid order records
-- Simply filters orders_validated where is_valid = false
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.orders_quarantine
  COMMENT "Quarantined order records that failed data quality validations"
  TBLPROPERTIES (
    "quality" = "quarantine",
    "pipelines.reset.allowed" = true
  )
AS
SELECT
  *,
  current_timestamp() AS quarantined_at
FROM STREAM ${catalog}.${bronze_schema}.orders_validated
WHERE is_valid = false;
