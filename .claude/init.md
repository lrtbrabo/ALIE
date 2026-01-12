# ALIE - Automated Lakehouse Ingestion Engine

## Project Overview

ALIE is a **configuration-driven code generator** that produces LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration files. It provides a standardized abstraction layer for data ingestion into Databricks Lakehouses.

### Core Principles

1. **Configuration over code**: Users define tables in YAML, generator produces pipeline code
2. **Code generation pattern**: Generated code is committed to git, enabling version control and review
3. **Cloud-agnostic storage**: Supports Unity Catalog Volumes (recommended), GCS, S3, Azure Blob/ADLS
4. **Minimal physical layers**: Raw + transactional tables (+ validation/quarantine when enabled)
5. **Central distribution**: Generator is a pip-installable package

---

## Project Structure

```
/Users/lucas.brabo/Desktop/ALIE/
├── .claude/                        # Knowledge base and documentation
│   ├── init.md                     # This specification file
│   ├── CLAUDE.md                   # Agent instructions
│   ├── kb-lsdp/                    # LSDP knowledge base
│   ├── kb-cicd/                    # CI/CD knowledge base
│   └── URL_REFERENCE.md            # Documentation URLs
│
├── src/
│   └── alie/
│       ├── __init__.py             # Package version
│       ├── cli.py                  # CLI commands (Click)
│       ├── config.py               # YAML loading and validation
│       ├── generator.py            # Code generation logic
│       ├── models.py               # Pydantic models
│       └── templates/              # Jinja2 templates
│           ├── databricks.yml.j2
│           ├── pipeline.yml.j2
│           ├── job.yml.j2
│           ├── raw_table.sql.j2
│           ├── validated_table.sql.j2
│           ├── quarantine_table.sql.j2
│           ├── transactional_table.sql.j2
│           ├── python_transform.py.j2
│           ├── alie_template.yml.j2
│           └── github_workflows/
│               ├── validate.yml.j2
│               ├── deploy-dev.yml.j2
│               └── deploy-prod.yml.j2
│
├── tests/
│   ├── test_models.py              # Pydantic model validation (40 tests)
│   ├── test_config.py              # YAML loading tests (18 tests)
│   ├── test_generator.py           # Code generation tests (27 tests)
│   └── test_integration.py         # End-to-end tests (31 tests)
│
├── docs/
│   └── CONFIG_REFERENCE.md         # Complete configuration schema
│
├── test-project/                   # Example project (ingestion schema)
├── test-project-2/                 # Example project (sales schema)
│
├── pyproject.toml                  # Package configuration
└── README.md                       # Project documentation
```

---

## Data Models (Pydantic)

### Core Models in `src/alie/models.py`

