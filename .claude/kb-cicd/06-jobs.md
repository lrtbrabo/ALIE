# Lakeflow Jobs

## Overview

Lakeflow Jobs = Databricks workflow orchestration platform.

- Schedule and orchestrate tasks
- Coordinate multi-task workflows
- Handle dependencies and branching

## Limits

| Limit | Value |
|-------|-------|
| Concurrent task runs | 2,000 per workspace |
| Jobs created per hour | 10,000 |
| Saved jobs | 12,000 per workspace |
| Tasks per job | 1,000 |

## Bundle Job Configuration

### Basic Job

```yaml
resources:
  jobs:
    my_job:
      name: "My ETL Job"
      tasks:
        - task_key: "extract"
          notebook_task:
            notebook_path: ./src/extract.py
          new_cluster:
            spark_version: "13.3.x-scala2.12"
            num_workers: 2
            node_type_id: "i3.xlarge"
```

### With Schedule

```yaml
resources:
  jobs:
    scheduled_job:
      name: "Daily ETL"
      schedule:
        quartz_cron_expression: "0 0 9 * * ?"  # 9 AM daily
        timezone_id: "America/Los_Angeles"
        pause_status: UNPAUSED
      tasks:
        - task_key: "main"
          notebook_task:
            notebook_path: ./src/main.py
```

**Cron examples:**
- `0 0 9 * * ?` - Daily at 9 AM
- `0 0 */2 * * ?` - Every 2 hours
- `0 0 9 ? * MON-FRI` - Weekdays at 9 AM
- `0 0 9 1 * ?` - First day of month at 9 AM

### Multi-Task with Dependencies

```yaml
resources:
  jobs:
    pipeline_job:
      name: "ETL Pipeline"
      tasks:
        - task_key: "bronze"
          notebook_task:
            notebook_path: ./src/bronze.py

        - task_key: "silver"
          depends_on:
            - task_key: "bronze"
          notebook_task:
            notebook_path: ./src/silver.py

        - task_key: "gold"
          depends_on:
            - task_key: "silver"
          notebook_task:
            notebook_path: ./src/gold.py
```

### Using Existing Cluster

```yaml
tasks:
  - task_key: "main"
    existing_cluster_id: ${var.cluster_id}
    notebook_task:
      notebook_path: ./src/main.py
```

### Job Cluster (Created Per Run)

```yaml
resources:
  jobs:
    my_job:
      job_clusters:
        - job_cluster_key: "shared_cluster"
          new_cluster:
            spark_version: "13.3.x-scala2.12"
            num_workers: 4
            node_type_id: "i3.xlarge"
            aws_attributes:
              availability: SPOT_WITH_FALLBACK
      tasks:
        - task_key: "task1"
          job_cluster_key: "shared_cluster"
          notebook_task:
            notebook_path: ./src/task1.py
        - task_key: "task2"
          job_cluster_key: "shared_cluster"
          notebook_task:
            notebook_path: ./src/task2.py
```

## Task Types

### Notebook Task

```yaml
notebook_task:
  notebook_path: ./src/notebook.py
  base_parameters:
    env: ${bundle.target}
    date: "{{job.start_time.iso_date}}"
```

### Python Wheel Task

```yaml
python_wheel_task:
  package_name: my_package
  entry_point: main
  parameters:
    - "--config"
    - "/path/to/config.json"
libraries:
  - whl: ./dist/my_package-1.0.0-py3-none-any.whl
```

### Python Script Task

```yaml
python_script_task:
  python_file: ./src/script.py
  parameters:
    - "--env"
    - "${bundle.target}"
```

### Pipeline Task

```yaml
pipeline_task:
  pipeline_id: ${resources.pipelines.my_pipeline.id}
  full_refresh: false
```

### Complete LSDP Job Example

