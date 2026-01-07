# ALIE - Automated Lakehouse Ingestion Engine

A configuration-driven code generator that produces LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration files.
Rede D'Or Sao Luiz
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
    schema_evolution_mode: addNewColumns  # How to handle new columns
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
      on_failure: quarantine              # quarantine | drop | warn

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

## Soft Delete Handling

ALIE implements soft delete by transforming DELETE operations into updates:

- DELETE operations set `is_deleted = true` and `deleted_at = current_timestamp()`
- Records remain in the table for audit purposes
- Query active records with `WHERE is_deleted = false`

## Python Transforms

For complex transformations, use a Python file:

```yaml
transform:
  python_file: transforms/orders.py
```

Create the transform function:

```python
# transforms/orders.py
from pyspark.sql import DataFrame
from pyspark.sql.functions import col, when, lit

def transform(df: DataFrame) -> DataFrame:
    """Transform function receives DataFrame, returns transformed DataFrame."""
    return df.withColumn(
        "order_category",
        when(col("amount") > 1000, lit("high_value"))
        .otherwise(lit("standard"))
    )
```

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
cd alie_generator
pip install -e ".[dev]"
pytest
```

### Project Structure

```
alie_generator/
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
    ├── test_models.py
    ├── test_config.py
    └── test_generator.py
```

## License

MIT