```python
from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, Field, field_validator, model_validator

# Validation helpers
def is_valid_sql_identifier(name: str) -> bool:
    """Check if name is a valid SQL identifier."""
    import re
    return bool(re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name))

def is_valid_spark_type(type_str: str) -> bool:
    """Validate Spark SQL data types."""
    base_types = {
        'STRING', 'INT', 'INTEGER', 'BIGINT', 'SMALLINT', 'TINYINT',
        'FLOAT', 'DOUBLE', 'BOOLEAN', 'DATE', 'TIMESTAMP', 'BINARY',
        'DECIMAL', 'NUMERIC', 'LONG', 'SHORT', 'BYTE'
    }
    upper = type_str.upper().strip()
    # Handle DECIMAL(p,s) and NUMERIC(p,s)
    if upper.startswith(('DECIMAL', 'NUMERIC')):
        return True
    # Handle complex types
    if upper.startswith(('ARRAY<', 'MAP<', 'STRUCT<')):
        return True
    return upper in base_types


class SoftDeleteConfig(BaseModel):
    """Soft delete configuration."""
    enabled: bool = True
    column: str = "is_deleted"
    timestamp_column: str = "deleted_at"

    @field_validator("column", "timestamp_column")
    @classmethod
    def validate_column_names(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"'{v}' is not a valid column name")
        return v


class AutoloaderConfig(BaseModel):
    """Auto Loader configuration."""
    infer_column_types: bool = True
    rescued_data_column: str = "_rescued_data"
    schema_evolution_mode: str = "addNewColumns"

    @field_validator("schema_evolution_mode")
    @classmethod
    def validate_schema_evolution_mode(cls, v: str) -> str:
        valid_modes = {"addNewColumns", "rescue", "failOnNewColumns", "none"}
        if v not in valid_modes:
            raise ValueError(f"Invalid schema_evolution_mode: {v}")
        return v


class DefaultsConfig(BaseModel):
    """Default configuration for all tables."""
    format: str = "json"
    scd_type: int = 1
    soft_delete: SoftDeleteConfig = Field(default_factory=SoftDeleteConfig)
    autoloader: AutoloaderConfig = Field(default_factory=AutoloaderConfig)

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        valid_formats = {"json", "csv", "parquet", "avro"}
        if v.lower() not in valid_formats:
            raise ValueError(f"Invalid format: {v}")
        return v.lower()


class ValidationRule(BaseModel):
    """Single validation rule."""
    name: str
    condition: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Rule name '{v}' is not a valid identifier")
        return v


class ValidationConfig(BaseModel):
    """Validation configuration for a table."""
    rules: list[ValidationRule]
    on_failure: str = "quarantine"

    @field_validator("on_failure")
    @classmethod
    def validate_on_failure(cls, v: str) -> str:
        valid_modes = {"quarantine", "drop", "warn"}
        if v.lower() not in valid_modes:
            raise ValueError(f"Invalid on_failure mode: {v}")
        return v.lower()


class TransformConfig(BaseModel):
    """Transform configuration - either SQL expressions or Python file."""
    expressions: Optional[dict[str, str]] = None
    python_file: Optional[str] = None

    @model_validator(mode="after")
    def validate_transform(self) -> "TransformConfig":
        if self.expressions and self.python_file:
            raise ValueError("Cannot specify both 'expressions' and 'python_file'")
        if not self.expressions and not self.python_file:
            raise ValueError("Must specify either 'expressions' or 'python_file'")
        return self


class TableConfig(BaseModel):
    """Configuration for a single table."""
    name: str
    source_path: str
    primary_key: str | list[str]
    sequence_by: str
    operation_column: str = "operation"
    format: Optional[str] = None
    schema: Optional[str] = Field(default=None)
    schema_hints: Optional[dict[str, str]] = None
    validation: Optional[ValidationConfig] = None
    transform: Optional[TransformConfig] = None
    soft_delete: Optional[SoftDeleteConfig] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Table name '{v}' is not a valid identifier")
        return v

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        valid_formats = {"json", "csv", "parquet", "avro"}
        if v.lower() not in valid_formats:
            raise ValueError(f"Invalid format: {v}")
        return v.lower()

    @model_validator(mode="after")
    def validate_schema_options(self) -> "TableConfig":
        if self.schema and self.schema_hints:
            raise ValueError("Cannot specify both 'schema' and 'schema_hints'")
        return self

    @property
    def primary_key_list(self) -> list[str]:
        if isinstance(self.primary_key, str):
            return [self.primary_key]
        return self.primary_key

    @property
    def has_validation(self) -> bool:
        return self.validation is not None

    @property
    def has_transform(self) -> bool:
        return self.transform is not None

    @property
    def has_explicit_schema(self) -> bool:
        return self.schema is not None


class ProjectConfig(BaseModel):
    """Project-level configuration."""
    name: str
    catalog: str
    schema_name: str = Field(alias="schema")
    source_path: Optional[str] = Field(default=None)
    source_bucket: Optional[str] = Field(default=None)  # Backward compat
    workspace_host: Optional[str] = Field(default=None)

    @field_validator("name", "catalog")
    @classmethod
    def validate_identifiers(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"'{v}' is not a valid identifier")
        return v

    @field_validator("workspace_host")
    @classmethod
    def validate_workspace_host(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not v.startswith("https://"):
            raise ValueError(f"workspace_host must be HTTPS URL, got '{v}'")
        return v.rstrip("/")

    @model_validator(mode="after")
    def validate_source_location(self) -> "ProjectConfig":
        # Handle backward compatibility
        if self.source_path is None and self.source_bucket is not None:
            self.source_path = self.source_bucket
        elif self.source_path is None and self.source_bucket is None:
            raise ValueError("Either 'source_path' or 'source_bucket' required")

        path = self.source_path
        valid_prefixes = (
            "/Volumes/",  # Unity Catalog Volumes (recommended)
            "gs://",      # Google Cloud Storage
            "s3://",      # Amazon S3
            "s3a://",     # Amazon S3 (Hadoop)
            "abfss://",   # Azure Data Lake Storage Gen2
            "wasbs://",   # Azure Blob Storage
        )
        if not any(path.startswith(p) for p in valid_prefixes):
            raise ValueError(f"Invalid source_path: {path}")

        self.source_path = path.rstrip("/")
        self.source_bucket = self.source_path  # Backward compat
        return self

    model_config = {"populate_by_name": True}


class AlieConfig(BaseModel):
    """Root configuration."""
    project: ProjectConfig
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    tables: list[TableConfig]

    @field_validator("tables")
    @classmethod
    def validate_tables(cls, v: list[TableConfig]) -> list[TableConfig]:
        if not v:
            raise ValueError("At least one table required")
        names = [t.name for t in v]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate table names found")
        return v

    def get_table(self, name: str) -> Optional[TableConfig]:
        for table in self.tables:
            if table.name == name:
                return table
        return None
```

