# ALIE - Automated Lakehouse Ingestion Engine

## Project Overview

ALIE is a **configuration-driven ingestion framework** that generates LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration files. It provides a standardized abstraction layer for data ingestion, designed for organizations with scattered data systems across multiple microservices.

### Project Location

**IMPORTANT**: The ALIE generator package must be created **outside** the `.claude/` folder.

```
/Users/lucas.brabo/Desktop/ALIE/
├── .claude/                    # Knowledge base and documentation (DO NOT put code here)
│   ├── init.md                 # This specification file
│   ├── CLAUDE.md               # Agent instructions
│   ├── kb-lsdp/                # LSDP knowledge base
│   ├── kb-cicd/                # CI/CD knowledge base
│   └── URL_REFERENCE.md        # Documentation URLs
│
├── alie_generator/             # ← GENERATOR PACKAGE GOES HERE
│   ├── pyproject.toml          # Package configuration
│   ├── src/
│   │   └── alie/
│   │       ├── __init__.py
│   │       ├── cli.py          # CLI commands
│   │       ├── config.py       # YAML parser and validation
│   │       ├── generator.py    # Code generation logic
│   │       └── templates/      # Jinja2 templates
│   └── tests/
│       └── ...
│
└── README.md                   # Project overview
```

The `.claude/` folder contains:
- Knowledge bases for the AI agent
- This specification document
- Reference documentation

The `alie_generator/` folder will contain:
- The pip-installable Python package
- CLI implementation
- Template files for code generation
- Unit tests

### Core Principles

1. **Configuration over code**: Users define tables in YAML, generator produces pipeline code
2. **Code generation pattern**: Generated code is committed to git, enabling version control and review
3. **GCS-only ingestion**: All sources are Google Cloud Storage using Auto Loader
4. **Minimal physical layers**: Only raw + transactional tables (+ quarantine when validation enabled)
5. **Central distribution**: Generator is a pip-installable package

---

## Architecture

### Data Flow

```
GCS Source
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ STREAMING TABLE: {table}_raw                                │
│ - Auto Loader ingestion from GCS                            │
│ - Adds: processing_time, source_file, source_path           │
│ - TBLPROPERTIES: pipelines.reset.allowed = false            │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ [LOGICAL STEP: Validation Filter]                           │
│ - Optional, configured per table                            │
│ - Computes is_valid flag and validation_errors array        │
│ - Splits into valid (→ transactional) and invalid (→ quar.) │
└─────────────────────────────────────────────────────────────┘
    │                               │
    │ (valid records)               │ (invalid records)
    ▼                               ▼
┌──────────────────────┐    ┌─────────────────────────────────┐
│ [LOGICAL STEP:       │    │ STREAMING TABLE: {table}_quar.  │
│  Transform]          │    │ - Only created if validation on │
│ - Optional           │    │ - Includes validation_errors    │
│ - SQL expr or Python │    │ - quarantined_at timestamp      │
└──────────────────────┘    └─────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ STREAMING TABLE: {table} (transactional)                    │
│ - CDC with SCD Type 1                                       │
│ - Soft delete: is_deleted, deleted_at columns               │
│ - Final clean data for consumption                          │
└─────────────────────────────────────────────────────────────┘
```

### Physical Tables

| Table | Purpose | Always Created |
|-------|---------|----------------|
| `{table}_raw` | Raw ingestion from GCS with metadata | Yes |
| `{table}_quarantine` | Invalid records for review | Only if validation enabled |
| `{table}` | Final transactional table (SCD Type 1) | Yes |

### Logical Steps (Inline)

| Step | Purpose | When Applied |
|------|---------|--------------|
| Validation | Filter valid/invalid records | When `validation` configured |
| Transform | Modify columns before CDC | When `transform` configured |

---

## Configuration Schema

### Project-Level Configuration

```yaml
# alie.yml - Main configuration file

project:
  name: order-management                    # Project identifier
  catalog: my_catalog                       # Unity Catalog name
  schema: ingestion                         # Target schema
  source_bucket: gs://company-data/orders/  # GCS bucket base path

defaults:
  format: json                              # Default file format
  scd_type: 1                               # SCD Type (only 1 supported initially)
  soft_delete:
    enabled: true                           # Enable soft delete handling
    column: is_deleted                      # Boolean column name
    timestamp_column: deleted_at            # Timestamp column name
  autoloader:
    infer_column_types: true                # Infer types beyond strings
    rescued_data_column: _rescued_data      # Column for unparseable data
    schema_evolution_mode: addNewColumns    # How to handle new columns

tables:
  - name: customers
    # ... table configuration
```

