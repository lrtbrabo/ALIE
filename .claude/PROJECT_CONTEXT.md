# ALIE Project Context & Development Guide

> This document captures institutional knowledge, design decisions, and patterns established during ALIE development. It serves as a knowledge transfer for future Claude instances working on this project.

---

## Project Overview

**ALIE (Automated Lakehouse Ingestion Engine)** is a YAML-driven code generator that produces complete LSDP (Lakeflow Spark Declarative Pipelines) projects from configuration files.

### Core Value Proposition

Instead of writing repetitive SQL and YAML for each ingestion pipeline, users define tables in `alie.yml` and ALIE generates:
- Bronze layer (Auto Loader ingestion)
- Validation layer (data quality with quarantine)
- Serving layer (CDC with SCD Type 1 + soft delete)
- Databricks Asset Bundle configuration
- GitHub Actions CI/CD workflows

---

## Architecture Decisions

### Why Code Generation Over Runtime Config?

We explicitly chose **code generation** over a runtime configuration interpreter:

| Approach | Pros | Cons |
|----------|------|------|
| **Code Generation** (chosen) | Auditable, testable, version-controlled, no runtime dependency | Regeneration needed for changes |
| Runtime Config | No regeneration | Black box, harder to debug, vendor lock-in |

**Key insight**: Enterprise customers need to see exactly what SQL runs in their pipelines. Generated code can be reviewed, tested, and modified if needed.

### DLT Refresh Behavior

DLT (Delta Live Tables) requires full refresh for incompatible schema changes. This is fundamental to DLT, not something ALIE causes. We handle this via:

1. `reset_allowed` table property (configurable per table)
2. Default is `true` to allow schema evolution
3. Users can set `false` for critical production tables

---

## Key Modules

### `models.py` - Pydantic Models

All configuration is validated through Pydantic models with strict validation:

```
AlieConfig
├── ProjectConfig (name, catalog, schema, source_path, workspace_host)
├── DefaultsConfig
│   ├── format, scd_type
│   ├── SoftDeleteConfig (enabled, column, timestamp_column)
│   └── AutoloaderConfig (infer_column_types, rescued_data_column, schema_evolution_mode)
└── TableConfig[] (name, source_path, primary_key, sequence_by, operation_column, ...)
    ├── ValidationConfig (rules[], on_failure)
    ├── TransformConfig (expressions | python_file)
    └── reset_allowed (bool, default=True)
```

**State tracking models** (added in v0.3.0):
- `TableFingerprint` - SHA256 hash of resolved table config
- `FileState` - Content hash and source tables for each generated file
- `GenerationState` - Complete state persisted to `.alie/state.json`
- `FileChange` - Diff information (ADDED, MODIFIED, UNCHANGED)

### `config.py` - Configuration Loading

Handles YAML loading and validation:

```python
find_config_file()  # Searches current + 10 parent dirs for alie.yml or alie.yaml
load_config(path)   # Load YAML → Pydantic validation → file validation
validate_config()   # Returns (is_valid, errors) tuple
```

Key behaviors:
- Supports both `alie.yml` and `alie.yaml` file names
- Validates `python_file` references exist on disk
- Raises `ConfigError` with detailed error messages

### `generator.py` - Code Generation

Uses Jinja2 templates in `templates/` directory:

| Template | Purpose |
|----------|---------|
| `raw_table.sql.j2` | Bronze Auto Loader ingestion |
| `validated_table.sql.j2` | Validation with is_valid flag |
| `quarantine_table.sql.j2` | Failed validation records |
| `transactional_table.sql.j2` | CDC to serving table (SQL expressions) |
| `transactional_table_python.py.j2` | CDC with Python transforms |
| `databricks.yml.j2` | Asset bundle configuration |
| `pipeline.yml.j2` | LSDP pipeline definition |
| `job.yml.j2` | Job to run pipeline |
| `alie.yml.j2` | Template config for `alie init` |
| `validate.yml.j2` | GitHub Actions PR validation |
| `deploy-dev.yml.j2` | GitHub Actions dev deployment |
| `deploy-prod.yml.j2` | GitHub Actions prod deployment |

