-- Bronze Layer: Customer Data Ingestion and Validation
-- This file creates the raw ingestion table, validation layer, and clean table
-- Validation logic is defined ONCE in customers_validated, then split into clean/quarantine

-- Raw CDC events ingested from JSON files
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.customers_raw
  COMMENT "Raw CDC events for customer data"
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false
  )
AS
SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file
FROM STREAM read_files(
  "${source}/customers",
  format => 'json'
);


-- Intermediate validation layer - defines validation rules ONCE
-- Both customers_clean and customers_quarantine read from this table
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.customers_validated
  COMMENT "Customer records with validation flags - source for clean and quarantine tables"
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT
  *,
  -- Convert Unix timestamp to proper timestamp for sequencing
  CAST(from_unixtime(timestamp) AS timestamp) AS timestamp_datetime,

  -- Validation flag: true if ALL conditions pass
  (
    operation IS NOT NULL
    AND (name IS NOT NULL OR operation = 'DELETE')
    AND (
      (address IS NOT NULL AND city IS NOT NULL AND state IS NOT NULL AND zip_code IS NOT NULL)
      OR operation = 'DELETE'
    )
    AND (
      rlike(email, '^([a-zA-Z0-9_\\-\\.]+)@([a-zA-Z0-9_\\-\\.]+)\\.([a-zA-Z]{2,5})$')
      OR operation = 'DELETE'
    )
  ) AS is_valid,

  -- Collect all validation errors for quarantine analysis
  ARRAY_COMPACT(ARRAY(
    CASE WHEN operation IS NULL THEN 'missing_operation' END,
    CASE WHEN NOT (name IS NOT NULL OR operation = 'DELETE') THEN 'missing_name' END,
    CASE WHEN NOT (
      (address IS NOT NULL AND city IS NOT NULL AND state IS NOT NULL AND zip_code IS NOT NULL)
      OR operation = 'DELETE'
    ) THEN 'incomplete_address' END,
    CASE WHEN NOT (
      rlike(email, '^([a-zA-Z0-9_\\-\\.]+)@([a-zA-Z0-9_\\-\\.]+)\\.([a-zA-Z]{2,5})$')
      OR operation = 'DELETE'
    ) THEN 'invalid_email' END
  )) AS validation_errors
FROM STREAM ${catalog}.${bronze_schema}.customers_raw;


-- Clean table: only valid records proceed to silver layer
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.customers_clean
  (
    -- Critical validation - fail the update if violated
    CONSTRAINT valid_id EXPECT (customer_id IS NOT NULL) ON VIOLATION FAIL UPDATE,
    -- Track metrics (should always pass since we filter by is_valid)
    CONSTRAINT all_valid EXPECT (is_valid = true)
  )
  COMMENT "Validated CDC events ready for processing. Invalid rows sent to customers_quarantine."
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT * FROM STREAM ${catalog}.${bronze_schema}.customers_validated
WHERE is_valid = true;
