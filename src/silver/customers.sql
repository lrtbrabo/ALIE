-- Silver Layer: Customer CDC Processing
-- Applies Change Data Capture (SCD Type 1) to maintain current customer state

-- Target table for CDC - maintains current state of customers
CREATE OR REFRESH STREAMING TABLE ${catalog}.${silver_schema}.customers
  COMMENT "Current state of customers (SCD Type 1)";


-- CDC Flow: Apply changes from bronze to silver
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.${silver_schema}.customers     -- Target table to maintain
FROM STREAM ${catalog}.${bronze_schema}.customers_clean      -- Source CDC events
  KEYS (customer_id)                                -- Primary key for matching records
  APPLY AS DELETE WHEN operation = 'DELETE'         -- Handle delete operations
  SEQUENCE BY timestamp_datetime                    -- Order of operations
  COLUMNS * EXCEPT (timestamp, _rescued_data, operation, processing_time, source_file)
  STORED AS SCD TYPE 1;                             -- Slowly Changing Dimension Type 1
