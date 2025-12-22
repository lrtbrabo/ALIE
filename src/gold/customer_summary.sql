-- Gold Layer: Customer Summary
-- Aggregated customer metrics for analytics and reporting

CREATE OR REFRESH MATERIALIZED VIEW ${catalog}.${gold_schema}.customer_summary
  COMMENT "Customer summary with derived metrics"
  TBLPROPERTIES ("quality" = "gold")
AS
SELECT
  customer_id,
  name,
  state,
  city,
  -- Can add joins here with orders/status if needed
  current_timestamp() AS last_refreshed
FROM ${catalog}.${silver_schema}.customers;
