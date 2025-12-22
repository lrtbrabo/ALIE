# Databricks Asset Bundles

## What Are They?

Infrastructure-as-code approach for Databricks projects. Bundles package:
- YAML configuration files
- Source code (notebooks, Python files)
- Resource definitions (jobs, pipelines, models, dashboards)
- Tests

## When to Use

- Team collaboration on complex data/ML projects
- Production deployments with CI/CD
- Organizational standardization via templates
- Regulatory compliance (versioned infrastructure)

## Bundle Structure

```
my-bundle/
├── databricks.yml          # Required: main config
├── resources/
│   ├── jobs.yml           # Job definitions
│   └── pipelines.yml      # Pipeline definitions
├── src/
│   ├── notebooks/         # Notebook source
│   └── python/            # Python modules
└── tests/                 # Unit/integration tests
```

## Lifecycle Commands

| Command | Purpose |
|---------|---------|
| `bundle init` | Create from template |
| `bundle validate` | Verify configuration |
| `bundle deploy` | Deploy to workspace |
| `bundle run` | Execute job/pipeline |
| `bundle destroy` | Remove all resources |

## Deployment Modes

### Development Mode (`mode: development`)
- Prefixes resources with `[dev username]`
- Marks pipelines as development
- Pauses schedules and triggers
- Enables concurrent runs
- Allows cluster override via `--cluster-id`
- Disables deployment lock

### Production Mode (`mode: production`)
- Validates Git branch matches config
- Requires `development: false` on pipelines
- Blocks cluster overrides
- Enforces stricter permissions

## Presets

Override default mode behaviors:

```yaml
targets:
  dev:
    mode: development
    presets:
      name_prefix: "test_"
      trigger_pause_status: PAUSED
      tags:
        environment: development
```

| Preset | Values |
|--------|--------|
| `name_prefix` | String to prepend |
| `trigger_pause_status` | `PAUSED` or `UNPAUSED` |
| `pipelines_development` | `true` or `false` |
| `jobs_max_concurrent_runs` | Integer |
| `tags` | Key-value map |

## Templates

Initialize from templates:

```bash
# Default templates
databricks bundle init default-python
databricks bundle init default-sql

# Custom Git template
databricks bundle init https://github.com/org/template

# With parameters
databricks bundle init --config-file params.json
```

Default templates:
- `default-python` - Python job
- `default-sql` - SQL job
- `mlops-stacks` - Full ML pipeline

## Requirements

- Databricks CLI v0.218.0+
- Workspace files enabled (default in Runtime 11.3+)
- Configured authentication

## Key Concepts

### run_as
Specify execution identity (separate from deployer):

```yaml
run_as:
  service_principal_name: "sp-app-id"
```

- Top-level: applies to all resources
- Resource-level: overrides top-level
- Production: use service principal

### Permissions

```yaml
permissions:
  - user_name: someone@example.com
    level: CAN_MANAGE
  - group_name: data-team
    level: CAN_RUN
```

Levels: `CAN_VIEW`, `CAN_RUN`, `CAN_MANAGE`

### include

Split config across files:

```yaml
include:
  - resources/*.yml
  - ./common.yml
```

### sync

Control file deployment:

```yaml
sync:
  include:
    - "*.py"
  exclude:
    - "__pycache__"
    - "*.pyc"
```
