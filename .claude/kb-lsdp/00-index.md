# Lakeflow Spark Declarative Pipelines (LSDP) Knowledge Base

## Quick Reference

**Module Import (Python):**
```python
from pyspark import pipelines as dp
```

**Key Decorators:**
- `@dp.table()` - streaming table (uses `spark.readStream`)
- `@dp.materialized_view()` - batch table (uses `spark.read`)
- `@dp.temporary_view()` - intermediate, non-persisted
- `@dp.append_flow(target="table_name")` - append flow to existing table
- `@dp.expect("name", "condition")` - data quality (warn)
- `@dp.expect_or_drop("name", "condition")` - data quality (drop invalid)
- `@dp.expect_or_fail("name", "condition")` - data quality (fail pipeline)

**Key SQL Statements:**
- `CREATE OR REFRESH STREAMING TABLE name AS SELECT ...`
- `CREATE OR REFRESH MATERIALIZED VIEW name AS SELECT ...`
- `CREATE FLOW name AS INSERT INTO target BY NAME SELECT ...`
- `STREAM(table)` - read table as stream
- `read_files(path, format => "json")` - Auto Loader

## When to Use What

| Use Case | Object Type | Python | SQL |
|----------|-------------|--------|-----|
| Append-only ingestion | Streaming Table | `@dp.table()` + `readStream` | `CREATE STREAMING TABLE` + `STREAM` |
| Aggregations, joins | Materialized View | `@dp.materialized_view()` + `read` | `CREATE MATERIALIZED VIEW` |
| CDC / SCD | Streaming Table + AUTO CDC | `dp.create_auto_cdc_flow()` | `CREATE FLOW ... AS AUTO CDC INTO` |
| Multiple sources → 1 target | Append Flows | `@dp.append_flow()` | `CREATE FLOW ... AS INSERT INTO` |

## Pipeline Modes

- **Triggered**: Runs on-demand or schedule, stops after completion
- **Continuous**: Runs perpetually, auto-restarts on changes

## Editions

| Edition | Features |
|---------|----------|
| Core | Streaming ingest only |
| Pro | + Change Data Capture (CDC) |
| Advanced | + Data quality expectations |

## Files in This Knowledge Base

- `01-core-concepts.md` - Streaming tables, materialized views, flows
- `02-sql-reference.md` - SQL syntax and examples
- `03-python-reference.md` - Python API and examples
- `04-configuration.md` - Pipeline settings and properties
- `05-data-quality.md` - Expectations syntax and patterns
- `06-cdc.md` - AUTO CDC / APPLY CHANGES
- `07-monitoring.md` - Event logs and troubleshooting
- `08-limitations.md` - Known restrictions and workarounds
