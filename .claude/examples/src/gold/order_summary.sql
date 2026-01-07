-- Gold Layer: Order Summary
-- Daily order aggregations for analytics and reporting

CREATE OR REFRESH MATERIALIZED VIEW ${catalog}.${gold_schema}.order_summary
  COMMENT "Daily order counts aggregated from silver layer"
  TBLPROPERTIES ("quality" = "gold")
AS
SELECT
  date(order_timestamp) AS order_date,
  count(*) AS total_daily_orders,
  count(DISTINCT customer_id) AS unique_customers
FROM ${catalog}.${silver_schema}.orders_clean
GROUP BY date(order_timestamp);