---

## Template Structure

### Key Template Patterns

#### 1. Raw Table (`raw_table.sql.j2`)

```sql
-- {{ table.name }}_raw: Raw ingestion from source
-- Generated by ALIE - Automated Lakehouse Ingestion Engine
CREATE OR REFRESH STREAMING TABLE {{ table.name }}_raw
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
  "${source_bucket}/{{ table.source_path }}",
  format => "{{ table.format or defaults.format }}",
{%- if table.has_explicit_schema %}
  schema => "{{ table.schema }}",
  inferColumnTypes => "false",
{%- else %}
  inferColumnTypes => "{{ autoloader.infer_column_types | lower }}",
{%- endif %}
{%- if table.schema_hints %}
  schemaHints => "{% for col, type in table.schema_hints.items() %}{{ col }} {{ type }}{% if not loop.last %}, {% endif %}{% endfor %}",
{%- endif %}
  schemaEvolutionMode => "{{ autoloader.schema_evolution_mode }}",
  rescuedDataColumn => "{{ autoloader.rescued_data_column }}");
```

#### 2. Validated Table (`validated_table.sql.j2`)

```sql
-- {{ table.name }}_validated: Records with validation flags
-- Generated by ALIE - Automated Lakehouse Ingestion Engine
CREATE OR REFRESH STREAMING TABLE {{ table.name }}_validated
  COMMENT "{{ table.name | capitalize }} records with validation flags"
  TBLPROPERTIES ("quality" = "validated")
AS SELECT
  *,
  -- Single is_valid flag: true if ALL conditions pass
  (
{%- for rule in validation.rules %}
    ({{ rule.condition }} OR {{ table.operation_column }} = 'DELETE'){% if not loop.last %} AND{% endif %}
{%- endfor %}
  ) AS is_valid,

  -- Collect all validation errors for debugging
  ARRAY_COMPACT(ARRAY(
{%- for rule in validation.rules %}
    CASE WHEN NOT ({{ rule.condition }} OR {{ table.operation_column }} = 'DELETE') THEN '{{ rule.name }}' END{% if not loop.last %},{% endif %}
{%- endfor %}
  )) AS validation_errors
FROM STREAM live.{{ table.name }}_raw;
```

