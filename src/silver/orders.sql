-- Silver Layer: Orders Data Transformation
-- Clean and validate orders data for downstream consumption
-- Reads from bronze.orders_validated where validation already happened

CREATE OR REFRESH STREAMING TABLE ${catalog}.${silver_schema}.orders_clean
  (
    -- Data quality expectations (should always pass since we filter by is_valid)
    CONSTRAINT valid_order_id EXPECT (order_id IS NOT NULL) ON VIOLATION FAIL UPDATE,
    CONSTRAINT all_valid EXPECT (is_valid = true)
  )
  COMMENT "Clean orders data with validated fields. Invalid rows sent to orders_quarantine."
  TBLPROPERTIES ("quality" = "silver")
AS
SELECT
  order_id,
  parsed_order_timestamp AS order_timestamp,
  customer_id,
  notifications,
  is_valid
FROM STREAM ${catalog}.${bronze_schema}.orders_validated
WHERE is_valid = true;