```yaml
resources:
  jobs:
    pipeline_job:
      name: "pipeline_job_${var.environment}"

      email_notifications:
        on_failure:
          - team@example.com

      schedule:
        quartz_cron_expression: "0 0 5 * * ?"  # 5 AM daily
        timezone_id: "UTC"
        pause_status: ${var.schedule_pause_status}  # PAUSED in dev, UNPAUSED in prd

      max_concurrent_runs: 1

      tasks:
        - task_key: refresh_pipeline
          pipeline_task:
            pipeline_id: ${resources.pipelines.my_pipeline.id}
            full_refresh: false
          timeout_seconds: 7200  # 2 hours

      timeout_seconds: 10800  # 3 hours total

      tags:
        environment: "${var.environment}"
        project: "my_project"
```

**Key patterns:**
- `${resources.pipelines.my_pipeline.id}` references pipeline defined in same bundle
- `${var.schedule_pause_status}` allows schedule control per environment
- Use `full_refresh: false` for incremental updates

### SQL Task

```yaml
sql_task:
  warehouse_id: ${var.warehouse_id}
  query:
    query_id: "abc-123"
```

### dbt Task

```yaml
dbt_task:
  project_directory: ./dbt
  commands:
    - "dbt run --select models/silver"
  warehouse_id: ${var.warehouse_id}
```

### For Each Task

```yaml
tasks:
  - task_key: "process_regions"
    for_each_task:
      inputs: "[\"us-east\", \"us-west\", \"eu\"]"
      task:
        task_key: "region_task"
        notebook_task:
          notebook_path: ./src/process_region.py
          base_parameters:
            region: "{{input}}"
```

### If/Else Task

```yaml
tasks:
  - task_key: "check_condition"
    condition_task:
      op: GREATER_THAN
      left: "{{tasks.prev_task.values.row_count}}"
      right: "1000"

  - task_key: "big_data_path"
    depends_on:
      - task_key: "check_condition"
        outcome: "true"
    notebook_task:
      notebook_path: ./src/big_data.py

  - task_key: "small_data_path"
    depends_on:
      - task_key: "check_condition"
        outcome: "false"
    notebook_task:
      notebook_path: ./src/small_data.py
```

## Parameters

### Job Parameters

```yaml
resources:
  jobs:
    my_job:
      parameters:
        - name: "env"
          default: "dev"
        - name: "date"
          default: ""
      tasks:
        - task_key: "main"
          notebook_task:
            notebook_path: ./src/main.py
            base_parameters:
              env: "{{job.parameters.env}}"
              date: "{{job.parameters.date}}"
```

### Dynamic Value References

| Reference | Description |
|-----------|-------------|
| `{{job.id}}` | Job ID |
| `{{job.run_id}}` | Run ID |
| `{{job.start_time.iso_date}}` | Run start date |
| `{{job.parameters.name}}` | Job parameter value |
| `{{tasks.task_key.values.key}}` | Task output value |

## Notifications

```yaml
resources:
  jobs:
    my_job:
      email_notifications:
        on_success:
          - team@example.com
        on_failure:
          - oncall@example.com
        on_start:
          - team@example.com
      webhook_notifications:
        on_failure:
          - id: "webhook-id"
```

## Retry and Timeout

```yaml
tasks:
  - task_key: "main"
    max_retries: 3
    min_retry_interval_millis: 60000  # 1 minute
    retry_on_timeout: true
    timeout_seconds: 3600  # 1 hour
    notebook_task:
      notebook_path: ./src/main.py
```

## Permissions

```yaml
resources:
  jobs:
    my_job:
      permissions:
        - user_name: owner@example.com
          level: IS_OWNER
        - group_name: data-team
          level: CAN_MANAGE_RUN
        - service_principal_name: "sp-id"
          level: CAN_VIEW
```

Levels: `CAN_VIEW`, `CAN_MANAGE_RUN`, `CAN_MANAGE`, `IS_OWNER`

## Run Commands

```bash
# Run job
databricks bundle run my_job

# With parameters
databricks bundle run my_job --params env=prod,date=2024-01-01

# Don't wait
databricks bundle run my_job --no-wait

# Restart if running
databricks bundle run my_job --restart
```

## Continuous Jobs

```yaml
resources:
  jobs:
    streaming_job:
      name: "Streaming Processor"
      continuous:
        pause_status: UNPAUSED
      max_concurrent_runs: 1
      tasks:
        - task_key: "stream"
          notebook_task:
            notebook_path: ./src/streaming.py
```
