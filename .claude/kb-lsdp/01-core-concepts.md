# LSDP Core Concepts

## Architecture Overview

LSDP = Lakeflow Spark Declarative Pipelines (formerly DLT - Delta Live Tables)

**Core Components:**
1. **Flows** - Query + target, processes data batch or stream
2. **Streaming Tables** - Delta tables with streaming/incremental support
3. **Materialized Views** - Cached query results, auto-refreshed
4. **Sinks** - External targets (Kafka, EventHubs, custom)
5. **Pipelines** - Container for all above, handles orchestration

## Streaming Tables

**What:** Delta table with streaming/incremental processing support.

**Behavior:**
- Each input row handled only once (append-only)
- Cannot re-query already-appended rows on schema changes
- Defined by a single pipeline only
- Requires `readStream` (Python) or `STREAM` keyword (SQL)

**Python:**
```python
@dp.table()
def bronze_data():
    return spark.readStream.format("cloudFiles") \
        .option("cloudFiles.format", "json") \
        .load("/path/to/files")
```

**SQL:**
```sql
CREATE OR REFRESH STREAMING TABLE bronze_data
AS SELECT * FROM STREAM read_files("/path/to/files", format => "json")
```

**Best For:**
- Large volumes of append-only data
- Low-latency transformations
- Data ingestion from files, Kafka, Kinesis

**Important:** Query evolution doesn't update existing rows. Need full refresh to reprocess.

## Materialized Views

**What:** Cached query results with incremental refresh capability.

**Behavior:**
- Tracks upstream changes automatically
- Incrementally processes when possible
- Always correct (recomputes joins when dimensions change)
- Uses `spark.read` (not readStream)

**Python:**
```python
@dp.materialized_view()
def silver_aggregates():
    return spark.read.table("bronze_data") \
        .groupBy("category").agg(sum("amount"))
```

**SQL:**
```sql
CREATE OR REFRESH MATERIALIZED VIEW silver_aggregates
AS SELECT category, SUM(amount) FROM bronze_data GROUP BY category
```

**Best For:**
- Aggregations and joins
- Reports and dashboards
- When correctness > latency

**Limitations:**
- Not for low-latency (seconds/minutes, not milliseconds)
- Some computations can't be incremental (require full recompute)

## Streaming Tables vs Materialized Views

| Aspect | Streaming Table | Materialized View |
|--------|-----------------|-------------------|
| Processing | Append-only, once per row | Can reprocess on changes |
| Joins | Static snapshot at stream start | Always recompute when dims change |
| Source | Must be streaming (`readStream`/`STREAM`) | Batch (`read`) |
| Latency | Lower | Higher |
| Correctness on dim changes | "Fast but wrong" | "Always correct" |

## Flows

**What:** Query + target combination. The execution unit.

**Types:**
1. **Default Flow** - Implicit when defining streaming table/MV
2. **Append Flow** - Explicit, multiple sources → one target
3. **AUTO CDC Flow** - Change data capture

**Append Flow Example (Python):**
```python
dp.create_streaming_table("unified_customers")

@dp.append_flow(target="unified_customers")
def from_west():
    return spark.readStream.table("customers_west")

@dp.append_flow(target="unified_customers")
def from_east():
    return spark.readStream.table("customers_east")
```

**Append Flow Example (SQL):**
```sql
CREATE OR REFRESH STREAMING TABLE unified_customers;

CREATE FLOW from_west AS INSERT INTO unified_customers BY NAME
SELECT * FROM STREAM(customers_west);

CREATE FLOW from_east AS INSERT INTO unified_customers BY NAME
SELECT * FROM STREAM(customers_east);
```

**Critical:** Flow names = checkpoint identifiers. Never rename flows or reuse names.

## Temporary Views

**What:** Intermediate, non-persisted views for joins/transformations.

**Python:**
```python
@dp.temporary_view()
def temp_filtered():
    return spark.read.table("source").filter("status = 'ACTIVE'")
```

**Use:** Reference in other tables without materializing.

## Pipeline Execution

1. SDP analyzes all source code files
2. Builds dataflow graph from dependencies
3. Orchestrates execution order automatically
4. Handles retries at task → flow → pipeline level

**Development Mode:** Faster iterations, relaxed constraints
**Production Mode:** Full validation, scheduled runs
