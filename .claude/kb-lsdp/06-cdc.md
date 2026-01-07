# LSDP Change Data Capture (AUTO CDC)

## Overview

AUTO CDC = APIs for processing change data feeds into streaming tables.
Replaces older `APPLY CHANGES` APIs (same syntax).

**Requirements:**
- Pro or Advanced edition (or serverless)
- Target must be streaming table
- Source must be streaming source

## SCD Types

| Type | Behavior | History | Use Case |
|------|----------|---------|----------|
| SCD Type 1 | Overwrite in-place | No | Current state only |
| SCD Type 2 | Add new row, close old | Yes | Full audit trail |

### SCD Type 2 Special Columns
- `__START_AT`: When record version became active
- `__END_AT`: When record version was superseded (NULL = current)

## Python Syntax

```python
from pyspark import pipelines as dp
from pyspark.sql.functions import col, expr

# Create target table first
dp.create_streaming_table("target_table")

# Create CDC flow
dp.create_auto_cdc_flow(
    target="target_table",
    source="source_table",                    # Streaming source
    keys=["primary_key"],                     # List of key columns
    sequence_by=col("updated_at"),            # Ordering column
    apply_as_deletes=expr("op = 'DELETE'"),   # Optional: delete condition
    apply_as_truncates=expr("op = 'TRUNCATE'"), # Optional: truncate condition
    except_column_list=["op", "updated_at"],  # Optional: exclude columns
    stored_as_scd_type=1,                     # 1 or 2
    track_history_column_list=["col1", "col2"] # SCD2 only: which cols trigger new version
)
```

## SQL Syntax

```sql
-- Create target
CREATE OR REFRESH STREAMING TABLE target_table;

-- Create CDC flow
CREATE FLOW cdc_flow AS AUTO CDC INTO target_table
FROM STREAM(source_table)
KEYS (primary_key)
SEQUENCE BY updated_at
[APPLY AS DELETE WHEN op = 'DELETE']
[APPLY AS TRUNCATE WHEN op = 'TRUNCATE']
[COLUMNS * EXCEPT (op, updated_at)]
STORED AS SCD TYPE 1;
```

## Complete Examples

### SCD Type 1 (Python)

```python
dp.create_streaming_table("dim_customers")

dp.create_auto_cdc_flow(
    target="dim_customers",
    source="customers_cdc",
    keys=["customer_id"],
    sequence_by=col("change_timestamp"),
    apply_as_deletes=expr("operation = 'D'"),
    except_column_list=["operation", "change_timestamp"],
    stored_as_scd_type=1
)
```

### SCD Type 1 (SQL)

```sql
CREATE OR REFRESH STREAMING TABLE dim_customers;

CREATE FLOW customers_cdc AS AUTO CDC INTO dim_customers
FROM STREAM(customers_cdc)
KEYS (customer_id)
SEQUENCE BY change_timestamp
APPLY AS DELETE WHEN operation = 'D'
COLUMNS * EXCEPT (operation, change_timestamp)
STORED AS SCD TYPE 1;
```

### Complete CDC Example with Variables

```sql
-- Silver Layer: Customer CDC Processing
-- Target table for CDC - maintains current state
CREATE OR REFRESH STREAMING TABLE ${catalog}.${silver_schema}.customers
  COMMENT "Current state of customers (SCD Type 1)";

-- CDC Flow: Apply changes from bronze to silver
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.${silver_schema}.customers
FROM STREAM ${catalog}.${bronze_schema}.customers_clean
  KEYS (customer_id)
  APPLY AS DELETE WHEN operation = 'DELETE'
  SEQUENCE BY timestamp_datetime
  COLUMNS * EXCEPT (timestamp, _rescued_data, operation, processing_time, source_file, is_valid, validation_errors, timestamp_datetime)
  STORED AS SCD TYPE 1;
```

**Key patterns:**
- Target table created separately with `CREATE OR REFRESH STREAMING TABLE`
- Flow references source using `STREAM ${catalog}.${schema}.table`
- `COLUMNS * EXCEPT` excludes metadata and validation columns
- Use parsed timestamp column (e.g., `timestamp_datetime`) for `SEQUENCE BY`