#### 3. Quarantine Table (`quarantine_table.sql.j2`)

```sql
-- {{ table.name }}_quarantine: Records that failed validation
-- Generated by ALIE - Automated Lakehouse Ingestion Engine
CREATE OR REFRESH STREAMING TABLE {{ table.name }}_quarantine
  COMMENT "Records that failed validation for {{ table.name }}"
  TBLPROPERTIES ("quality" = "quarantine")
AS SELECT
  *,
  current_timestamp() AS quarantined_at
FROM STREAM live.{{ table.name }}_validated
WHERE is_valid = false;
```

#### 4. Transactional Table (`transactional_table.sql.j2`)

**CRITICAL**: Uses `SELECT *` (not `* EXCEPT`) for soft delete columns because they don't exist in source data on first run.

```sql
-- {{ table.name }}: Current state (SCD Type 1 with soft delete)
-- Generated by ALIE - Automated Lakehouse Ingestion Engine

-- Target table for CDC
CREATE OR REFRESH STREAMING TABLE {{ table.name }}
  COMMENT "Current state of {{ table.name }} (SCD Type 1 with soft delete)"
{%- if table.has_validation and validation.on_failure == "warn" %}
  EXPECT (is_valid = true) ON VIOLATION WARN
{%- endif %};

-- CDC Flow: Transform DELETE to soft delete, then apply changes
CREATE FLOW {{ table.name }}_cdc_flow AS
AUTO CDC INTO live.{{ table.name }}
FROM (
  SELECT
    *,
{%- if transform and transform.expressions %}
    -- Transform expressions
{% for col_name, expr in transform.expressions.items() %}
    {{ expr }} AS {{ col_name }},
{% endfor %}
{%- endif %}
    -- Soft delete transformation
    CASE
      WHEN {{ table.operation_column }} = 'DELETE' THEN true
      ELSE false
    END AS {{ soft_delete.column }},
    CASE
      WHEN {{ table.operation_column }} = 'DELETE' THEN current_timestamp()
      ELSE NULL
    END AS {{ soft_delete.timestamp_column }}
{%- if table.has_validation %}
  FROM STREAM live.{{ table.name }}_validated
{%- if validation.on_failure != "warn" %}
  WHERE is_valid = true
{%- endif %}
{%- else %}
  FROM STREAM live.{{ table.name }}_raw
{%- endif %}
)
  KEYS ({{ table.primary_key_list | join(', ') }})
  SEQUENCE BY {{ table.sequence_by }}
  COLUMNS * EXCEPT (
    {{ autoloader.rescued_data_column }},
    processing_time,
    source_file,
    source_path,
{%- if table.has_validation %}
    is_valid,
    validation_errors,
{%- endif %}
    {{ table.operation_column }}
  )
  STORED AS SCD TYPE 1;
```

#### 5. Bundle Configuration (`databricks.yml.j2`)