### Table-Level Configuration

```yaml
tables:
  # Minimal configuration (uses all defaults)
  - name: customers
    source_path: customers/                 # Relative to source_bucket
    primary_key: customer_id                # For CDC
    sequence_by: updated_at                 # Ordering column for CDC
    operation_column: operation             # Column with INSERT/UPDATE/DELETE

  # Full configuration with all options
  - name: orders
    source_path: orders/
    primary_key: order_id
    sequence_by: order_timestamp
    operation_column: op                    # Custom operation column name

    # Override format
    format: parquet

    # Schema hints for specific columns
    schema_hints:
      order_id: STRING
      amount: "DECIMAL(10,2)"

    # Validation configuration
    validation:
      rules:
        - name: valid_amount
          condition: "amount > 0"
        - name: valid_status
          condition: "status IN ('pending', 'completed', 'cancelled')"
        - name: valid_customer
          condition: "customer_id IS NOT NULL"
      on_failure: quarantine               # quarantine | drop | warn

    # Transform configuration
    transform:
      # Option 1: Inline SQL expressions
      expressions:
        full_name: "CONCAT(first_name, ' ', last_name)"
        order_date: "CAST(order_timestamp AS DATE)"

      # Option 2: Python file for complex logic
      # python_file: transforms/orders.py

    # Override soft delete settings
    soft_delete:
      enabled: true
      column: is_deleted
      timestamp_column: deleted_at
```

### Transform Python File Format

When using `python_file` for transforms, the generator creates a Python pipeline file instead of SQL.

```python
# transforms/orders.py
from pyspark.sql import DataFrame
from pyspark.sql.functions import col, when, lit

def transform(df: DataFrame) -> DataFrame:
    """
    Transform function receives validated DataFrame, returns transformed DataFrame.

    Args:
        df: Input DataFrame from validated source (after validation filter if enabled)

    Returns:
        Transformed DataFrame ready for CDC processing
    """
    return df.withColumn(
        "order_category",
        when(col("amount") > 1000, lit("high_value"))
        .when(col("amount") > 100, lit("medium_value"))
        .otherwise(lit("low_value"))
    ).withColumn(
        "processed_date",
        col("order_timestamp").cast("date")
    )
```

---

## Soft Delete Mechanism

### The Problem

Standard CDC `APPLY AS DELETE WHEN operation = 'DELETE'` performs a **hard delete** - the record is removed from the table. For soft delete, we need records to remain with `is_deleted = true`.

### The Solution: Transform DELETE to UPDATE

When `soft_delete.enabled: true`, the generator transforms DELETE operations into UPDATEs before CDC:

1. Source sends `operation = 'DELETE'`
2. Before CDC, we add `is_deleted` and `deleted_at` columns
3. CDC has **NO** `APPLY AS DELETE` clause - all operations become upserts
4. DELETE operations result in `is_deleted = true` on the existing record

### Generated SQL Pattern

```sql
-- Transactional table with soft delete columns in schema
CREATE OR REFRESH STREAMING TABLE ${catalog}.${schema}.customers
  COMMENT "Current state of customers (SCD Type 1 with soft delete)";

-- CDC Flow: Transform DELETE to soft delete UPDATE
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.${schema}.customers
FROM (
  SELECT
    *,
    -- Soft delete: transform DELETE operation to is_deleted flag
    CASE
      WHEN operation = 'DELETE' THEN true
      ELSE COALESCE(is_deleted, false)
    END AS is_deleted,
    CASE
      WHEN operation = 'DELETE' THEN current_timestamp()
      ELSE deleted_at
    END AS deleted_at
  FROM STREAM ${catalog}.${raw_schema}.customers_validated
  WHERE is_valid = true
)
  KEYS (customer_id)
  SEQUENCE BY updated_at
  -- NO APPLY AS DELETE clause - deletes become updates with is_deleted=true
  COLUMNS * EXCEPT (
    _rescued_data,
    processing_time,
    source_file,
    source_path,
    is_valid,
    validation_errors,
    operation
  )
  STORED AS SCD TYPE 1;
```