### SCD Type 2 (Python)

```python
dp.create_streaming_table("dim_customers_history")

dp.create_auto_cdc_flow(
    target="dim_customers_history",
    source="customers_cdc",
    keys=["customer_id"],
    sequence_by=col("change_timestamp"),
    apply_as_deletes=expr("operation = 'D'"),
    except_column_list=["operation", "change_timestamp"],
    stored_as_scd_type=2,
    track_history_column_list=["name", "email", "address"]  # Only these trigger new version
)
```

### SCD Type 2 (SQL)

```sql
CREATE OR REFRESH STREAMING TABLE dim_customers_history;

CREATE FLOW customers_cdc AS AUTO CDC INTO dim_customers_history
FROM STREAM(customers_cdc)
KEYS (customer_id)
SEQUENCE BY change_timestamp
APPLY AS DELETE WHEN operation = 'D'
COLUMNS * EXCEPT (operation, change_timestamp)
STORED AS SCD TYPE 2
TRACK HISTORY ON name, email, address;
```

## Sequence Column

**Purpose:** Ensures correct ordering of changes (handles out-of-order data).

**Requirements:**
- Monotonically increasing
- Cannot be NULL
- Must be sortable type

**Multi-column sequence:**
```python
from pyspark.sql.functions import struct
sequence_by=struct("timestamp_col", "id_col")
```

```sql
SEQUENCE BY STRUCT(timestamp_col, id_col)
```

## Delete and Truncate

### Delete
Removes specific records matching the condition:
```python
apply_as_deletes=expr("operation = 'DELETE'")
```

### Truncate
Removes ALL records up to the sequence point:
```python
apply_as_truncates=expr("operation = 'TRUNCATE'")
```

Both are optional. If not specified, those operations are ignored.

## FROM SNAPSHOT (Periodic Snapshots)

For sources that provide full snapshots instead of change feeds:

```python
dp.create_streaming_table("dim_products")

dp.create_auto_cdc_from_snapshot_flow(
    target="dim_products",
    source="products_snapshot",  # Full table snapshot
    keys=["product_id"],
    stored_as_scd_type=2,
    track_history_column_list=["name", "price"]
)
```

**Use case:** Database replicas that dump full tables periodically.

## Querying SCD Type 2 Tables

### Current Records Only
```sql
SELECT * FROM dim_customers_history
WHERE __END_AT IS NULL
```

### Point-in-Time
```sql
SELECT * FROM dim_customers_history
WHERE __START_AT <= '2024-06-01'
  AND (__END_AT IS NULL OR __END_AT > '2024-06-01')
```

### Full History for a Key
```sql
SELECT * FROM dim_customers_history
WHERE customer_id = 123
ORDER BY __START_AT
```

## Metrics

AUTO CDC captures:
- `num_upserted_rows`: Inserted or updated
- `num_deleted_rows`: Deleted

**Note:** `num_output_rows` is NOT captured for AUTO CDC.

## Reading as Change Data Feed

Target tables can be read as CDF (Runtime 15.2+):

```python
spark.readStream.format("delta") \
    .option("readChangeFeed", "true") \
    .table("dim_customers")
```

Returns `_change_type`: `insert`, `update_preimage`, `update_postimage`, `delete`

## DML on CDC Tables

Unity Catalog tables support manual DML:

```sql
-- Insert with SCD2 columns
INSERT INTO dim_customers (customer_id, name, __START_AT, __END_AT)
VALUES (999, 'Manual Insert', 100, NULL);

-- Update (be careful with __START_AT/__END_AT)
UPDATE dim_customers SET name = 'Updated' WHERE customer_id = 999;
```

**Warning:** DML cannot modify schema.

## Limitations

- Multiple AUTO CDC flows can target same table (but ONLY AUTO CDC flows)
- Cannot mix AUTO CDC flows with regular append flows on same target
- Source must be streaming (even for `once=True`)
- Identity columns not supported on CDC targets
