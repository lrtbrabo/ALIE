# ALIE Configuration Reference

Complete reference for the `alie.yml` configuration file.

## Table of Contents

- [Quick Example](#quick-example)
- [Project Configuration](#project-configuration)
- [Defaults Configuration](#defaults-configuration)
- [Table Configuration](#table-configuration)
- [Validation Configuration](#validation-configuration)
- [Transform Configuration](#transform-configuration)
- [Full Schema](#full-schema)

---

## Quick Example

```yaml
# alie.yml - Minimal working configuration
project:
  name: order_management
  catalog: my_catalog
  schema: ingestion
  source_path: /Volumes/my_catalog/ingestion/raw_data

tables:
  - name: customers
    source_path: customers/
    primary_key: customer_id
    sequence_by: updated_at
    operation_column: operation
```

---

## Project Configuration

The `project` section defines project-level settings.

```yaml
project:
  name: order_management                    # Required
  catalog: my_catalog                       # Required
  schema: ingestion                         # Required
  source_path: /Volumes/catalog/schema/vol  # Required
  workspace_host: https://...databricks.net # Optional
```

### Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Project identifier. Used for bundle naming. Must be a valid SQL identifier. |
| `catalog` | string | Yes | Unity Catalog name where tables will be created. |
| `schema` | string | Yes | Target schema for transactional tables. Raw tables go to `{schema}_raw`. |
| `source_path` | string | Yes | Base path for source data. See [Supported Storage](#supported-storage). |
| `source_bucket` | string | No | **Deprecated.** Alias for `source_path` (backward compatibility). |
| `workspace_host` | string | No | Databricks workspace URL. If omitted, uses `~/.databrickscfg` profile. |

### Supported Storage

The `source_path` accepts:

| Type | Prefix | Example |
|------|--------|---------|
| **Unity Catalog Volumes** (recommended) | `/Volumes/` | `/Volumes/catalog/schema/volume/path/` |
| Google Cloud Storage | `gs://` | `gs://bucket-name/path/` |
| Amazon S3 | `s3://` or `s3a://` | `s3://bucket-name/path/` |
| Azure Data Lake Gen2 | `abfss://` | `abfss://container@account.dfs.core.windows.net/path/` |
| Azure Blob Storage | `wasbs://` | `wasbs://container@account.blob.core.windows.net/path/` |

**Recommendation:** Use Unity Catalog Volumes for cloud-agnostic deployments.

### Workspace Host

When `workspace_host` is provided, it's included in the generated `databricks.yml`:

```yaml
# Generated databricks.yml
bundle:
  name: order_management-ingestion

workspace:
  host: https://adb-123456789.4.azuredatabricks.net
```

If omitted, the Databricks CLI will use the host from your configured profile.

---

## Defaults Configuration

The `defaults` section sets default values for all tables.

```yaml
defaults:
  format: json                              # Default file format
  scd_type: 1                               # SCD type (only 1 supported)
  soft_delete:
    enabled: true                           # Enable soft delete handling
    column: is_deleted                      # Boolean flag column
    timestamp_column: deleted_at            # Deletion timestamp column
  autoloader:
    infer_column_types: true                # Infer types beyond strings
    rescued_data_column: _rescued_data      # Column for unparseable data
    schema_evolution_mode: addNewColumns    # Schema evolution strategy
```

### Format Options

| Format | Description |
|--------|-------------|
| `json` | JSON files (default) |
| `csv` | CSV files |
| `parquet` | Parquet files |
| `avro` | Avro files |

### Soft Delete

When `soft_delete.enabled: true`, DELETE operations are transformed:

```sql
-- Instead of deleting records:
-- DELETE FROM customers WHERE customer_id = 123

-- Records are soft-deleted:
UPDATE customers SET
  is_deleted = true,
  deleted_at = current_timestamp()
WHERE customer_id = 123
```

Query active records: `SELECT * FROM customers WHERE is_deleted = false`

### Auto Loader Options

| Option | Values | Description |
|--------|--------|-------------|
| `infer_column_types` | `true`/`false` | Infer types beyond STRING |
| `rescued_data_column` | string | Column name for unparseable data |
| `schema_evolution_mode` | see below | How to handle new columns |

**Schema Evolution Modes:**

| Mode | Behavior |
|------|----------|
| `addNewColumns` | Automatically add new columns to schema |
| `rescue` | Put new columns in rescued data column |
| `failOnNewColumns` | Fail pipeline on new columns |
| `none` | Ignore new columns |

---

## Table Configuration

Each table in the `tables` list defines an ingestion pipeline.

```yaml
tables:
  - name: customers                         # Required
    source_path: customers/                 # Required
    primary_key: customer_id                # Required (string or list)
    sequence_by: updated_at                 # Required
    operation_column: operation             # Required

    # Optional overrides
    format: parquet                         # Override default format
    schema: "col1 TYPE, col2 TYPE"         # Explicit schema (no inference)
    schema_hints:                           # Type hints (with inference)
      amount: "DECIMAL(10,2)"

    # Optional features
    validation: { ... }                     # Data quality rules
    transform: { ... }                      # Column transformations
```

### Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Table name. Must be a valid SQL identifier. |
| `source_path` | string | Path relative to `project.source_path`. |
| `primary_key` | string or list | Primary key column(s) for CDC. |
| `sequence_by` | string | Column for ordering CDC operations. |
| `operation_column` | string | Column containing INSERT/UPDATE/DELETE values. |

### Primary Key

Can be a single column or composite key:

```yaml
# Single column
primary_key: customer_id

# Composite key
primary_key:
  - order_id
  - line_item_id
```

### Schema Options

**Option 1: Full Inference (Default)**
```yaml
tables:
  - name: customers
    source_path: customers/
    # No schema specified - Auto Loader infers all types
```

**Option 2: Explicit Schema**
```yaml
tables:
  - name: customers
    source_path: customers/
    schema: "customer_id STRING, name STRING, amount DECIMAL(10,2), updated_at TIMESTAMP, operation STRING"
```
Disables type inference. Must include all required columns.

**Option 3: Schema Hints**
```yaml
tables:
  - name: customers
    source_path: customers/
    schema_hints:
      customer_id: STRING
      amount: "DECIMAL(10,2)"
```
Uses inference but overrides specific column types.

> **Note:** `schema` and `schema_hints` are mutually exclusive.

---

## Validation Configuration

Add data quality rules to filter invalid records.

```yaml
validation:
  rules:
    - name: valid_amount
      condition: "amount > 0"
    - name: valid_status
      condition: "status IN ('pending', 'completed', 'cancelled')"
    - name: required_email
      condition: "email IS NOT NULL"
  on_failure: quarantine
```

### Validation Rules

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Rule identifier (for error messages) |
| `condition` | string | SQL boolean expression |

### Failure Modes

| Mode | Behavior | Tables Created |
|------|----------|----------------|
| `quarantine` | Invalid records saved to separate table | `{table}_validated`, `{table}_quarantine` |
| `drop` | Invalid records silently filtered | `{table}_validated` |
| `warn` | Records pass through with warnings logged | None (validation in target table) |

### Generated Tables

With `on_failure: quarantine`:

```
{table}_raw → {table}_validated → {table}
                    ↓
              {table}_quarantine
```

The `{table}_validated` table adds:
- `is_valid` (boolean): True if all rules pass
- `validation_errors` (array): Names of failed rules

---

## Transform Configuration

Add computed columns or apply transformations.

### SQL Expressions

```yaml
transform:
  expressions:
    full_name: "CONCAT(first_name, ' ', last_name)"
    order_date: "CAST(order_timestamp AS DATE)"
    price_with_tax: "price * 1.1"
```

### Python Transforms

For complex logic, use a Python file:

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
    """Transform raw data before CDC processing."""
    return df.withColumn(
        "order_category",
        when(col("amount") > 1000, lit("high_value"))
        .otherwise(lit("standard"))
    )
```

> **Note:** `expressions` and `python_file` are mutually exclusive.

---

## Full Schema

Complete annotated schema with all options:

```yaml
# ═══════════════════════════════════════════════════════════════════
# ALIE Configuration File
# ═══════════════════════════════════════════════════════════════════

# ───────────────────────────────────────────────────────────────────
# PROJECT CONFIGURATION
# ───────────────────────────────────────────────────────────────────
project:
  # Project identifier - used in bundle and resource naming
  # Type: string (valid SQL identifier)
  # Required: yes
  name: order_management

  # Unity Catalog name
  # Type: string (valid SQL identifier)
  # Required: yes
  catalog: my_catalog

  # Target schema for transactional tables
  # Raw tables will be created in {schema}_raw
  # Type: string (valid SQL identifier)
  # Required: yes
  schema: ingestion

  # Base path for source data files
  # Type: string (Volume path or cloud storage URL)
  # Required: yes
  # Supported:
  #   - /Volumes/catalog/schema/volume/  (recommended)
  #   - gs://bucket/path/
  #   - s3://bucket/path/
  #   - abfss://container@account.dfs.core.windows.net/path/
  #   - wasbs://container@account.blob.core.windows.net/path/
  source_path: /Volumes/my_catalog/ingestion/raw_data

  # Databricks workspace URL (optional)
  # Type: string (HTTPS URL)
  # Required: no
  # If omitted, uses ~/.databrickscfg profile
  workspace_host: https://adb-123456789.4.azuredatabricks.net

# ───────────────────────────────────────────────────────────────────
# DEFAULTS CONFIGURATION
# ───────────────────────────────────────────────────────────────────
defaults:
  # Default file format for all tables
  # Type: string (json | csv | parquet | avro)
  # Default: json
  format: json

  # SCD type for CDC processing
  # Type: integer (only 1 supported currently)
  # Default: 1
  scd_type: 1

  # Soft delete configuration
  soft_delete:
    # Enable soft delete handling
    # Type: boolean
    # Default: true
    enabled: true

    # Column name for deleted flag
    # Type: string (valid SQL identifier)
    # Default: is_deleted
    column: is_deleted

    # Column name for deletion timestamp
    # Type: string (valid SQL identifier)
    # Default: deleted_at
    timestamp_column: deleted_at

  # Auto Loader configuration
  autoloader:
    # Infer column types beyond STRING
    # Type: boolean
    # Default: true
    infer_column_types: true

    # Column name for unparseable data
    # Type: string (valid SQL identifier)
    # Default: _rescued_data
    rescued_data_column: _rescued_data

    # Schema evolution mode
    # Type: string (addNewColumns | rescue | failOnNewColumns | none)
    # Default: addNewColumns
    schema_evolution_mode: addNewColumns

# ───────────────────────────────────────────────────────────────────
# TABLES CONFIGURATION
# ───────────────────────────────────────────────────────────────────
tables:
  # ─────────────────────────────────────────────────────────────────
  # Table 1: Minimal configuration
  # ─────────────────────────────────────────────────────────────────
  - name: customers
    source_path: customers/
    primary_key: customer_id
    sequence_by: updated_at
    operation_column: operation

  # ─────────────────────────────────────────────────────────────────
  # Table 2: With validation and schema hints
  # ─────────────────────────────────────────────────────────────────
  - name: orders
    source_path: orders/
    primary_key: order_id
    sequence_by: order_timestamp
    operation_column: op

    # Override default format
    format: json

    # Type hints for specific columns (inference still active)
    schema_hints:
      order_id: STRING
      amount: "DECIMAL(10,2)"

    # Data quality validation
    validation:
      rules:
        - name: valid_amount
          condition: "amount > 0"
        - name: valid_status
          condition: "status IN ('pending', 'completed', 'cancelled')"
      # Failure mode: quarantine | drop | warn
      on_failure: quarantine

  # ─────────────────────────────────────────────────────────────────
  # Table 3: With transforms
  # ─────────────────────────────────────────────────────────────────
  - name: products
    source_path: products/
    primary_key: product_id
    sequence_by: modified_at
    operation_column: operation

    # SQL expression transforms
    transform:
      expressions:
        full_name: "CONCAT(brand, ' ', product_name)"
        price_with_tax: "price * 1.1"

  # ─────────────────────────────────────────────────────────────────
  # Table 4: With explicit schema (no inference)
  # ─────────────────────────────────────────────────────────────────
  - name: inventory
    source_path: inventory/
    primary_key:
      - warehouse_id
      - product_id
    sequence_by: last_updated
    operation_column: op

    # Explicit schema disables type inference
    schema: |
      warehouse_id STRING,
      product_id STRING,
      quantity INT,
      last_updated TIMESTAMP,
      op STRING

  # ─────────────────────────────────────────────────────────────────
  # Table 5: With Python transforms
  # ─────────────────────────────────────────────────────────────────
  - name: events
    source_path: events/
    primary_key: event_id
    sequence_by: event_timestamp
    operation_column: operation

    transform:
      python_file: transforms/events.py
```

---

## Generated Output

For each table, ALIE generates:

| File | Description |
|------|-------------|
| `src/bronze/{table}_raw.sql` | Auto Loader ingestion from source |
| `src/validation/{table}_validated.sql` | Validation layer (if validation enabled) |
| `src/validation/{table}_quarantine.sql` | Quarantine table (if on_failure: quarantine) |
| `src/silver/{table}.sql` | CDC processing to transactional table |

Plus bundle configuration:

| File | Description |
|------|-------------|
| `databricks.yml` | Databricks Asset Bundle configuration |
| `resources/pipeline.yml` | LSDP pipeline definition |
| `resources/job.yml` | Job to run the pipeline |
| `.github/workflows/*.yml` | CI/CD workflows |

---

## See Also

- [README.md](../README.md) - Quick start and overview
- [Databricks Auto Loader](https://docs.databricks.com/ingestion/auto-loader/)
- [Lakeflow Declarative Pipelines](https://docs.databricks.com/workflows/delta-live-tables/)
- [Databricks Asset Bundles](https://docs.databricks.com/dev-tools/bundles/)