### Key Points

- `is_deleted` and `deleted_at` are computed from the `operation` column
- CDC sees all operations as INSERT/UPDATE (no DELETE)
- Existing records with DELETE operation get `is_deleted = true`
- Users query with `WHERE is_deleted = false` for active records

---

## Python Transform Integration

### When SQL is Sufficient (Default)

For simple transforms, use SQL expressions in config:

```yaml
transform:
  expressions:
    full_name: "CONCAT(first_name, ' ', last_name)"
    amount_usd: "amount * exchange_rate"
```

This generates inline SQL in the CDC flow:

```sql
FROM (
  SELECT
    *,
    CONCAT(first_name, ' ', last_name) AS full_name,
    amount * exchange_rate AS amount_usd,
    -- soft delete logic...
  FROM STREAM ...
)
```

### When Python is Required

For complex transforms (lookups, ML scoring, external APIs), specify a Python file:

```yaml
transform:
  python_file: transforms/orders.py
```

### Generated Python Pipeline

When `python_file` is specified, the generator creates a Python notebook instead of SQL:

```python
# Generated: src/silver/orders.py
from pyspark import pipelines as dp
from pyspark.sql.functions import col, when, current_timestamp, coalesce, lit

# Import user's transform function
from transforms.orders import transform

# Create target table
dp.create_streaming_table(
    name="${catalog}.${schema}.orders",
    comment="Current state of orders (SCD Type 1 with soft delete)"
)

# CDC flow with Python transform
@dp.append_flow(target="${catalog}.${schema}.orders")
def orders_cdc_flow():
    # Read from validated source
    df = spark.readStream.table("${catalog}.${raw_schema}.orders_validated")

    # Filter valid records
    df = df.filter("is_valid = true")

    # Apply user transform
    df = transform(df)

    # Apply soft delete logic
    df = df.withColumn(
        "is_deleted",
        when(col("operation") == "DELETE", lit(True))
        .otherwise(coalesce(col("is_deleted"), lit(False)))
    ).withColumn(
        "deleted_at",
        when(col("operation") == "DELETE", current_timestamp())
        .otherwise(col("deleted_at"))
    )

    return df

# Note: For Python-based CDC, use dp.create_auto_cdc_flow()
# This is a simplified example - actual implementation uses AUTO CDC API
```

### Directory Structure with Python Transforms

```
generated_project/
├── src/
│   ├── bronze/
│   │   └── orders_raw.sql           # Always SQL
│   ├── validation/
│   │   └── orders_validated.sql     # Always SQL
│   ├── silver/
│   │   └── orders.py                # Python when python_file specified
│   └── transforms/                  # User's transform files (copied)
│       └── orders.py
```

---

## Configuration Validation

The generator validates configuration before generating code.

### Validation Rules

| Category | Rule | Error Message |
|----------|------|---------------|
| **Required Fields** | `project.name` must exist | "Missing required field: project.name" |
| | `project.catalog` must exist | "Missing required field: project.catalog" |
| | `project.schema` must exist | "Missing required field: project.schema" |
| | `project.source_bucket` must start with `gs://` | "source_bucket must be a GCS path (gs://...)" |
| **Table Config** | `name` must be valid identifier | "Table name '{name}' is not a valid SQL identifier" |
| | `source_path` must exist | "Missing source_path for table '{name}'" |
| | `primary_key` must exist | "Missing primary_key for table '{name}'" |
| | `sequence_by` must exist | "Missing sequence_by for table '{name}'" |
| | `operation_column` must exist | "Missing operation_column for table '{name}'" |
| **Files** | Python transform file must exist | "Transform file not found: {path}" |
| **Types** | `schema_hints` must use valid Spark SQL types | "Invalid type '{type}' in schema_hints for '{column}'" |
| **Uniqueness** | Table names must be unique | "Duplicate table name: '{name}'" |
| **Format** | `format` must be valid | "Invalid format '{format}'. Must be one of: json, csv, parquet, avro" |

### Validation Command

