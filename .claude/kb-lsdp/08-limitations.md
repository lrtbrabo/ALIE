# LSDP Limitations & Restrictions

## Concurrency & Scale

| Limit | Value |
|-------|-------|
| Concurrent pipeline updates per workspace | 200 |
| Datasets per pipeline | Depends on complexity |

## Dataset Targeting

**Single Pipeline Rule:**
- Each dataset can only be defined in ONE pipeline
- Cannot have multiple pipelines writing to same table

**Exception:** Streaming tables with append flows allow multiple sources within same pipeline.

## Unity Catalog Constraints

### Compute Requirements
- Standard access mode required
- Dedicated compute NOT supported for UC pipelines
- Serverless recommended

### Permissions Required
- `USE CATALOG` on target catalog
- `CREATE MATERIALIZED VIEW` + `USE SCHEMA` for MVs
- `CREATE TABLE` + `USE SCHEMA` for streaming tables
- `CREATE SCHEMA` if creating new schemas

### Not Supported
- JAR dependencies (Python only)
- `LOCATION` property in table definitions
- Publishing to Hive metastore from UC pipeline
- Migrating existing HMS pipeline to UC (must create new)

### Query Access
- Requires SQL warehouse or Runtime 13.3 LTS+
- Only Databricks clients can access MVs/streaming tables

## SQL Limitations

| Feature | Status |
|---------|--------|
| `PIVOT` clause | Not supported |
| `CREATE LIVE TABLE` | Deprecated (use MV/streaming table) |
| Subqueries in expectations | Not supported |
| Custom Python UDFs in constraints | Not supported |

## Python Limitations

**Prohibited in dataset definitions:**
- `df.collect()`
- `df.count()`
- `df.toPandas()`
- `df.save()`
- `df.saveAsTable()`

**Functions must only return DataFrames.**

## Streaming Tables

| Limitation | Details |
|------------|---------|
| Schema evolution | Doesn't update existing rows |
| Query changes | Need full refresh to reprocess |
| Identity columns | Not supported with AUTO CDC |
| Dimension joins | Snapshot at stream start only |

## Materialized Views

| Limitation | Details |
|------------|---------|
| Time travel | Not supported |
| Iceberg reads | Cannot enable |
| As streaming source | Only within same pipeline |
| Latency | Seconds/minutes, not milliseconds |
| Some operations | May require full recompute |

## AUTO CDC

| Limitation | Details |
|------------|---------|
| Target type | Must be streaming table |
| Source type | Must be streaming source |
| Mixed flows | Cannot mix CDC + regular append flows on same target |
| Identity columns | Not supported on targets |

## External Access

**Problem:** MVs and streaming tables only accessible from Databricks.

**Workaround:** Use sink API to write to external Delta:
```python
dp.create_sink(
    name="external_delta",
    format="delta",
    options={"path": "s3://external-bucket/table"}
)
```

## Delta Lake Features

| Feature | Streaming Tables | Materialized Views |
|---------|-----------------|-------------------|
| Time travel | Yes | No |
| Iceberg reads | No | No |
| CDF (readChangeFeed) | Yes (Runtime 15.2+) | No |

## Expectations

| Limitation | Details |
|------------|---------|
| Edition required | Advanced |
| Object types | Only streaming tables and MVs |
| In append_flow | Not supported (define on target) |
| External calls | Not supported in constraints |
| Subqueries | Not supported in constraints |

## Flows

| Limitation | Details |
|------------|---------|
| Renaming | Breaks streaming checkpoints |
| Name reuse | Cannot reuse names in same pipeline |
| Expectations | Must be on target table, not flow |

## Full Refresh

| Scenario | Behavior |
|----------|----------|
| `pipelines.reset.allowed: false` | Blocks full refresh |
| Auto Loader with notifications | Requires manual CloudFilesResourceManager cleanup |
| Streaming checkpoints | Reset on full refresh |

## Serverless Limitations

- No cluster configuration
- No JAR support
- Requires Unity Catalog
- Standard access mode only

## Development Mode

- Cluster reuse enabled (faster but less isolated)
- Reduced retry attempts
- Less optimization
- Not for production scheduling

## Workarounds Summary

| Issue | Workaround |
|-------|------------|
| External access | Use sink API |
| Schema evolution | Full refresh |
| MV not refreshing incrementally | Check event log for reason |
| Need HMS + UC | Create separate pipelines |
| PIVOT not supported | Pre-compute in separate step |
| Multiple pipelines to same table | Use append flows within single pipeline |

## Version Requirements

| Feature | Minimum Runtime |
|---------|-----------------|
| CDF on streaming tables | 15.2 |
| DML on streaming tables | 13.3 LTS |
| Unity Catalog | 13.3 LTS |
| Serverless | Current channel |
