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

### `generator.py` - Code Generation

Uses Jinja2 templates in `templates/` directory:

| Template | Purpose |
|----------|---------|
| `raw_table.sql.j2` | Bronze Auto Loader ingestion |
| `validated_table.sql.j2` | Validation with is_valid flag |
| `quarantine_table.sql.j2` | Failed validation records |
| `serving_table.sql.j2` | CDC to transactional table |
| `databricks.yml.j2` | Asset bundle configuration |
| `pipeline.yml.j2` | LSDP pipeline definition |
| `job.yml.j2` | Job to run pipeline |
| `workflow_*.yml.j2` | GitHub Actions workflows |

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

## Testing Patterns

### Test Structure

```
tests/
├── test_models.py       # Pydantic validation, edge cases
├── test_config.py       # YAML loading, file detection
├── test_generator.py    # Template rendering, file generation
├── test_integration.py  # End-to-end CLI tests
├── test_state.py        # Fingerprinting, state persistence
└── test_diff.py         # Diff computation, display
```

### Key Testing Patterns

1. **Use `tmp_path` fixture** for file system tests
2. **Create minimal configs** with only required fields
3. **Test both positive and negative cases** (validation errors)
4. **Use `@pytest.fixture`** for reusable test data

Example fixture pattern:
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

In all templates:
- `table` - TableConfig object
- `project` - ProjectConfig object
- `defaults` - DefaultsConfig object
- `autoloader` - AutoloaderConfig object
- `soft_delete` - SoftDeleteConfig object

---

## Edge Cases & Gotchas

### Schema vs Schema Hints

These are **mutually exclusive**:
- `schema`: Full DDL string, disables inference
- `schema_hints`: Type overrides, inference still runs

Validation ensures only one is specified.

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

## Future Enhancement Ideas

1. **SCD Type 2 support** - Track historical changes
2. **Multi-pipeline projects** - Generate multiple pipelines from one config
3. **Table dependencies** - Define and validate foreign keys
4. **Custom templates** - Allow users to override templates
5. **Global reset_allowed default** - Set project-wide default in `defaults:`
6. **Incremental smart regeneration** - Only regenerate changed table files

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

## Contact & Contribution

Repository: https://github.com/lrtbrabo/ALIE

When contributing:
1. Run `pytest` before committing (all 151 tests must pass)
2. Run `ruff check src/` for linting
3. Run `mypy src/` for type checking
4. Update tests for new features
5. Update README.md for user-facing changes