```yaml
# Databricks Asset Bundle Configuration
# Generated by ALIE - Automated Lakehouse Ingestion Engine

bundle:
  name: {{ project.name }}-ingestion
{% if project.workspace_host %}

workspace:
  host: {{ project.workspace_host }}
{% endif %}

variables:
  catalog:
    description: Unity Catalog name
    default: "{{ project.catalog }}"
  schema:
    description: Target schema for transactional tables
    default: "{{ project.schema_name }}"
  raw_schema:
    description: Schema for raw and validation tables
    default: "{{ project.schema_name }}_raw"
  source_bucket:
    description: Source data path
    default: "{{ project.source_bucket }}"
  service_principal:
    description: Service principal for production run_as
    default: ""
  schedule_pause_status:
    description: Job schedule pause status
    default: "PAUSED"

include:
  - resources/*.yml

sync:
  include:
    - src/**/*.sql
    - src/**/*.py

targets:
  local:
    mode: development
    default: true
    presets:
      name_prefix: "${workspace.current_user.short_name}_"
    variables:
      raw_schema: "${var.schema}_raw_${workspace.current_user.short_name}"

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

#### 6. Pipeline Configuration (`pipeline.yml.j2`)

**CRITICAL**: Must list individual SQL files, not directories.

```yaml
resources:
  pipelines:
    {{ project.name }}_pipeline:
      name: "${bundle.name}-pipeline"
      edition: "ADVANCED"
      serverless: true
      photon: true
      catalog: "${var.catalog}"
      target: "${var.schema}"

      libraries:
{%- for table in tables %}
        - file:
            path: ../src/bronze/{{ table.name }}_raw.sql
{%- endfor %}
{%- for table in tables if table.has_validation %}
        - file:
            path: ../src/validation/{{ table.name }}_validated.sql
{%- if table.validation.on_failure == "quarantine" %}
        - file:
            path: ../src/validation/{{ table.name }}_quarantine.sql
{%- endif %}
{%- endfor %}
{%- for table in tables %}
        - file:
            path: ../src/silver/{{ table.name }}.sql
{%- endfor %}

      configuration:
        catalog: "${var.catalog}"
        schema: "${var.schema}"
        raw_schema: "${var.raw_schema}"
        source_bucket: "${var.source_bucket}"

      continuous: false
      development: false
      channel: "CURRENT"
```

---

## LSDP Syntax Requirements

### Critical Patterns

1. **`live.` prefix**: Required for table references within the pipeline
   ```sql
   FROM STREAM live.customers_raw      -- Correct
   FROM STREAM customers_raw           -- WRONG: Will fail
   ```

2. **`AUTO CDC INTO live.`**: Target table must use `live.` prefix
   ```sql
   AUTO CDC INTO live.customers        -- Correct
   AUTO CDC INTO customers             -- WRONG: Will fail
   ```

3. **No catalog/schema prefix in CREATE**: Tables inherit from pipeline target
   ```sql
   CREATE OR REFRESH STREAMING TABLE customers_raw    -- Correct
   CREATE OR REFRESH STREAMING TABLE cat.schema.customers_raw  -- WRONG
   ```

4. **Variable substitution**: Use `${var}` syntax in read_files
   ```sql
   FROM STREAM read_files("${source_bucket}/customers/", ...)
   ```

---

## CLI Implementation (`cli.py`)

```python
import click
from pathlib import Path
from rich.console import Console

@click.group()
@click.version_option()
def main():
    """ALIE - Automated Lakehouse Ingestion Engine."""
    pass

@main.command()
@click.argument("path", type=click.Path(), default=".")
@click.option("--name", "-n", default=None)
def init(path: str, name: str | None):
    """Initialize a new ALIE project."""
    # Creates alie.yml template

@main.command()
@click.option("--config", "-c", type=click.Path(exists=True))
def validate(config_path: Path | None):
    """Validate ALIE configuration."""
    # Validates without generating

@main.command()
@click.option("--config", "-c", type=click.Path(exists=True))
@click.option("--output", "-o", type=click.Path())
@click.option("--dry-run", is_flag=True)
@click.option("--verbose", "-v", is_flag=True)
def generate(config_path, output_dir, dry_run, verbose):
    """Generate LSDP pipeline code."""
    # Generates all files
```

---

## Generated Output Structure

```
generated_project/
├── databricks.yml                 # Bundle with workspace, sync, variables
├── resources/
│   ├── pipeline.yml               # Individual file paths (not directories)
│   └── job.yml                    # Job to run pipeline
├── src/
│   ├── bronze/
│   │   ├── customers_raw.sql      # Auto Loader ingestion
│   │   └── orders_raw.sql
│   ├── validation/                # Only if validation enabled
│   │   ├── orders_validated.sql   # is_valid + validation_errors
│   │   └── orders_quarantine.sql  # Failed records
│   └── silver/
│       ├── customers.sql          # CDC with soft delete
│       └── orders.sql
└── .github/workflows/
    ├── validate.yml
    ├── deploy-dev.yml
    └── deploy-prod.yml