```bash
# Validate without generating
alie validate

# Output on success:
# ✓ Configuration valid: 3 tables defined

# Output on failure:
# ✗ Validation failed:
#   - Line 15: Missing primary_key for table 'orders'
#   - Line 28: Transform file not found: transforms/products.py
```

---

## Regeneration Strategy

### Behavior

Running `alie generate` again:

1. **Overwrites all generated files** - No merge, full replacement
2. **Preserves user files** - Transform Python files are never overwritten
3. **Shows diff summary** - Lists what will change before writing

### File Ownership

| File Type | Owned By | On Regenerate |
|-----------|----------|---------------|
| `src/bronze/*.sql` | Generator | Overwritten |
| `src/validation/*.sql` | Generator | Overwritten |
| `src/silver/*.sql` | Generator | Overwritten |
| `src/silver/*.py` | Generator | Overwritten |
| `transforms/*.py` | User | Never touched |
| `databricks.yml` | Generator | Overwritten |
| `resources/*.yml` | Generator | Overwritten |
| `.github/workflows/*.yml` | Generator | Overwritten |
| `alie.yml` | User | Never touched |

### Safe Regeneration Workflow

```bash
# 1. Make changes to alie.yml
vim alie.yml

# 2. Preview changes (dry run)
alie generate --dry-run

# Output:
# Files to be created:
#   + src/bronze/new_table_raw.sql
# Files to be modified:
#   ~ src/silver/orders.sql
#   ~ databricks.yml
# Files unchanged:
#   = src/bronze/customers_raw.sql (no changes)

# 3. Generate if changes look correct
alie generate

# 4. Review and commit
git diff
git add .
git commit -m "Add new_table to ingestion pipeline"
```

### Customization Escape Hatch

If you need to customize generated code:

1. **Prefer configuration** - Add options to `alie.yml` for common customizations
2. **Use transforms** - Put custom logic in `transforms/*.py` files
3. **Fork if necessary** - Copy generated file, rename, remove from generation (last resort)

---

## Generated Code Structure

The generator produces a complete Databricks Asset Bundle:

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
│   ├── silver/
│   │   ├── customers.sql          # CDC to transactional (SQL)
│   │   └── orders.py              # CDC with Python transform
│   └── transforms/                # User's transform files
│       └── orders.py
└── .github/
    └── workflows/
        ├── validate.yml           # PR validation
        ├── deploy-dev.yml         # Dev deployment
        └── deploy-prod.yml        # Prod deployment
```

### Generated SQL Examples

#### Raw Table (Always Generated)

```sql
-- src/bronze/customers_raw.sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${raw_schema}.customers_raw
  TBLPROPERTIES (
    "quality" = "raw",
    "pipelines.reset.allowed" = false
  )
AS SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file,
  _metadata.file_path AS source_path
FROM STREAM read_files(
  "${source_bucket}/customers/",
  format => "json",
  inferColumnTypes => "true",
  rescuedDataColumn => "_rescued_data"
);
```

#### Validation Layer (When Enabled)

```sql
-- src/validation/customers_validated.sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${raw_schema}.customers_validated
  COMMENT "Customer records with validation flags"
  TBLPROPERTIES ("quality" = "validated")
AS SELECT
  *,
  -- Single is_valid flag
  (
    customer_id IS NOT NULL
    AND name IS NOT NULL
    AND rlike(email, '^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$')
  ) AS is_valid,

  -- Validation errors for debugging
  ARRAY_COMPACT(ARRAY(
    CASE WHEN customer_id IS NULL THEN 'missing_customer_id' END,
    CASE WHEN name IS NULL THEN 'missing_name' END,
    CASE WHEN NOT rlike(email, '^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$')
         THEN 'invalid_email' END
  )) AS validation_errors
FROM STREAM ${catalog}.${raw_schema}.customers_raw;

-- src/validation/customers_quarantine.sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${raw_schema}.customers_quarantine
  COMMENT "Records that failed validation"
  TBLPROPERTIES ("quality" = "quarantine")
AS SELECT
  *,
  current_timestamp() AS quarantined_at