**Generation is idempotent**: same config always produces identical output.

### `state.py` - Smart Regeneration (v0.3.0)

Fingerprinting system to detect configuration changes:

```python
def compute_table_fingerprint(table, defaults, version) -> TableFingerprint:
    # Includes: all table fields, applied defaults, ALIE version
    # Any change to config = different fingerprint
```

State is persisted to `.alie/state.json` after each generation.

### `diff.py` - Diff Preview (v0.3.0)

Computes and displays colored unified diffs:

```python
def compute_file_changes(result, output_dir) -> list[FileChange]
def display_diff(console, change)  # Rich syntax highlighting
```

---

## CLI Design

```bash
alie init [PATH]           # Create alie.yml template
alie validate              # Validate config without generating
alie generate              # Generate all files
  --dry-run                # Preview without writing
  --diff                   # Show colored unified diff
  --smart                  # Show changed tables via fingerprinting
  --force                  # Regenerate all (ignore state)
  -v, --verbose            # Verbose output
  -o, --output DIR         # Custom output directory
```

---

## Test Suite Documentation

The test suite contains **151 tests** across 6 test files. Below is a comprehensive breakdown of what each file tests.

### Test Structure

```
tests/
├── test_models.py       # 39 tests - Pydantic validation, edge cases
├── test_config.py       # 11 tests - YAML loading, file detection
├── test_generator.py    # 16 tests - Template rendering, file generation
├── test_state.py        # 16 tests - Fingerprinting, state persistence
├── test_diff.py         # 16 tests - Diff computation, display
└── test_integration.py  # 53 tests - End-to-end CLI and feature tests
```

---

### test_models.py - Pydantic Model Validation

Tests all configuration models and their validators.

