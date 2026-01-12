# ALIE - Automated Lakehouse Ingestion Engine

A configuration-driven code generator that produces LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration files.

## Overview

ALIE generates complete Databricks pipelines from simple YAML configuration, including:

- **Raw ingestion tables** - Auto Loader from GCS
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
cd alie_generator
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
  source_bucket: gs://my-bucket/data/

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

# Run pipeline
databricks bundle run -t local order_management_pipeline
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
│   │   ├── customers_validated.sql
│   │   ├── customers_quarantine.sql
│   │   └── orders_validated.sql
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

### Project Configuration

```yaml
project:
  name: my_project                        # Project identifier (required)
  catalog: my_catalog                     # Unity Catalog name (required)
  schema: ingestion                       # Target schema (required)
  source_bucket: gs://bucket/path/        # GCS bucket base path (required)
```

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
    source_path: customers/               # Relative to source_bucket (required)
    primary_key: customer_id              # Primary key column(s) (required)
    sequence_by: updated_at               # Ordering column for CDC (required)
    operation_column: operation           # Column with INSERT/UPDATE/DELETE (required)

    # Optional overrides
    format: parquet                       # Override default format

    # Schema options (choose ONE):
    # Option 1: Explicit schema (no inference)
    schema: "customer_id STRING, name STRING, email STRING, amount DECIMAL(10,2), updated_at TIMESTAMP, operation STRING"

    # Option 2: Schema hints (inference + type overrides)
    schema_hints:                         # Type hints for specific columns
      customer_id: STRING
      amount: "DECIMAL(10,2)"

    # Optional validation
    validation:
      rules:
        - name: valid_id
          condition: "customer_id IS NOT NULL"
        - name: valid_email
          condition: "email LIKE '%@%'"
      on_failure: quarantine              # See "Validation Failure Modes" below

    # Optional transforms
    transform:
      expressions:                        # SQL expressions
        full_name: "CONCAT(first_name, ' ', last_name)"
        order_date: "CAST(order_timestamp AS DATE)"
      # OR
      python_file: transforms/custom.py   # Python transform file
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
alie generate -v               # Verbose output
alie generate -o ./output      # Custom output directory
```

## Data Flow

```
GCS Source
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ STREAMING TABLE: {table}_raw                                │
│ - Auto Loader ingestion from GCS                            │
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
When no schema is specified, Auto Loader infers all column types:
```yaml
tables:
  - name: customers
    source_path: customers/
    # No schema or schema_hints → full inference
```

### 2. Explicit Schema (No Inference)
Define the complete schema upfront for strict typing:
```yaml
tables:
  - name: customers
    source_path: customers/
    primary_key: customer_id
    sequence_by: updated_at
    operation_column: operation
    schema: "customer_id STRING, name STRING, amount DECIMAL(10,2), updated_at TIMESTAMP, operation STRING"
```
This disables inference entirely (`inferColumnTypes: false`).

**Important:** When using explicit schema, all required columns must be included:
- `primary_key` column(s)
- `sequence_by` column
- `operation_column`

### 3. Schema Hints (Inference + Overrides)
Let Auto Loader infer most types, but override specific columns:
```yaml
tables:
  - name: customers
    source_path: customers/
    schema_hints:
      customer_id: STRING      # Force STRING instead of inferred type
      amount: "DECIMAL(10,2)"  # Force DECIMAL precision
```

**Note:** `schema` and `schema_hints` are mutually exclusive.

## Validation Failure Modes

The `on_failure` option controls what happens to records that fail validation:

| Mode | Behavior |
|------|----------|
| `quarantine` | Invalid records are filtered out and saved to a separate `{table}_quarantine` table for review |
| `drop` | Invalid records are silently filtered out (no quarantine table created) |
| `warn` | Invalid records flow through to the target table, but data quality warnings are logged |

```yaml
validation:
  rules:
    - name: valid_amount
      condition: "amount > 0"
  on_failure: quarantine  # or "drop" or "warn"
```

## Soft Delete Handling

ALIE implements soft delete by transforming DELETE operations into updates:

- DELETE operations set `is_deleted = true` and `deleted_at = current_timestamp()`
- Records remain in the table for audit purposes
- Query active records with `WHERE is_deleted = false`

## Python Transforms

For complex transformations beyond SQL expressions, use a Python file:

```yaml
tables:
  - name: orders
    source_path: orders/
    primary_key: order_id
    sequence_by: order_timestamp
    operation_column: operation
    transform:
      python_file: transforms/orders.py
```

Create the transform function in the specified path:

```python
# transforms/orders.py
from pyspark.sql import DataFrame
from pyspark.sql.functions import col, when, lit

def transform(df: DataFrame) -> DataFrame:
    """Transform function receives DataFrame, returns transformed DataFrame.

    This function is called after reading from the source table and before
    applying soft delete logic. Add computed columns or modify existing ones.
    """
    return df.withColumn(
        "order_category",
        when(col("amount") > 1000, lit("high_value"))
        .otherwise(lit("standard"))
    )
```

When using Python transforms, ALIE generates:
1. An intermediate `{table}_transformed` streaming table with the `@dp.table()` decorator
2. A CDC flow from the intermediate table to the target table

## Regeneration

Running `alie generate` again:

- **Overwrites** all generated files (SQL, YAML, workflows)
- **Preserves** user files (`alie.yml`, `transforms/*.py`)

Use `--dry-run` to preview changes before generating.

## Limitations

- GCS sources only (Google Cloud Storage)
- SCD Type 1 only (no Type 2 yet)
- Single pipeline per project
- Tables processed independently (no foreign key validation)

## Development

### Running Tests

```bash
pip install -e ".[dev]"
pytest
```

The test suite includes 91 tests covering:

| Test File | Coverage |
|-----------|----------|
| `test_models.py` | Pydantic model validation, schema/hints mutual exclusivity |
| `test_config.py` | YAML loading, config validation |
| `test_generator.py` | Code generation, template rendering |
| `test_integration.py` | End-to-end tests, CLI, idempotency, cross-file consistency |

### Project Structure

```
alie/
├── pyproject.toml
├── src/
│   └── alie/
│       ├── __init__.py
│       ├── cli.py           # CLI commands
│       ├── config.py        # Config loading/validation
│       ├── generator.py     # Code generation
│       ├── models.py        # Pydantic models
│       └── templates/       # Jinja2 templates
└── tests/
    ├── test_models.py       # Model validation tests
    ├── test_config.py       # Config loading tests
    ├── test_generator.py    # Generation tests
    └── test_integration.py  # Integration & CLI tests
```

## License

MIT