FROM STREAM ${catalog}.${raw_schema}.customers_validated
WHERE is_valid = false;
```

#### Transactional Table with Soft Delete (SQL)

```sql
-- src/silver/customers.sql
-- Target table for CDC with soft delete
CREATE OR REFRESH STREAMING TABLE ${catalog}.${schema}.customers
  COMMENT "Current state of customers (SCD Type 1 with soft delete)";

-- CDC Flow: Transform DELETE to soft delete, then apply changes
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.${schema}.customers
FROM (
  SELECT
    customer_id,
    name,
    email,
    address,
    updated_at,
    -- Soft delete transformation
    CASE
      WHEN operation = 'DELETE' THEN true
      ELSE COALESCE(is_deleted, false)
    END AS is_deleted,
    CASE
      WHEN operation = 'DELETE' THEN current_timestamp()
      ELSE deleted_at
    END AS deleted_at
  FROM STREAM ${catalog}.${raw_schema}.customers_validated
  WHERE is_valid = true
)
  KEYS (customer_id)
  SEQUENCE BY updated_at
  STORED AS SCD TYPE 1;
```

#### With SQL Transform Expressions

```sql
-- When transform.expressions is configured
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.${schema}.customers
FROM (
  SELECT
    customer_id,
    -- Generated transform expressions
    CONCAT(first_name, ' ', last_name) AS full_name,
    UPPER(country_code) AS country_code_normalized,
    updated_at,
    -- Soft delete transformation
    CASE WHEN operation = 'DELETE' THEN true ELSE COALESCE(is_deleted, false) END AS is_deleted,
    CASE WHEN operation = 'DELETE' THEN current_timestamp() ELSE deleted_at END AS deleted_at
  FROM STREAM ${catalog}.${raw_schema}.customers_validated
  WHERE is_valid = true
)
  KEYS (customer_id)
  SEQUENCE BY updated_at
  STORED AS SCD TYPE 1;
```

---

## Generator CLI

### Installation

```bash
pip install alie-generator
```

### Commands

```bash
# Initialize new project with template alie.yml
alie init my-project

# Validate configuration without generating
alie validate

# Generate pipeline code
alie generate

# Show what would be generated (dry run)
alie generate --dry-run

# Generate with verbose output
alie generate --verbose
```

### Generator Workflow

```
┌─────────────────────────────────────────┐
│ 1. Read alie.yml                        │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ 2. Validate configuration               │
│    - Required fields present            │
│    - Valid formats, types               │
│    - Python transform files exist       │
│    - Table names unique                 │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ 3. Generate SQL/Python files            │
│    - Raw tables (always, SQL)           │
│    - Validation tables (if configured)  │
│    - Transactional tables (SQL/Python)  │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ 4. Generate bundle configuration        │
│    - databricks.yml                     │
│    - resources/pipeline.yml             │
│    - resources/job.yml                  │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ 5. Generate GitHub Actions workflows    │
│    - validate.yml                       │
│    - deploy-dev.yml                     │
│    - deploy-prod.yml                    │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ 6. Write files to disk                  │
│    - Compare with existing (dry-run)    │
│    - Write changes                      │
│    - Report summary                     │
└─────────────────────────────────────────┘
```

---

## Bundle Configuration

### Generated databricks.yml

```yaml
bundle:
  name: ${project.name}-ingestion

variables:
  catalog:
    description: Unity Catalog name
    default: ${project.catalog}
  schema:
    description: Target schema for transactional tables
    default: ${project.schema}
  raw_schema:
    description: Schema for raw and validation tables
    default: ${project.schema}_raw
  source_bucket:
    description: GCS source bucket
    default: ${project.source_bucket}
  service_principal:
    description: Service principal for production run_as
    default: ""
  schedule_pause_status:
    description: Job schedule pause status
    default: "PAUSED"

workspace:
  host: ${var.databricks_host}

resources:
  pipelines:
    ${project.name}_pipeline:
      name: ${bundle.name}-pipeline
      edition: ADVANCED
      serverless: true
      photon: true
      catalog: ${var.catalog}
      target: ${var.schema}
      libraries:
        - file:
            path: src/bronze/
        - file:
            path: src/validation/
        - file:
            path: src/silver/
      configuration:
        catalog: ${var.catalog}
        schema: ${var.schema}
        raw_schema: ${var.raw_schema}
        source_bucket: ${var.source_bucket}

