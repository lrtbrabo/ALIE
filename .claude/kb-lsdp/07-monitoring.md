# LSDP Monitoring & Event Logs

## Event Log Overview

Every pipeline has a Delta table event log containing:
- Audit logs (user actions)
- Data quality metrics
- Pipeline progress
- Data lineage
- Streaming metrics

## Accessing Event Logs

### Default Access (Owner Only)
```sql
SELECT * FROM event_log('<pipeline_id>')
```

### Published Event Log
Configure in Advanced Settings to publish to a visible table.
Then query directly:
```sql
SELECT * FROM catalog.schema.pipeline_event_log
```

**Recommendation:** Create a view before granting access to prevent metadata exposure.

## Event Log Schema

| Field | Description |
|-------|-------------|
| `id` | Unique event identifier |
| `timestamp` | Event time |
| `event_type` | Category of event |
| `level` | INFO, WARN, ERROR |
| `message` | Human-readable description |
| `origin` | Pipeline/flow context |
| `details` | Event-specific JSON data |

### Origin Fields
```sql
origin.pipeline_id
origin.pipeline_name
origin.update_id
origin.flow_name
origin.dataset_name
```

## Event Types

| Event Type | Description |
|------------|-------------|
| `create_update` | Pipeline run started |
| `update_progress` | Overall pipeline state |
| `flow_progress` | Per-flow metrics |
| `flow_definition` | Lineage (inputs/outputs) |
| `operation_progress` | Auto Loader file processing |
| `stream_progress` | Structured Streaming metrics |
| `cluster_resources` | Task slots, utilization |
| `autoscale` | Cluster resize events |
| `user_action` | Audit events |

## Common Queries

### Pipeline Run History
```sql
SELECT
  timestamp,
  details:create_update:update_id as update_id,
  details:create_update:state as state
FROM event_log('<pipeline_id>')
WHERE event_type = 'create_update'
ORDER BY timestamp DESC
```

### Update Status
```sql
SELECT
  timestamp,
  details:update_progress:state as state,
  details:update_progress:update_id as update_id
FROM event_log('<pipeline_id>')
WHERE event_type = 'update_progress'
ORDER BY timestamp DESC
```

### Data Quality Metrics
```sql
SELECT
  timestamp,
  origin.flow_name,
  details:flow_progress:data_quality:expectations as expectations
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_progress'
  AND details:flow_progress:data_quality IS NOT NULL
```

### Row Counts per Flow
```sql
SELECT
  origin.flow_name,
  details:flow_progress:metrics:num_output_rows as output_rows,
  details:flow_progress:metrics:num_upserted_rows as upserted_rows,
  details:flow_progress:metrics:num_deleted_rows as deleted_rows
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_progress'
ORDER BY timestamp DESC
```

### Data Lineage
```sql
SELECT
  details:flow_definition:output_dataset as output,
  details:flow_definition:input_datasets as inputs
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_definition'
```

### Auto Loader File Progress
```sql
SELECT
  timestamp,
  details:operation_progress:type as operation_type,
  details:operation_progress:path as path,
  details:operation_progress:status as status
FROM event_log('<pipeline_id>')
WHERE event_type = 'operation_progress'
  AND details:operation_progress:type LIKE 'AUTO_LOADER%'
```

### Streaming Backlog
```sql
SELECT
  timestamp,
  origin.flow_name,
  details:flow_progress:metrics:backlog_bytes as backlog_bytes
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_progress'
  AND details:flow_progress:metrics:backlog_bytes IS NOT NULL
```

### Audit Trail
```sql
SELECT
  timestamp,
  details:user_action:action as action,
  details:user_action:user_name as user
FROM event_log('<pipeline_id>')
WHERE event_type = 'user_action'
ORDER BY timestamp DESC
```

## Flow Progress Metrics

| Metric | Description |
|--------|-------------|
| `num_output_rows` | Records produced |
| `num_upserted_rows` | Records inserted/updated (CDC) |
| `num_deleted_rows` | Records deleted (CDC) |
| `backlog_bytes` | Unprocessed data size |

## Data Quality Metrics

```json
{
  "expectations": [
    {
      "name": "valid_id",
      "passed_records": 1000,
      "failed_records": 5
    }
  ],
  "dropped_records": 5
}
```

## Cost Tracking

Query system billing table:
```sql
SELECT
  usage_date,
  usage_metadata.dlt_pipeline_id,
  SUM(usage_quantity) as total_dbus
FROM system.billing.usage
WHERE usage_metadata.dlt_pipeline_id = '<pipeline_id>'
GROUP BY 1, 2
```

## Troubleshooting

### Why Didn't MV Refresh Incrementally?
```sql
SELECT
  details:planning_information:incremental_refresh_blocked_reason as reason
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_progress'
  AND origin.flow_name = 'my_mv'
  AND details:planning_information IS NOT NULL
```

### Failed Updates
```sql
SELECT
  timestamp,
  message,
  details
FROM event_log('<pipeline_id>')
WHERE level = 'ERROR'
ORDER BY timestamp DESC
```

### Streaming Lag
```sql
SELECT
  timestamp,
  origin.flow_name,
  details:stream_progress:batchId,
  details:stream_progress:numInputRows,
  details:stream_progress:processedRowsPerSecond
FROM event_log('<pipeline_id>')
WHERE event_type = 'stream_progress'
ORDER BY timestamp DESC
```

## UI Monitoring

1. **Jobs & Pipelines** → Select pipeline
2. **Pipeline graph**: Visual DAG of flows
3. **Update history**: Past runs
4. **Dataset details**: Click node for metrics
5. **Data quality tab**: Expectation results

## Best Practices

1. **Don't delete event logs** - causes pipeline failures
2. **Create views** before sharing access
3. **Monitor backlog_bytes** for streaming health
4. **Set up alerts** via notifications config
5. **Use event hooks** for custom alerting:

```python
def on_event(event):
    if event["event_type"] == "update_progress":
        if event["details"]["update_progress"]["state"] == "FAILED":
            # Send alert
            pass

dp.set_event_callback(on_event)
```
