-- Bronze Layer: Orders Data Ingestion and Validation
-- Validation logic is defined ONCE in orders_validated, then split into clean/quarantine

-- Raw orders data ingested from JSON files using Auto Loader
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.orders_raw
  COMMENT "Raw orders data ingested from JSON files"
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false  -- Prevent accidental full refreshes
  )
AS
SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file
FROM STREAM read_files( -- Incrementally process new files with Auto Loader
  "${source}/orders",  -- Uses the 'source' configuration variable from pipeline settings
  format => 'json'
);


-- Intermediate validation layer - defines validation rules ONCE
-- Both orders_clean (silver) and orders_quarantine read from this table
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.orders_validated
  COMMENT "Order records with validation flags - source for clean and quarantine tables"
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT
  *,
  -- Parse timestamp for validation
  timestamp(order_timestamp) AS parsed_order_timestamp,

  -- Validation flag: true if ALL conditions pass
  (
    customer_id IS NOT NULL
    AND timestamp(order_timestamp) > "2020-01-01"
  ) AS is_valid,

  -- Collect all validation errors for quarantine analysis
  ARRAY_COMPACT(ARRAY(
    CASE WHEN customer_id IS NULL THEN 'missing_customer_id' END,
    CASE WHEN NOT (timestamp(order_timestamp) > "2020-01-01") THEN 'invalid_timestamp' END
  )) AS validation_errors
FROM STREAM ${catalog}.${bronze_schema}.orders_raw;
