# LSDP SQL Reference

## Streaming Table

```sql
CREATE OR REFRESH STREAMING TABLE table_name
[(
  column_name data_type [CONSTRAINT constraint_name EXPECT (condition) [ON VIOLATION action]]
  [, ...]
)]
[COMMENT "description"]
[TBLPROPERTIES (key = value [, ...])]
AS SELECT ...
```

**With Auto Loader:**
```sql
CREATE OR REFRESH STREAMING TABLE raw_orders
AS SELECT * FROM STREAM read_files(
  "/Volumes/catalog/schema/volume/orders/",
  format => "json"
)
```

**From existing streaming table:**
```sql
CREATE OR REFRESH STREAMING TABLE silver_orders
AS SELECT
  order_id,
  customer_id,
  CAST(amount AS DECIMAL(10,2)) as amount
FROM STREAM(bronze_orders)
WHERE order_id IS NOT NULL
```

**Key:** Use `STREAM()` or `STREAM read_files()` for streaming source.

## Materialized View

```sql
CREATE OR REFRESH MATERIALIZED VIEW view_name
[(
  column_name data_type [CONSTRAINT constraint_name EXPECT (condition) [ON VIOLATION action]]
  [, ...]
)]
[COMMENT "description"]
[TBLPROPERTIES (key = value [, ...])]
AS SELECT ...
```

**Example:**
```sql
CREATE OR REFRESH MATERIALIZED VIEW daily_sales
AS SELECT
  DATE(order_date) as sale_date,
  SUM(amount) as total_amount,
  COUNT(*) as order_count
FROM silver_orders
GROUP BY DATE(order_date)
```

**Note:** No `STREAM` keyword - uses batch semantics.

## Flows

**Create standalone flow:**
```sql
CREATE FLOW flow_name
AS INSERT INTO target_table BY NAME
SELECT * FROM STREAM(source_table)
```

**Multiple flows to single target:**
```sql
CREATE OR REFRESH STREAMING TABLE all_events;

CREATE FLOW flow_web AS INSERT INTO all_events BY NAME
SELECT * FROM STREAM(web_events);

CREATE FLOW flow_mobile AS INSERT INTO all_events BY NAME
SELECT * FROM STREAM(mobile_events);
```

**One-time insert (backfill):**
```sql
INSERT INTO target_table ONCE BY NAME
SELECT * FROM historical_data
```

## AUTO CDC (Change Data Capture)

```sql
CREATE OR REFRESH STREAMING TABLE target_table;

CREATE FLOW cdc_flow AS AUTO CDC INTO target_table
FROM STREAM(cdc_source)
KEYS (primary_key_column [, ...])
SEQUENCE BY sequence_column
[APPLY AS DELETE WHEN condition]
[APPLY AS TRUNCATE WHEN condition]
[COLUMNS * | column_list]
[COLUMNS * EXCEPT (column_list)]
STORED AS SCD TYPE 1 | 2
[TRACK HISTORY ON column_list | * | * EXCEPT (column_list)]
```

**SCD Type 1 (overwrite):**
```sql
CREATE FLOW users_cdc AS AUTO CDC INTO users
FROM STREAM(users_changes)
KEYS (user_id)
SEQUENCE BY updated_at
APPLY AS DELETE WHEN operation = 'DELETE'
COLUMNS * EXCEPT (operation, updated_at)
STORED AS SCD TYPE 1
```

**SCD Type 2 (history):**
```sql
CREATE FLOW users_cdc AS AUTO CDC INTO users
FROM STREAM(users_changes)
KEYS (user_id)
SEQUENCE BY updated_at
STORED AS SCD TYPE 2
TRACK HISTORY ON name, email
```

## Data Quality Constraints

```sql
CREATE OR REFRESH STREAMING TABLE validated_orders (
  CONSTRAINT valid_order_id EXPECT (order_id IS NOT NULL),
  CONSTRAINT valid_amount EXPECT (amount > 0) ON VIOLATION DROP ROW,
  CONSTRAINT valid_customer EXPECT (customer_id IS NOT NULL) ON VIOLATION FAIL UPDATE
)
AS SELECT * FROM STREAM(raw_orders)
```

**Actions:**
- (none) or `ON VIOLATION WARN` - Log, keep row
- `ON VIOLATION DROP ROW` - Remove invalid rows
- `ON VIOLATION FAIL UPDATE` - Stop pipeline

## read_files() Function (Auto Loader)

```sql
read_files(
  path,
  format => "json" | "csv" | "parquet" | "avro" | "text" | "binaryFile",
  [header => "true"],
  [inferSchema => "true"],
  [schema => "col1 STRING, col2 INT"],
  [option => value, ...]
)
```

**Examples:**
```sql
-- JSON with inferred schema
SELECT * FROM STREAM read_files("/path/", format => "json")

-- CSV with header
SELECT * FROM STREAM read_files("/path/", format => "csv", header => "true")

-- Parquet
SELECT * FROM STREAM read_files("/path/", format => "parquet")
```

## Pipeline Configuration Variables

Access variables defined in pipeline `configuration` section:

```sql
-- Variables from pipeline configuration
${catalog}          -- Catalog name
${bronze_schema}    -- Bronze schema name
${source}           -- Volume path for source data

-- Full table reference pattern
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.my_table
AS SELECT * FROM STREAM read_files("${source}/data", format => "json")
```

**Setting variables in bundle:**
```yaml
resources:
  pipelines:
    my_pipeline:
      configuration:
        catalog: "my_catalog"
        bronze_schema: "bronze"
        source: "/Volumes/catalog/schema/volume/raw"
```

## Source File Metadata

Track source file for lineage:

```sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.orders_raw
AS SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file
FROM STREAM read_files("${source}/orders", format => "json")
```

**Available _metadata fields:**
- `_metadata.file_path` - Full path
- `_metadata.file_name` - File name only
- `_metadata.file_size` - Size in bytes
- `_metadata.file_modification_time` - Last modified timestamp

## Table Properties

```sql
CREATE OR REFRESH STREAMING TABLE my_table
TBLPROPERTIES (
  "quality" = "bronze",                   -- Custom metadata
  "pipelines.reset.allowed" = false       -- Prevent accidental full refresh
)
AS SELECT * FROM STREAM(source)
```

**Common properties:**
- `"quality"` - Layer indicator (bronze, silver, gold, quarantine)
- `"pipelines.reset.allowed"` - Set to `false` for raw ingestion tables

## Parameters

```sql
SET param_name = 'value';

CREATE OR REFRESH MATERIALIZED VIEW filtered
AS SELECT * FROM source WHERE date > '${param_name}'
```

## Private Tables

```sql
CREATE OR REFRESH PRIVATE STREAMING TABLE internal_staging
AS SELECT * FROM STREAM(source)
```

**Note:** Private tables not accessible outside the pipeline.

## Temporary Views

```sql
CREATE TEMPORARY VIEW temp_lookup AS
SELECT id, name FROM reference_table

CREATE OR REFRESH MATERIALIZED VIEW enriched
AS SELECT a.*, b.name
FROM source a
JOIN temp_lookup b ON a.id = b.id
```

## Deprecated Syntax

**Old (deprecated):**
```sql
CREATE OR REFRESH LIVE TABLE ...  -- Don't use
```

**New:**
```sql
CREATE OR REFRESH MATERIALIZED VIEW ...  -- Use this
CREATE OR REFRESH STREAMING TABLE ...    -- Or this
```