targets:
  local:
    mode: development
    default: true
    presets:
      name_prefix: "${workspace.current_user.short_name}_"

  dev:
    mode: development
    run_as:
      service_principal_name: ${var.service_principal}

  prd:
    mode: production
    run_as:
      service_principal_name: ${var.service_principal}
    variables:
      schedule_pause_status: "UNPAUSED"
```

---

## Development Workflow

### 1. Create Configuration

```bash
# Create new project
mkdir my-ingestion && cd my-ingestion

# Initialize with template
alie init .

# Edit alie.yml with table definitions
vim alie.yml
```

### 2. Generate Code

```bash
# Validate first
alie validate

# Generate pipeline code
alie generate
```

### 3. Test Locally

```bash
# Deploy to local development target
databricks bundle deploy -t local

# Run pipeline
databricks bundle run -t local my-project_pipeline
```

### 4. Commit and Deploy

```bash
# Commit generated code
git add .
git commit -m "Add customer ingestion pipeline"
git push

# GitHub Actions handles deployment to dev/prod
```

---

## Error Handling

### Validation Errors

When validation is enabled and `on_failure: quarantine`:
- Invalid records go to `{table}_quarantine`
- `validation_errors` array shows exactly what failed
- `quarantined_at` timestamp for auditing

### Schema Evolution

Auto Loader handles schema changes:
- New columns added automatically (`addNewColumns` mode)
- Type mismatches captured in `_rescued_data` column
- Schema hints override inference for critical columns

### Processing Failures

- Raw tables have `pipelines.reset.allowed = false` to prevent data loss
- Checkpointing ensures exactly-once processing
- Event logs capture all pipeline activity

---

## Limitations

1. **GCS Only**: Currently only supports Google Cloud Storage sources
2. **SCD Type 1 Only**: SCD Type 2 not yet implemented
3. **Single Pipeline**: One pipeline per project (multiple tables)
4. **No Cross-Table Dependencies**: Tables are processed independently (no foreign key validation)
5. **SQL-First**: Complex transforms require Python file

---

## Future Enhancements

- [ ] SCD Type 2 support
- [ ] Additional source types (S3, Azure Blob)
- [ ] Data quality metrics dashboard
- [ ] Automated reprocessing of quarantine records
- [ ] Schema registry integration
- [ ] Lineage tracking
- [ ] Cross-table dependency ordering
- [ ] Hard delete option (for compliance)

---

## Implementation Tasks

When implementing this project, follow these phases:

### Phase 1: Generator Core
1. Create Python package structure (`alie-generator`)
2. Implement YAML configuration parser with validation
3. Implement SQL template engine (Jinja2)
4. Generate raw table SQL
5. Generate transactional table SQL with soft delete CDC

### Phase 2: Validation Support
1. Add validation configuration parsing
2. Generate validation layer SQL with `is_valid` flag
3. Generate quarantine table SQL
4. Implement ARRAY_COMPACT pattern for error collection

### Phase 3: Transform Support
1. Add transform configuration parsing
2. Implement SQL expression transforms (inline)
3. Implement Python file transform integration
4. Generate Python pipeline files when needed

### Phase 4: Bundle Generation
1. Generate databricks.yml with variables
2. Generate pipeline resource YAML
3. Generate job resource YAML
4. Generate GitHub Actions workflows

### Phase 5: CLI and Distribution
1. Implement CLI with Click/Typer
2. Add `init`, `validate`, `generate` commands
3. Add dry-run and verbose modes
4. Package for PyPI distribution
5. Write user documentation

---

## Reference

### Knowledge Base Files
- Auto Loader: `.claude/kb-lsdp/09-autoloader.md`
- CDC/SCD: `.claude/kb-lsdp/06-cdc.md`
- Data Quality: `.claude/kb-lsdp/05-data-quality.md`
- SQL Reference: `.claude/kb-lsdp/02-sql-reference.md`
- Bundle YAML: `.claude/kb-cicd/02-bundle-yaml.md`
- GitHub Actions: `.claude/kb-cicd/05-github-actions.md`

### Documentation URLs
- Auto Loader: https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/
- LSDP: https://docs.databricks.com/aws/en/ldp/
- Asset Bundles: https://docs.databricks.com/aws/en/dev-tools/bundles/
