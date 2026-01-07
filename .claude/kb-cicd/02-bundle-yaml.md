# Bundle YAML Configuration

## File Structure

Required: `databricks.yml` at project root.

## Top-Level Mappings

```yaml
bundle:
  name: my-bundle                    # Required
  databricks_cli_version: ">=0.218"  # Optional version constraint

include:
  - resources/*.yml

variables:
  cluster_id:
    description: "Cluster for jobs"
    default: "1234-567890-abcde"

workspace:
  host: https://workspace.cloud.databricks.com
  root_path: /Workspace/Users/${workspace.current_user.userName}/.bundle/${bundle.name}

permissions:
  - user_name: someone@example.com
    level: CAN_MANAGE

run_as:
  service_principal_name: "sp-id"

artifacts:
  my_wheel:
    type: whl
    path: ./dist

resources:
  jobs:
    my_job:
      name: "My Job"
      # ... job config

targets:
  dev:
    mode: development
  prod:
    mode: production
```

## Variables

### Definition

```yaml
variables:
  my_var:
    description: "Description"
    default: "value"
    type: complex  # For nested structures
```

### Complex Variables

```yaml
variables:
  cluster_config:
    type: complex
    default:
      spark_version: "13.3.x-scala2.12"
      num_workers: 2
      node_type_id: "i3.xlarge"
```

### Lookup (Auto-resolve IDs)

```yaml
variables:
  cluster_id:
    lookup:
      cluster: "Shared Cluster"  # Resolves to cluster ID
```

Supported lookups: `alert`, `cluster`, `dashboard`, `instance_pool`, `job`, `metastore`, `pipeline`, `query`, `service_principal`, `warehouse`

### Reference Syntax

```yaml
${var.my_var}
${var.cluster_config.spark_version}
```

### Setting Values (Priority Order)

1. CLI: `--var="my_var=value"`
2. Environment: `BUNDLE_VAR_my_var=value`
3. Override file: `.databricks/bundle/<target>/variable-overrides.json`
4. Target variables
5. Default value

## Substitutions (Built-in)

```yaml
${bundle.name}                         # Bundle name
${bundle.target}                       # Current target
${workspace.host}                      # Workspace URL
${workspace.current_user.userName}     # Deploying user
${workspace.current_user.short_name}   # Username without domain
${workspace.root_path}                 # Bundle root in workspace
${workspace.file_path}                 # Files location
${workspace.artifact_path}             # Artifacts location
${resources.jobs.my_job.id}            # Job ID after deploy
${resources.pipelines.my_pipe.id}      # Pipeline ID after deploy
```

## Resources

### Jobs

```yaml
resources:
  jobs:
    my_job:
      name: "My ETL Job"
      schedule:
        quartz_cron_expression: "0 0 9 * * ?"
        timezone_id: "America/Los_Angeles"
      tasks:
        - task_key: "task1"
          notebook_task:
            notebook_path: ./src/notebooks/etl.py
          existing_cluster_id: ${var.cluster_id}
        - task_key: "task2"
          depends_on:
            - task_key: "task1"
          python_wheel_task:
            package_name: my_package
            entry_point: main
      permissions:
        - user_name: someone@example.com
          level: CAN_MANAGE
```

### Pipelines

```yaml
resources:
  pipelines:
    my_pipeline:
      name: "My Pipeline"
      catalog: main
      target: default          # Schema
      development: false
      continuous: false
      libraries:
        - notebook:
            path: ./src/bronze.py
        - notebook:
            path: ./src/silver.py
      clusters:
        - label: default
          autoscale:
            min_workers: 1
            max_workers: 4
```

### Experiments (MLflow)

```yaml
resources:
  experiments:
    my_experiment:
      name: /Users/${workspace.current_user.userName}/my-experiment
      permissions:
        - group_name: ml-team
          level: CAN_EDIT
```

### Registered Models (Unity Catalog)

```yaml
resources:
  registered_models:
    my_model:
      name: my_model
      catalog_name: main
      schema_name: models
      grants:
        - principal: data-scientists
          privileges:
            - EXECUTE
```

### Schemas

```yaml
resources:
  schemas:
    my_schema:
      name: analytics
      catalog_name: main
      grants:
        - principal: analysts
          privileges:
            - USE_SCHEMA
            - SELECT
```

## Targets

```yaml
targets:
  dev:
    default: true
    mode: development
    workspace:
      host: https://dev.cloud.databricks.com
    variables:
      cluster_id: "dev-cluster-id"

  staging:
    mode: production
    workspace:
      host: https://staging.cloud.databricks.com
    run_as:
      service_principal_name: "staging-sp"

  prod:
    mode: production
    workspace:
      host: https://prod.cloud.databricks.com
    run_as:
      service_principal_name: "prod-sp"
    presets:
      tags:
        environment: production
```

