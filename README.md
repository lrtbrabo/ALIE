# ALIE - Automated Lakehouse Ingestion Engine

A configuration-driven code generator that produces LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration files.

## Overview

ALIE generates complete Databricks pipelines from simple YAML configuration, including:

- **Raw ingestion tables** - Auto Loader from cloud storage or Unity Catalog Volumes
- **Validation layer** - Data quality with quarantine support
- **Transactional tables** - CDC with SCD Type 1 and soft delete
- **Databricks Asset Bundles** - Complete bundle configuration
- **CI/CD Workflows** - GitHub Actions for deployment

## Installation

```bash
pip install alie-generator
```

Or install from source:

```bash
git clone https://github.com/lrtbrabo/ALIE.git
cd ALIE
pip install -e .
```

## Quick Start

### 1. Initialize a Project

```bash
mkdir my-ingestion && cd my-ingestion
alie init .
```

This creates an `alie.yml` template configuration file.

### 2. Configure Your Tables

Edit `alie.yml` with your table definitions:

```yaml
project:
  name: order_management
  catalog: my_catalog
  schema: ingestion
  source_path: /Volumes/my_catalog/ingestion/raw_data
  workspace_host: https://adb-123456789.4.azuredatabricks.net  # Optional

tables:
  - name: customers
    source_path: customers/
    primary_key: customer_id
    sequence_by: updated_at
    operation_column: operation

  - name: orders
    source_path: orders/
    primary_key: order_id
    sequence_by: order_timestamp
    operation_column: op
    validation:
      rules:
        - name: valid_amount
          condition: "amount > 0"
        - name: valid_status
          condition: "status IN ('pending', 'completed', 'cancelled')"
      on_failure: quarantine
```

### 3. Validate Configuration

```bash
alie validate
```

### 4. Generate Pipeline Code

```bash
# Preview what will be generated
alie generate --dry-run

# Generate files
alie generate
```

### 5. Deploy to Databricks

```bash
# Validate bundle
databricks bundle validate -t local

# Deploy
databricks bundle deploy -t local

# Run the job (which triggers the pipeline)
databricks bundle run -t local order_management_job
```

## Generated Project Structure

```
generated_project/
├── databricks.yml                 # Bundle configuration
├── resources/
│   ├── pipeline.yml               # LSDP pipeline definition
│   └── job.yml                    # Job to run pipeline
├── src/
│   ├── bronze/
│   │   ├── customers_raw.sql      # Raw ingestion
│   │   └── orders_raw.sql
│   ├── validation/                # Only if validation enabled
│   │   ├── orders_validated.sql
│   │   └── orders_quarantine.sql
│   └── silver/
│       ├── customers.sql          # CDC to transactional
│       └── orders.sql
└── .github/
    └── workflows/
        ├── validate.yml           # PR validation
        ├── deploy-dev.yml         # Dev deployment
        └── deploy-prod.yml        # Prod deployment
```

## Configuration Reference

For complete configuration documentation, see **[docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md)**.

### Project Configuration

```yaml
project:
  name: my_project                              # Project identifier (required)
  catalog: my_catalog                           # Unity Catalog name (required)
  schema: ingestion                             # Target schema (required)
  source_path: /Volumes/catalog/schema/volume/  # Source data path (required)
  workspace_host: https://...databricks.net     # Workspace URL (optional)
```

### Supported Storage

| Type | Prefix | Example |
|------|--------|---------|
| **Unity Catalog Volumes** (recommended) | `/Volumes/` | `/Volumes/catalog/schema/volume/` |
| Google Cloud Storage | `gs://` | `gs://bucket/path/` |
| Amazon S3 | `s3://` | `s3://bucket/path/` |
| Azure Data Lake Gen2 | `abfss://` | `abfss://container@account.dfs.core.windows.net/` |
| Azure Blob Storage | `wasbs://` | `wasbs://container@account.blob.core.windows.net/` |

### Defaults

