# LSDP Configuration

## Pipeline Properties

| Property | Type | Default | Description |
|----------|------|---------|-------------|
| `id` | string | auto | Globally unique pipeline identifier |
| `name` | string | - | Display name in UI |
| `catalog` | string | - | Default Unity Catalog catalog |
| `schema` | string | - | Default Unity Catalog schema |
| `target` | string | - | Legacy: Hive metastore schema |
| `storage` | string | `dbfs:/pipelines/` | Legacy: output location |
| `development` | boolean | `true` | Development mode toggle |
| `continuous` | boolean | `false` | Continuous pipeline mode |
| `channel` | string | `current` | Runtime: `current` or `preview` |
| `edition` | string | `ADVANCED` | `CORE`, `PRO`, or `ADVANCED` |
| `photon` | boolean | `false` | Enable Photon engine |
| `configuration` | object | - | Spark configuration overrides |
| `libraries` | array | - | Source code files |
| `clusters` | array | - | Compute specifications |
| `notifications` | array | - | Email alert settings |

## Pipeline Modes

### Triggered Mode (default)
- Runs on-demand or on schedule
- Stops after processing all data
- Cost-effective for batch workloads

### Continuous Mode
- Runs perpetually
- Auto-restarts on code/data changes
- For real-time/streaming workloads

```json
{
  "continuous": true
}
```

## Editions

| Edition | Streaming Ingest | CDC | Expectations |
|---------|-----------------|-----|--------------|
| Core | Yes | No | No |
| Pro | Yes | Yes | No |
| Advanced | Yes | Yes | Yes |

## Spark Configuration

```json
{
  "configuration": {
    "spark.sql.shuffle.partitions": "100",
    "pipelines.trigger.interval": "30 seconds"
  }
}
```

### Pipeline-Specific Configs

| Config | Default | Description |
|--------|---------|-------------|
| `pipelines.trigger.interval` | Query-dependent | Trigger frequency |
| `pipelines.maxFlowRetryAttempts` | 2 | Max retries per flow |
| `pipelines.numUpdateRetryAttempts` | 5 (triggered) / unlimited (continuous) | Update retries |

### Trigger Interval Defaults
- Streaming queries: 5 seconds
- Delta-only batch: 1 minute
- Mixed-source batch: 10 minutes

## Table Properties

Set via `table_properties` (Python) or `TBLPROPERTIES` (SQL):

| Property | Default | Description |
|----------|---------|-------------|
| `pipelines.autoOptimize.managed` | `true` | Auto-optimization scheduling |
| `pipelines.autoOptimize.zOrderCols` | - | Comma-separated Z-order columns |
| `pipelines.reset.allowed` | `true` | Allow full refresh |

**Example:**
```python
@dp.table(table_properties={
    "pipelines.autoOptimize.zOrderCols": "date,region"
})
def optimized_table():
    return ...
```

## Cluster Configuration

```json
{
  "clusters": [
    {
      "label": "default",
      "autoscale": {
        "min_workers": 1,
        "max_workers": 5,
        "mode": "ENHANCED"
      },
      "node_type_id": "i3.xlarge",
      "driver_node_type_id": "i3.xlarge",
      "spark_conf": {
        "spark.sql.shuffle.partitions": "auto"
      },
      "custom_tags": {
        "team": "data-engineering"
      }
    }
  ]
}
```

### Autoscale Modes
- `ENHANCED` (recommended): Dynamic based on workload
- `LEGACY`: Standard autoscaling

## Serverless Configuration

Serverless is default for new pipelines. No cluster config needed.

```json
{
  "serverless": true
}
```

**Requirements:**
- Unity Catalog enabled
- Standard access mode
- No JAR dependencies

## Notifications

```json
{
  "notifications": [
    {
      "email_recipients": ["team@company.com"],
      "alerts": {
        "on_update_success": true,
        "on_update_failure": true,
        "on_update_fatal_failure": true,
        "on_flow_failure": false
      }
    }
  ]
}
```

## Source Code Configuration

```json
{
  "libraries": [
    {"notebook": {"path": "/Workspace/pipelines/bronze"}},
    {"notebook": {"path": "/Workspace/pipelines/silver"}},
    {"file": {"path": "/Workspace/pipelines/utils.py"}}
  ]
}
```

## Development vs Production

| Aspect | Development (`true`) | Production (`false`) |
|--------|---------------------|---------------------|
| Cluster reuse | Yes | No |
| Retry behavior | Faster fail | Full retries |
| Optimization | Reduced | Full |

## Databricks Asset Bundle (YAML)

```yaml
resources:
  pipelines:
    my_pipeline:
      name: "My Pipeline"
      catalog: "main"
      target: "default"  # schema
      development: false
      continuous: false
      channel: "CURRENT"
      edition: "ADVANCED"
      photon: true
      libraries:
        - notebook:
            path: ./src/bronze.py
        - notebook:
            path: ./src/silver.py
      clusters:
        - label: "default"
          autoscale:
            min_workers: 1
            max_workers: 4
            mode: "ENHANCED"
      configuration:
        "pipelines.trigger.interval": "1 minute"
```

## Full Refresh

Force reprocessing of all data:

**UI:** Pipeline → Start → Full refresh all tables
**CLI:** `databricks pipelines start --full-refresh <pipeline-id>`
**API:** `POST /api/2.0/pipelines/{pipeline_id}/updates` with `full_refresh: true`

**Note:** Streaming tables with `pipelines.reset.allowed: false` will error on full refresh.