## Artifacts

```yaml
artifacts:
  my_wheel:
    type: whl
    path: ./python            # Directory with setup.py/pyproject.toml
    build: "poetry build"     # Custom build command
```

## Sync Configuration

```yaml
sync:
  include:
    - "src/**/*.py"
    - "src/**/*.sql"        # Include SQL for LSDP pipelines
    - "configs/*.json"
  exclude:
    - "**/__pycache__"
    - "**/*.pyc"
    - ".git"
  paths:
    - ../shared-lib          # Include files from outside bundle
```

## Advanced Target Patterns

### Multi-Environment with Local Development

```yaml
variables:
  environment:
    description: "Environment name (dev, qa, prd)"
  catalog:
    default: "my_catalog_${var.environment}"
  bronze_schema:
    default: "bronze"
  silver_schema:
    default: "silver"
  gold_schema:
    default: "gold"
  volume_path:
    default: "/Volumes/${var.catalog}/default/raw"
  service_principal:
    default: ""
  schedule_pause_status:
    default: "PAUSED"

targets:
  # Local development - personal sandbox
  local:
    mode: development
    workspace:
      host: https://workspace.cloud.databricks.com
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/local
    presets:
      name_prefix: "${workspace.current_user.short_name}_"
    variables:
      environment: "dev"
      bronze_schema: "bronze_${workspace.current_user.short_name}"
      silver_schema: "silver_${workspace.current_user.short_name}"
      gold_schema: "gold_${workspace.current_user.short_name}"

  # Shared dev environment
  dev:
    mode: development
    workspace:
      host: https://workspace.cloud.databricks.com
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/dev
    run_as:
      service_principal_name: ${var.service_principal}
    variables:
      environment: "dev"

  # QA environment
  qa:
    mode: development
    workspace:
      host: https://workspace.cloud.databricks.com
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/qa
    run_as:
      service_principal_name: ${var.service_principal}
    presets:
      tags:
        environment: qa
        managed_by: databricks_asset_bundles
    variables:
      environment: "qa"

  # Production environment
  prd:
    mode: production
    workspace:
      host: https://workspace.cloud.databricks.com
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/prd
    run_as:
      service_principal_name: ${var.service_principal}
    presets:
      tags:
        environment: production
        managed_by: databricks_asset_bundles
    variables:
      environment: "prd"
      schedule_pause_status: "UNPAUSED"  # Only unpause in production
```

**Key patterns:**
- `local` target uses `name_prefix` with user short name for isolation
- Per-user schemas in `local` prevent conflicts between developers
- `schedule_pause_status` defaults to PAUSED, only UNPAUSED in production
- `service_principal` variable allows passing SP via `BUNDLE_VAR_service_principal`

## Serverless LSDP Pipeline Resource

```yaml
resources:
  pipelines:
    my_pipeline:
      name: "my_pipeline_${var.environment}"

      # Pipeline edition (CORE, PRO, or ADVANCED)
      edition: "ADVANCED"

      # Use serverless compute (recommended)
      serverless: true

      # Enable Photon acceleration
      photon: true

      # Unity Catalog settings
      catalog: "${var.catalog}"
      schema: "${var.bronze_schema}"  # Default schema

      # SQL/Python source files with globs
      libraries:
        - file:
            path: ../src/bronze/*.sql
        - file:
            path: ../src/silver/*.sql
        - file:
            path: ../src/gold/*.sql

      # Pass variables to pipeline code
      configuration:
        source: "${var.volume_path}"
        catalog: "${var.catalog}"
        bronze_schema: "${var.bronze_schema}"
        silver_schema: "${var.silver_schema}"
        gold_schema: "${var.gold_schema}"
        environment: "${var.environment}"

      # Triggered (not continuous)
      continuous: false
      development: false
      channel: "CURRENT"
```

**Note:** Configuration variables are accessible in SQL as `${variable_name}`

## Permissions

```yaml
# Top-level (applies to all)
permissions:
  - user_name: admin@example.com
    level: CAN_MANAGE
  - group_name: developers
    level: CAN_RUN
  - service_principal_name: "sp-id"
    level: CAN_VIEW

# Resource-specific
resources:
  jobs:
    my_job:
      permissions:
        - group_name: job-runners
          level: CAN_MANAGE_RUN
```

**Cannot overlap:** Don't define same principal at both levels.

## Scripts

```yaml
scripts:
  pre_deploy:
    content: "python scripts/validate.py"
  post_deploy:
    content: "echo 'Deployed successfully'"
```