```yaml
defaults:
  format: json                            # Default file format (json, csv, parquet, avro)
  scd_type: 1                             # SCD Type (only 1 supported)
  soft_delete:
    enabled: true                         # Enable soft delete handling
    column: is_deleted                    # Boolean column name
    timestamp_column: deleted_at          # Timestamp column name
  autoloader:
    infer_column_types: true              # Infer types beyond strings
    rescued_data_column: _rescued_data    # Column for unparseable data
    schema_evolution_mode: addNewColumns  # addNewColumns | rescue | failOnNewColumns | none
```

### Table Configuration

```yaml
tables:
  - name: customers                       # Table name (required)
    source_path: customers/               # Relative to source_path (required)
    primary_key: customer_id              # Primary key column(s) (required)
    sequence_by: updated_at               # Ordering column for CDC (required)
    operation_column: operation           # Column with INSERT/UPDATE/DELETE (required)

    # Optional overrides
    format: parquet                       # Override default format

    # Schema options (choose ONE):
    schema: "col1 TYPE, col2 TYPE"        # Explicit schema (no inference)
    schema_hints:                         # Type hints (with inference)
      amount: "DECIMAL(10,2)"

    # Optional features
    validation: { ... }                   # Data quality rules
    transform: { ... }                    # Column transformations
    reset_allowed: true                   # Allow full refresh (default: true)
```

## CLI Commands

### `alie init [PATH]`

Initialize a new ALIE project with template configuration.

```bash
alie init .                    # Current directory
alie init my-project           # New directory
alie init . --name my_project  # Custom project name
```

### `alie validate`

Validate configuration without generating code.

```bash
alie validate                  # Auto-detect alie.yml
alie validate -c config.yml    # Specific config file
```

### `alie generate`

Generate LSDP pipeline code from configuration.

```bash
alie generate                  # Generate files
alie generate --dry-run        # Preview without writing
alie generate --diff           # Show colored diff without writing
alie generate --smart          # Show which tables changed
alie generate --smart -v       # Verbose: list modified/new tables
alie generate --force          # Regenerate all (ignore state)
alie generate -o ./output      # Custom output directory
```

## Data Flow

```
Source (Volume/Cloud Storage)
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ STREAMING TABLE: {table}_raw                                │
│ - Auto Loader ingestion                                     │
│ - Adds: processing_time, source_file, source_path           │
└─────────────────────────────────────────────────────────────┘
    │
    ▼ (if validation enabled)
┌─────────────────────────────────────────────────────────────┐
│ STREAMING TABLE: {table}_validated                          │
│ - Computes is_valid flag                                    │
│ - Collects validation_errors array                          │
└─────────────────────────────────────────────────────────────┘
    │                               │
    │ (valid records)               │ (invalid records)
    ▼                               ▼
┌──────────────────────┐    ┌─────────────────────────────────┐
│ STREAMING TABLE:     │    │ STREAMING TABLE: {table}_quar.  │
│ {table}              │    │ - Failed validation records     │
│ - SCD Type 1         │    │ - Includes validation_errors    │
│ - Soft delete        │    └─────────────────────────────────┘
└──────────────────────┘
```

## Schema Options

ALIE supports three schema modes for Auto Loader ingestion:

### 1. Full Inference (Default)
```yaml
tables:
  - name: customers
    source_path: customers/
    # No schema specified - Auto Loader infers all types
```

### 2. Explicit Schema
```yaml
tables:
  - name: customers
    source_path: customers/
    schema: "customer_id STRING, name STRING, amount DECIMAL(10,2), updated_at TIMESTAMP, operation STRING"
```

### 3. Schema Hints
```yaml
tables:
  - name: customers
    source_path: customers/
    schema_hints:
      customer_id: STRING
      amount: "DECIMAL(10,2)"
```

> **Note:** `schema` and `schema_hints` are mutually exclusive.

## Validation Failure Modes

| Mode | Behavior |
|------|----------|
| `quarantine` | Invalid records saved to `{table}_quarantine` for review |
| `drop` | Invalid records silently filtered |
| `warn` | Records pass through with warnings logged |