```

---

## Configuration Example (`alie.yml`)

```yaml
project:
  name: order_management
  catalog: my_catalog
  schema: ingestion
  source_path: /Volumes/my_catalog/ingestion/raw_data
  workspace_host: https://adb-123456789.4.azuredatabricks.net

defaults:
  format: json
  scd_type: 1
  soft_delete:
    enabled: true
    column: is_deleted
    timestamp_column: deleted_at
  autoloader:
    infer_column_types: true
    rescued_data_column: _rescued_data
    schema_evolution_mode: addNewColumns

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
    schema_hints:
      order_id: STRING
      amount: "DECIMAL(10,2)"
    validation:
      rules:
        - name: valid_amount
          condition: "amount > 0"
        - name: valid_status
          condition: "status IN ('pending', 'completed', 'cancelled')"
      on_failure: quarantine

  - name: products
    source_path: products/
    primary_key: product_id
    sequence_by: modified_at
    operation_column: operation
    transform:
      expressions:
        full_name: "CONCAT(brand, ' ', product_name)"
        price_with_tax: "price * 1.1"
```

---

## Test Coverage (116 tests)

| File | Tests | Coverage |
|------|-------|----------|
| `test_models.py` | 40 | All Pydantic models, validators, workspace_host |
| `test_config.py` | 18 | YAML loading, validation, error handling |
| `test_generator.py` | 27 | Template rendering, file generation |
| `test_integration.py` | 31 | E2E tests, CLI, idempotency |

---

## Deployment Workflow

```bash
# 1. Initialize project
alie init my-project
cd my-project

# 2. Edit configuration
vim alie.yml

# 3. Validate
alie validate

# 4. Generate
alie generate

# 5. Deploy to Databricks
databricks bundle validate -t local
databricks bundle deploy -t local

# 6. Run job
databricks bundle run my_project_job -t local
```

---

## Key Implementation Details

### Soft Delete Pattern

DELETE operations are transformed to UPDATE with `is_deleted=true`:

```sql
SELECT
  *,
  CASE WHEN operation = 'DELETE' THEN true ELSE false END AS is_deleted,
  CASE WHEN operation = 'DELETE' THEN current_timestamp() ELSE NULL END AS deleted_at
FROM STREAM live.customers_raw
```

**Important**: Uses `SELECT *` (not `* EXCEPT(is_deleted, deleted_at)`) because soft delete columns don't exist in source data on first run.

### Validation Pattern

Computes `is_valid` flag and collects errors:

```sql
(amount > 0 OR op = 'DELETE') AS is_valid,
ARRAY_COMPACT(ARRAY(
  CASE WHEN NOT (amount > 0 OR op = 'DELETE') THEN 'valid_amount' END
)) AS validation_errors
```

DELETE operations always pass validation to allow soft delete processing.

### Storage Support

| Type | Prefix | Recommended |
|------|--------|-------------|
| Unity Catalog Volumes | `/Volumes/` | Yes (cloud-agnostic) |
| Google Cloud Storage | `gs://` | - |
| Amazon S3 | `s3://`, `s3a://` | - |
| Azure ADLS Gen2 | `abfss://` | - |
| Azure Blob | `wasbs://` | - |

---

## Reference

### Documentation
- [docs/CONFIG_REFERENCE.md](../docs/CONFIG_REFERENCE.md) - Full configuration schema
- [README.md](../README.md) - User documentation

### Knowledge Base
- `.claude/kb-lsdp/` - LSDP syntax and patterns
- `.claude/kb-cicd/` - Databricks Asset Bundles

### External
- [Auto Loader](https://docs.databricks.com/ingestion/auto-loader/)
- [Lakeflow Declarative Pipelines](https://docs.databricks.com/workflows/delta-live-tables/)
- [Asset Bundles](https://docs.databricks.com/dev-tools/bundles/)
