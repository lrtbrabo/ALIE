# LSDP Python Reference

## Import

```python
from pyspark import pipelines as dp
```

All APIs are in `pyspark.pipelines` module.

## Decorators

### @dp.table() - Streaming Table

```python
@dp.table(
    name="optional_name",           # Default: function name
    comment="description",
    table_properties={"key": "val"},
    partition_cols=["col1", "col2"],
    cluster_by=["col1"],            # Liquid clustering
    path="/optional/path"
)
def my_streaming_table():
    return spark.readStream...      # Must return streaming DataFrame
```

**Example:**
```python
@dp.table()
def bronze_orders():
    return (spark.readStream
        .format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("cloudFiles.inferColumnTypes", "true")
        .load("/Volumes/catalog/schema/volume/orders/"))
```

### @dp.materialized_view() - Materialized View

```python
@dp.materialized_view(
    name="optional_name",
    comment="description",
    table_properties={"key": "val"},
    partition_cols=["col1"]
)
def my_materialized_view():
    return spark.read...            # Must return batch DataFrame
```

**Example:**
```python
@dp.materialized_view()
def silver_daily_sales():
    return (spark.read.table("bronze_orders")
        .groupBy("order_date")
        .agg(
            sum("amount").alias("total"),
            count("*").alias("order_count")
        ))
```

### @dp.temporary_view() - Temporary View

```python
@dp.temporary_view()
def temp_active_customers():
    return spark.read.table("customers").filter("status = 'ACTIVE'")
```

Not persisted. Use for intermediate transformations.

### @dp.append_flow() - Append Flow

```python
@dp.append_flow(
    target="target_table_name",     # Required
    name="optional_flow_name",
    comment="description",
    once=False                       # True for one-time backfill
)
def my_flow():
    return spark.readStream...
```

**Example - Multiple sources:**
```python
dp.create_streaming_table("all_events")

@dp.append_flow(target="all_events")
def web_events():
    return spark.readStream.table("raw_web_events")

@dp.append_flow(target="all_events")
def mobile_events():
    return spark.readStream.table("raw_mobile_events")
```

**Example - One-time backfill:**
```python
@dp.append_flow(target="events", once=True)
def historical_backfill():
    return spark.read.table("historical_events")
```

## Functions

### dp.create_streaming_table()

```python
dp.create_streaming_table(
    name="table_name",
    comment="description",
    table_properties={"key": "val"},
    partition_cols=["col"],
    cluster_by=["col"],
    expect_all={"constraint": "condition"},
    expect_all_or_drop={"constraint": "condition"},
    expect_all_or_fail={"constraint": "condition"}
)
```

Use when defining table separately from flow(s).

### dp.create_auto_cdc_flow()

```python
from pyspark.sql.functions import col, expr

dp.create_streaming_table("target")

dp.create_auto_cdc_flow(
    target="target",
    source="source_table",           # or streaming table
    keys=["primary_key"],
    sequence_by=col("updated_at"),
    apply_as_deletes=expr("op = 'D'"),
    apply_as_truncates=expr("op = 'T'"),
    except_column_list=["op"],
    stored_as_scd_type=1,            # or 2
    track_history_column_list=["col1", "col2"]  # SCD2 only
)
```

### dp.create_auto_cdc_from_snapshot_flow()

```python
dp.create_auto_cdc_from_snapshot_flow(
    target="target",
    source="snapshot_source",
    keys=["key"],
    stored_as_scd_type=2,
    track_history_column_list=["col1"]
)
```

For periodic snapshots instead of change feeds.

### dp.create_sink()

```python
dp.create_sink(
    name="kafka_sink",
    format="kafka",
    options={
        "kafka.bootstrap.servers": "host:9092",
        "topic": "output_topic"
    }
)

@dp.append_flow(target="kafka_sink")
def to_kafka():
    return spark.readStream.table("processed_data")
```

## Data Quality Decorators

### Single Expectation

```python
@dp.expect("name", "condition")              # Warn (default)
@dp.expect_or_drop("name", "condition")      # Drop invalid rows
@dp.expect_or_fail("name", "condition")      # Fail pipeline
```

### Multiple Expectations

```python
validations = {
    "valid_id": "id IS NOT NULL",
    "valid_amount": "amount > 0",
    "valid_date": "order_date <= current_date()"
}

@dp.expect_all(validations)              # Warn all
@dp.expect_all_or_drop(validations)      # Drop if any fail
@dp.expect_all_or_fail(validations)      # Fail if any fail
```

**Combined example:**
```python
@dp.table()
@dp.expect_or_drop("valid_id", "order_id IS NOT NULL")
@dp.expect("valid_amount", "amount > 0")
def validated_orders():
    return spark.readStream.table("raw_orders")
```

## Reading Data

### Auto Loader (Cloud Files)

```python
spark.readStream.format("cloudFiles") \
    .option("cloudFiles.format", "json") \
    .option("cloudFiles.inferColumnTypes", "true") \
    .option("cloudFiles.schemaLocation", "/path/schema") \
    .load("/path/to/files")
```

### Existing Tables

```python
# Streaming read
spark.readStream.table("catalog.schema.table")

# Batch read
spark.read.table("catalog.schema.table")
```

### Kafka

```python
spark.readStream.format("kafka") \
    .option("kafka.bootstrap.servers", "host:9092") \
    .option("subscribe", "topic") \
    .load()
```

## Dynamic Table Generation

```python
regions = ["us_west", "us_east", "eu"]

for region in regions:
    @dp.table(name=f"{region}_orders")
    def regional_orders(r=region):
        return spark.readStream.table("all_orders").filter(f"region = '{r}'")
```

**Warning:** List must be additive. Removing values drops tables.

## Prohibited Operations

These are **NOT allowed** in dataset definitions:
- `df.collect()`
- `df.count()`
- `df.toPandas()`
- `df.save()`
- `df.saveAsTable()`

Functions must only return DataFrames.

## Common Patterns

### Bronze → Silver → Gold

```python
# Bronze: Raw ingestion
@dp.table()
def bronze_orders():
    return spark.readStream.format("cloudFiles") \
        .option("cloudFiles.format", "json") \
        .load("/raw/orders/")

# Silver: Cleaned/validated
@dp.table()
@dp.expect_or_drop("valid_id", "order_id IS NOT NULL")
def silver_orders():
    return spark.readStream.table("bronze_orders") \
        .select("order_id", "customer_id", "amount", "order_date")

# Gold: Aggregated
@dp.materialized_view()
def gold_daily_revenue():
    return spark.read.table("silver_orders") \
        .groupBy("order_date") \
        .agg(sum("amount").alias("revenue"))
```

### Join with Dimension

```python
@dp.materialized_view()
def enriched_orders():
    orders = spark.read.table("silver_orders")
    customers = spark.read.table("dim_customers")
    return orders.join(customers, "customer_id", "left")
```