## Soft Delete Handling

DELETE operations are transformed into updates:

- Sets `is_deleted = true` and `deleted_at = current_timestamp()`
- Records remain in the table for audit purposes
- Query active records: `WHERE is_deleted = false`

## Transforms

### SQL Expressions
```yaml
transform:
  expressions:
    full_name: "CONCAT(first_name, ' ', last_name)"
    price_with_tax: "price * 1.1"
```

### Python Transforms
```yaml
transform:
  python_file: transforms/custom.py
```

```python
# transforms/custom.py
from pyspark.sql import DataFrame
from pyspark.sql.functions import col, when, lit

def transform(df: DataFrame) -> DataFrame:
    return df.withColumn(
        "category",
        when(col("amount") > 1000, lit("high")).otherwise(lit("standard"))
    )
```

## Smart Regeneration

ALIE tracks generation state in `.alie/state.json` to detect configuration changes:

```bash
# Show what would change (colored unified diff)
alie generate --diff

# Show which tables have changed configuration
alie generate --smart -v
# Output: Smart regeneration: 2 unchanged, 1 modified, 1 new
#   Modified: orders
#   New: products

# Force regenerate all tables (ignore state)
alie generate --force
```

### Regeneration Behavior

Running `alie generate` again:

- **Overwrites** all generated files (SQL, YAML, workflows)
- **Preserves** user files (`alie.yml`, `transforms/*.py`)
- **Tracks state** in `.alie/state.json` for change detection

### Schema Change Handling

By default, tables allow full refresh for schema changes. For critical tables, disable this:

```yaml
tables:
  - name: critical_data
    source_path: critical/
    primary_key: id
    sequence_by: updated_at
    reset_allowed: false  # Prevents accidental full refresh
```

## Limitations

- SCD Type 1 only (no Type 2 yet)
- Single pipeline per project
- Tables processed independently (no foreign key validation)

## Development

### Running Tests

```bash
pip install -e ".[dev]"
pytest
```

The test suite includes 151 tests covering:

| Test File | Coverage |
|-----------|----------|
| `test_models.py` | Pydantic model validation, schema/hints, workspace_host |
| `test_config.py` | YAML loading, config validation |
| `test_generator.py` | Code generation, template rendering |
| `test_integration.py` | End-to-end tests, CLI, idempotency |
| `test_state.py` | State persistence, fingerprinting, change detection |
| `test_diff.py` | Diff computation, unified diff generation |

### Project Structure

```
ALIE/
├── pyproject.toml
├── README.md
├── docs/
│   ├── CONFIG_REFERENCE.md    # Full configuration reference
│   └── examples/
│       ├── order-management/  # Basic example with validation & transforms
│       └── sales-analytics/   # Example with different schema
├── src/
│   └── alie/
│       ├── __init__.py
│       ├── cli.py             # CLI commands
│       ├── config.py          # Config loading/validation
│       ├── diff.py            # Diff computation and display
│       ├── generator.py       # Code generation
│       ├── models.py          # Pydantic models
│       ├── state.py           # State persistence and fingerprinting
│       └── templates/         # Jinja2 templates
└── tests/
    ├── test_models.py
    ├── test_config.py
    ├── test_generator.py
    ├── test_integration.py
    ├── test_state.py
    └── test_diff.py
```

## Documentation

- **[Configuration Reference](docs/CONFIG_REFERENCE.md)** - Complete alie.yml schema
- **[Order Management Example](docs/examples/order-management/)** - Basic pipeline with validation and transforms
- **[Sales Analytics Example](docs/examples/sales-analytics/)** - Pipeline with different schema configuration
- **[Databricks Auto Loader](https://docs.databricks.com/ingestion/auto-loader/)** - Source ingestion
- **[Lakeflow Declarative Pipelines](https://docs.databricks.com/workflows/delta-live-tables/)** - Pipeline framework
- **[Databricks Asset Bundles](https://docs.databricks.com/dev-tools/bundles/)** - Deployment

## License

MIT