| Test Class | What It Tests |
|------------|---------------|
| `TestValidators` | `is_valid_sql_identifier()` and `is_valid_spark_type()` helper functions |
| `TestSoftDeleteConfig` | Default values, custom values, invalid column names |
| `TestAutoloaderConfig` | Default values, valid/invalid `schema_evolution_mode` values |
| `TestTableConfig` | Minimal config, primary key as string/list, invalid table names, invalid formats, valid formats, schema hints validation, `has_validation` property, explicit schema, schema mutual exclusivity with hints, empty schema error, invalid column names in schema, complex Spark types in schema |
| `TestTransformConfig` | Expressions only, python_file only, both raises error, neither raises error |
| `TestProjectConfig` | Valid config, invalid source_bucket protocol, valid source paths (gs://, s3://, abfss://, /Volumes/), workspace_host validation (HTTPS required), workspace_host optional |
| `TestAlieConfig` | Minimal config, empty tables raises error, duplicate table names raises error, `get_table()` method |

**Key validations tested:**
- SQL identifiers must match `^[a-zA-Z_][a-zA-Z0-9_]*$`
- Spark types must be valid (STRING, INT, DECIMAL(10,2), ARRAY<>, MAP<>, etc.)
- Source paths must start with gs://, s3://, s3a://, abfss://, wasbs://, or /Volumes/
- `schema` and `schema_hints` are mutually exclusive
- `transform.expressions` and `transform.python_file` are mutually exclusive

---

### test_config.py - Configuration Loading

Tests YAML loading and validation.

| Test Class | What It Tests |
|------------|---------------|
| `TestLoadYaml` | Load valid YAML, load nonexistent file (raises ConfigError), load invalid YAML syntax |
| `TestLoadConfig` | Load valid config, load config with validation rules, load config missing required field |
| `TestValidateConfig` | Validate valid config returns (True, []), validate invalid config returns (False, errors), validate missing python transform file |

**Key behaviors tested:**
- YAML syntax errors produce clear error messages
- Missing required fields (like `schema`) produce validation errors
- Referenced python transform files are validated to exist on disk

---

### test_generator.py - Code Generation

Tests the Generator class and template rendering.

| Test Class | What It Tests |
|------------|---------------|
| `TestGenerator` | Generate minimal project (checks all expected file paths), generate with validation (creates validated/quarantine files), raw table content verification (CREATE OR REFRESH, table name, reset.allowed, read_files, source_bucket), transactional table content (AUTO CDC, KEYS, SEQUENCE BY, soft delete, SCD TYPE 1), validated table content (is_valid, validation_errors, ARRAY_COMPACT, rule names), raw table with explicit schema (schema =>, inferColumnTypes false, no schemaHints), raw table with inference (inferColumnTypes true, no schema =>) |
| `TestGenerateProject` | Dry run mode (files not written to disk), actual generation (files written and verified on disk) |
| `TestInitProject` | Creates alie.yml, creates transforms/ directory, warns if alie.yml already exists |

**Key outputs verified:**
- Bronze layer: `src/bronze/{table}_raw.sql`
- Validation layer: `src/validation/{table}_validated.sql`, `src/validation/{table}_quarantine.sql`
- Serving layer: `src/serving/{table}.sql`
- Bundle: `databricks.yml`, `resources/pipeline.yml`, `resources/job.yml`
- CI/CD: `.github/workflows/validate.yml`, `deploy-dev.yml`, `deploy-prod.yml`

---

### test_state.py - State Management & Fingerprinting

Tests smart regeneration and state persistence.

| Test Class | What It Tests |
|------------|---------------|
| `TestContentHash` | Deterministic hashing, different content produces different hash, hash format (64-char hex) |
| `TestTableFingerprint` | Fingerprint is deterministic, fingerprint changes with config changes, fingerprint changes with ALIE version, fingerprint includes defaults |
| `TestStatePersistence` | State path is `.alie/state.json`, load missing state returns None, save and load state round-trip, load corrupted JSON returns None |
| `TestFindChangedTables` | First run marks all tables as new, no changes detected when config unchanged, modified table detected, new table detected |
| `TestFindDeletedTables` | No deletions when state is None or tables match, deleted table detected when table removed from config |
| `TestBuildState` | Build state captures all files and fingerprints, tracks source tables for each file |

**Key state tracking:**
- Fingerprint includes: table config, defaults, ALIE version
- State file tracks: version, generated_at, config_hash, table_fingerprints, files
- Change detection: unchanged, modified, new tables

---

### test_diff.py - Diff Computation & Display

Tests file change detection and unified diff generation.

| Test Class | What It Tests |
|------------|---------------|
| `TestComputeFileChanges` | All files ADDED when directory empty, UNCHANGED for matching content, MODIFIED for different content, mixed change types |
| `TestGenerateUnifiedDiff` | Diff for new file shows all additions, diff for deleted file shows all removals, diff for modified file shows changes, diff for identical content is empty |
| `TestGetSyntaxLexer` | SQL files → "sql", YAML files → "yaml", Python files → "python", unknown extensions → "text" |
| `TestFileChangeModel` | ADDED change has new_content but no old_content, MODIFIED has both, UNCHANGED has identical content |
| `TestDiffIntegration` | Full workflow: create existing files, generate new content, compute changes, verify diff output |

**FileChangeType values:**
- `ADDED` - File doesn't exist on disk
- `MODIFIED` - File exists but content differs
- `UNCHANGED` - File exists and content matches

---

### test_integration.py - End-to-End Tests

Comprehensive integration tests covering all features together.

| Test Class | What It Tests |
|------------|---------------|
| `TestGeneratedFileSyntax` | All YAML files are valid YAML, all SQL files have CREATE statements, no unrendered Jinja2 artifacts, databricks.yml has required sections (bundle, variables, targets), pipeline.yml has resources.pipelines, workflow files have valid GitHub Actions structure (name, on, jobs) |
| `TestTemplateRendering` | All templates render with minimal config, all templates render with full config (7 tables with all features), no undefined variable errors |
| `TestCrossFileConsistency` | Pipeline references existing directories, table names consistent across layers, variable references use ${var} syntax correctly |
| `TestFullScenario` | Generate from YAML and write all files, verify project structure, all table types generate correctly |
| `TestIdempotency` | Generate twice produces identical files, content hashes are stable across generations |
| `TestCLI` | --version shows version, --help shows commands, init creates alie.yml and transforms/, init with --name uses provided name, init warns if file exists, validate success/failure, validate with no config, generate success, generate --dry-run doesn't write files, generate with no config fails |
| `TestEdgeCases` | Very long table names (50 chars), deep source paths (level1/level2/level3/level4/), many validation rules (10 rules) |
| `TestRegressions` | Explicit schema uses `schema =>` not `schemaHints`, schema hints uses `schemaHints` not `schema =>`, composite primary keys in CDC KEYS clause |
| `TestPythonSyntax` | Python transform files have valid syntax (ast.parse), functions defined before use, Python files with validation have correct structure |
| `TestOnFailureModes` | `quarantine` creates quarantine table, `drop` has no quarantine table but filters, `warn` doesn't filter and has EXPECT/ON VIOLATION WARN |
| `TestSchemaEvolutionMode` | Default is addNewColumns, rescue mode appears in output, none mode omits schemaEvolutionMode |
| `TestSchemaColumnValidation` | Missing primary_key in schema raises error, missing sequence_by raises error, missing operation_column raises error, composite key columns all required |
| `TestFeatureCombinations` | Explicit schema + validation, SQL transform + validation, Python transform + validation drop, schema hints + validation |
| `TestDefaultFormatResolution` | Explicit format not overwritten by defaults, no format uses defaults.format |

**Full config fixture includes:**
- 7 tables with different feature combinations
- Tables with: minimal config, validation, SQL transform, explicit schema, schema hints, composite primary key, validation + transform

---

### Key Testing Patterns

1. **Use `tmp_path` fixture** for file system tests
2. **Create minimal configs** with only required fields
3. **Test both positive and negative cases** (validation errors)
4. **Use `@pytest.fixture`** for reusable test data
5. **Verify file content** with substring checks for key elements
6. **Test idempotency** by generating twice and comparing

**Example fixture pattern:**
```python
@pytest.fixture
def minimal_config() -> AlieConfig:
    return AlieConfig(
        project=ProjectConfig(
            name="test_project",
            catalog="test_catalog",
            schema_name="test_schema",
            source_bucket="gs://test-bucket/data/",
        ),
        defaults=DefaultsConfig(),
        tables=[
            TableConfig(
                name="customers",
                source_path="customers/",
                primary_key="customer_id",
                sequence_by="updated_at",
            ),
        ],
    )
```

**Running specific test categories:**
```bash
# Run all tests
pytest

# Run specific file
pytest tests/test_state.py -v

# Run specific class
pytest tests/test_integration.py::TestCLI -v

# Run tests matching pattern
pytest -k "fingerprint" -v

# Run with coverage
pytest --cov=alie --cov-report=term-missing
```

---

## Common Patterns

### Adding a New Table Option

1. Add field to `TableConfig` in `models.py`
2. Add validation if needed (`@field_validator`)
3. Update relevant template(s) in `templates/`
4. Add to fingerprint computation in `state.py` if it affects output
5. Add tests
6. Update `docs/CONFIG_REFERENCE.md`

### Adding a New CLI Flag

1. Add `@click.option` decorator in `cli.py`
2. Add parameter to function signature
3. Implement logic in the command
4. Add tests in `test_integration.py`
5. Update README.md CLI section

### Template Variables Available

Built by `_get_table_context()` in generator.py:

```python
{
    "table": resolved_table_config,      # TableConfig with defaults applied
    "project": config.project,           # ProjectConfig
    "defaults": config.defaults,         # DefaultsConfig
    "autoloader": config.defaults.autoloader,  # AutoloaderConfig
    "soft_delete": resolved_soft_delete, # SoftDeleteConfig (table or default)
    "validation": table.validation,      # ValidationConfig or None
    "transform": table.transform,        # TransformConfig or None
}
```

Pipeline-level templates also get:
- `has_validation` - bool, any table has validation
- `has_python_transforms` - bool, any table uses python_file

### Pipeline Variables (Bundle → SQL)

The bundle passes these variables to SQL via pipeline configuration:

```yaml
configuration:
  catalog: "${var.catalog}"
  schema: "${var.schema}"
  raw_schema: "${var.raw_schema}"      # For raw table schema isolation
  source_bucket: "${var.source_bucket}"
```

SQL accesses them as: `${catalog}`, `${schema}`, `${source_bucket}`

---

## Edge Cases & Gotchas

### Pydantic Field Aliases

YAML field names differ from Python attribute names in some cases:

| YAML Field | Python Attribute | Model |
|------------|------------------|-------|
| `schema` | `schema_name` | ProjectConfig |
| `schema` | `table_schema` | TableConfig |

This avoids conflicts with Python's `schema` keyword. Always use the Python attribute name in code.

### Schema vs Schema Hints

These are **mutually exclusive**:
- `schema`: Full DDL string, disables inference
- `schema_hints`: Type overrides, inference still runs

Validation ensures only one is specified.

### Operation Column Values

The `operation_column` should contain CDC operation indicators. Common patterns:
- `INSERT`, `UPDATE`, `DELETE` (full words)
- `I`, `U`, `D` (abbreviations)
- Custom values work as long as DELETE detection matches

Templates check for `'DELETE'` specifically for soft delete transformation.

### Primary Key Types

`primary_key` can be string or list:
```yaml
primary_key: customer_id           # Single column
primary_key: [order_id, line_id]   # Composite key
```

Templates handle both: `{{ table.primary_key | join(', ') if table.primary_key is iterable else table.primary_key }}`

### Source Path Handling

The `source_path` in ProjectConfig is the base path. Table `source_path` is relative:
```
ProjectConfig.source_path = "/Volumes/catalog/schema/volume/"
TableConfig.source_path = "customers/"
# Result: /Volumes/catalog/schema/volume/customers/
```

### Soft Delete Transformation

DELETE operations become updates:
```sql
CASE WHEN operation = 'DELETE' THEN true ELSE false END AS is_deleted,
CASE WHEN operation = 'DELETE' THEN current_timestamp() ELSE NULL END AS deleted_at
```

### Validation with DELETE Operations

Validation rules must allow DELETE operations to pass:
```sql
(amount > 0 OR op = 'DELETE')  -- DELETE bypasses validation
```

### Validation Failure Modes

| Mode | What Happens |
|------|--------------|
| `quarantine` | Invalid records go to `{table}_quarantine` table with `validation_errors` array |
| `drop` | Invalid records silently filtered out (not written anywhere) |
| `warn` | Records pass through, warnings logged (validation_errors still computed) |

### Python Transform Files

When using `python_file` in transforms:

1. **File location**: Relative to `alie.yml`, typically `transforms/custom.py`
2. **Validation**: `config.validate_files()` checks file exists at load time
3. **Required function**: Must define `transform(df: DataFrame) -> DataFrame`
4. **Generated output**: Creates `.py` file instead of `.sql` in `src/serving/`

```python
# transforms/my_transform.py
from pyspark.sql import DataFrame
from pyspark.sql.functions import col, when

def transform(df: DataFrame) -> DataFrame:
    return df.withColumn("category", when(col("amount") > 1000, "high").otherwise("low"))
```

### CDC Flow and Column Exclusions

The `AUTO CDC` statement in serving tables excludes internal columns:

```sql
COLUMNS * EXCEPT (
    _rescued_data,      -- Auto Loader rescue column
    processing_time,    -- Added by raw layer
    source_file,        -- Added by raw layer
    source_path,        -- Added by raw layer
    is_valid,           -- Added by validation (if present)
    validation_errors,  -- Added by validation (if present)
    {operation_column}  -- The CDC operation indicator
)
```

---

## Performance Considerations

### Fingerprinting

- Uses SHA256 for deterministic hashing
- Includes ALIE version (template changes require regeneration)
- JSON serialization with `sort_keys=True` for consistency

### Parallel Tool Calls

When exploring the codebase, prefer parallel operations:
```python
# Good: Read multiple files in parallel
Read(file1), Read(file2), Read(file3)

# Avoid: Sequential reads when not dependent
```

---

## Version History

| Version | Key Changes |
|---------|-------------|
| 0.1.x | Initial implementation |
| 0.2.x | Unity Catalog Volumes, workspace_host, schema validation |
| 0.3.0 | Smart regeneration, diff preview, reset_allowed config |

---

## Examples Directory

| Example | Purpose |
|---------|---------|
| `docs/examples/order-management/` | Basic pipeline with validation and SQL transforms |
| `docs/examples/sales-analytics/` | Different schema configuration, multiple tables |

Examples contain only `alie.yml` - run `alie generate` to create full project structure.

---

## workspace_host Configuration

The optional `workspace_host` in ProjectConfig:

```yaml
project:
  workspace_host: https://adb-123456789.4.azuredatabricks.net
```

**Used for**:
- Generating correct workspace URLs in output
- Future: Direct API integration for deployment

**Not required** for local bundle deployment (`databricks bundle deploy`).

---

## Future Enhancement Ideas

1. **SCD Type 2 support** - Track historical changes
2. **Multi-pipeline projects** - Generate multiple pipelines from one config
3. **Table dependencies** - Define and validate foreign keys
4. **Custom templates** - Allow users to override templates
5. **Global reset_allowed default** - Set project-wide default in `defaults:`
6. **Incremental smart regeneration** - Only regenerate changed table files
7. **Direct Databricks deployment** - Use workspace_host for API deployment
8. **Schema drift detection** - Compare generated schema with deployed tables

---

## Debugging Tips

### Check Generated SQL

```bash
alie generate --diff  # See what would change
```

### Verify State File

```bash
cat .alie/state.json | jq '.table_fingerprints'
```

### Test Config Validation

```bash
alie validate -c alie.yml
```

### Run Specific Tests

```bash
pytest tests/test_state.py -v -k "fingerprint"
```

---

## Related Documentation

- [CLAUDE.md](CLAUDE.md) - Agent instructions for LSDP/CI-CD lookups
- [CONFIG_REFERENCE.md](../docs/CONFIG_REFERENCE.md) - Full configuration schema
- [kb-lsdp/](kb-lsdp/) - LSDP knowledge base
- [kb-cicd/](kb-cicd/) - CI/CD knowledge base

---

## Development Setup

### From Source

```bash
git clone https://github.com/lrtbrabo/ALIE.git
cd ALIE
pip install -e ".[dev]"  # Installs with dev dependencies
```

### Verify Installation

```bash
pytest                    # Run all 151 tests
ruff check src/           # Linting
ruff format --check src/  # Format check
mypy src/                 # Type checking
```

---

## Release Process

### 1. Bump Version (two files)

```bash
# src/alie/__init__.py
__version__ = "0.X.Y"

# pyproject.toml
version = "0.X.Y"
```

### 2. Commit and Push

```bash
git add src/alie/__init__.py pyproject.toml
git commit -m "Bump version to 0.X.Y"
git push origin main
```

### 3. Create GitHub Release

```bash
gh release create v0.X.Y --title "v0.X.Y - Release Title" --notes "
## What's New

- Feature 1
- Feature 2

**Full Changelog**: https://github.com/lrtbrabo/ALIE/compare/v0.X.Z...v0.X.Y
"
```

The CI/CD workflow automatically builds and attaches wheel/sdist to the release.

---

## Common User Mistakes

| Mistake | Solution |
|---------|----------|
| Using both `schema` and `schema_hints` | Pick one - use `schema` for full control, `schema_hints` for type overrides |
| Missing `operation_column` in explicit schema | Add the column to your schema DDL |
| Python file not found | Path is relative to alie.yml, check `transforms/` folder exists |
| Schema change fails pipeline | Use `reset_allowed: true` (default) or trigger full refresh manually |
| Validation blocks DELETEs | Add `OR {op_col} = 'DELETE'` to validation conditions |

---

## Contact & Contribution

Repository: https://github.com/lrtbrabo/ALIE

When contributing:
1. Run `pytest` before committing (all 151 tests must pass)
2. Run `ruff check src/` for linting
3. Run `mypy src/` for type checking
4. Update tests for new features
5. Update README.md for user-facing changes
6. Update this document if you learn something important!
