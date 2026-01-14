# Agent Instructions: LSDP + CI/CD Projects

## Purpose

This document guides you (Claude) when working on Lakeflow Spark Declarative Pipelines (LSDP) projects with CI/CD using Databricks Asset Bundles. Follow these instructions to provide accurate, confident answers.

---

## Quick Start for New Claude Instances

**IMPORTANT:** Before making changes to ALIE, read these documents in order:

1. **[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)** - Architecture decisions, patterns, and institutional knowledge
2. **[CONFIG_REFERENCE.md](../docs/CONFIG_REFERENCE.md)** - Full alie.yml configuration schema
3. This file (CLAUDE.md) - LSDP/CI-CD documentation lookup procedures

### Key Files to Understand

| File | Purpose |
|------|---------|
| `src/alie/models.py` | All Pydantic models - start here for config structure |
| `src/alie/generator.py` | Code generation logic and template rendering |
| `src/alie/state.py` | Smart regeneration fingerprinting (v0.3.0+) |
| `src/alie/diff.py` | Diff preview functionality (v0.3.0+) |
| `src/alie/templates/*.j2` | Jinja2 templates for generated SQL/YAML |

### Current Version: 0.3.0

Recent features:
- `--diff` flag for colored unified diff preview
- `--smart` flag for detecting changed table configurations
- `reset_allowed` per-table option for schema change handling
- State tracking in `.alie/state.json`

---

## ALIE Repository Guidelines

### Project Overview

ALIE (Automated Lakehouse Ingestion Engine) is a YAML-driven code generator for LSDP pipelines. It generates SQL notebooks from configuration files.

**Repository:** https://github.com/lrtbrabo/ALIE

### Project Structure

```
ALIE/
├── src/alie/                    # Main package
│   ├── __init__.py              # Version defined here
│   ├── cli.py                   # Click CLI commands
│   ├── config.py                # Config loading and validation
│   ├── diff.py                  # Diff computation and display (v0.3.0)
│   ├── generator.py             # Code generation logic
│   ├── models.py                # Pydantic models for config
│   ├── state.py                 # State persistence and fingerprinting (v0.3.0)
│   └── templates/               # Jinja2 SQL templates
│       ├── raw_table.sql.j2
│       ├── serving_table.sql.j2
│       └── ...
├── tests/                       # pytest tests (151 tests)
│   ├── test_models.py
│   ├── test_config.py
│   ├── test_generator.py
│   ├── test_integration.py
│   ├── test_state.py            # (v0.3.0)
│   └── test_diff.py             # (v0.3.0)
├── docs/
│   ├── CONFIG_REFERENCE.md      # Full configuration schema
│   └── examples/                # Sample ALIE projects
├── .claude/
│   ├── CLAUDE.md                # This file - agent instructions
│   ├── PROJECT_CONTEXT.md       # Architecture & patterns knowledge
│   ├── kb-lsdp/                 # LSDP knowledge base
│   └── kb-cicd/                 # CI/CD knowledge base
├── .github/
│   ├── workflows/
│   │   ├── ci.yml               # Lint + Test + Build
│   │   └── release.yml          # Build + Upload to GitHub Release
│   └── dependabot.yml           # Automated dependency updates
└── pyproject.toml               # Project config (version here too)
```

### CI/CD Workflows

#### CI Workflow (`ci.yml`)
Triggers on: push to `main`, `qa`, `dev` branches and all PRs

| Job | Purpose |
|-----|---------|
| Lint & Type Check | Ruff linter, Ruff formatter, MyPy |
| Test | pytest on Python 3.9, 3.10, 3.11, 3.12 |
| Build | Build wheel and sdist, upload as artifacts |

#### Release Workflow (`release.yml`)
Triggers on: push of `v*` tags

- Builds wheel (`.whl`) and source distribution (`.tar.gz`)
- Uploads artifacts to GitHub Release for download
- No PyPI publishing (install from GitHub directly)

### Version Management

**IMPORTANT:** Version must be updated in TWO places:
1. `pyproject.toml` → `version = "X.Y.Z"`
2. `src/alie/__init__.py` → `__version__ = "X.Y.Z"`

### Creating a Release

```bash
# 1. Update version in both files
# pyproject.toml: version = "X.Y.Z"
# src/alie/__init__.py: __version__ = "X.Y.Z"

# 2. Commit the version bump
git add pyproject.toml src/alie/__init__.py
git commit -m "Bump version to X.Y.Z"

# 3. Create and push tag
git tag vX.Y.Z
git push && git push origin vX.Y.Z

# 4. Create GitHub release with notes
gh release create vX.Y.Z --title "vX.Y.Z" --notes "Release notes here"
```

The release workflow will automatically build and attach `.whl` and `.tar.gz` files.

### Installation Methods

**From GitHub (requires internet):**
```bash
pip install git+https://github.com/lrtbrabo/ALIE.git
pip install git+https://github.com/lrtbrabo/ALIE.git@vX.Y.Z  # specific version
```

**For air-gapped Databricks environments:**
1. Download `.whl` from GitHub Releases
2. Upload to Databricks Volumes or DBFS
3. Install: `%pip install /Volumes/path/to/alie_generator-X.Y.Z-py3-none-any.whl`

### Running Tests Locally

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Run linting
ruff check src/ tests/
ruff format --check src/ tests/

# Run type checking
mypy src/alie/
```

### Key Technical Notes

1. **Pydantic v2** - Uses modern Pydantic with `Field(alias="...")` for YAML field mapping
2. **Python 3.9+** - Supports Python 3.9 through 3.12
3. **Type Annotations** - Uses modern syntax (`dict[str, str]` not `Dict[str, str]`) with `eval_type_backport` for 3.9 compatibility
4. **Templates** - Jinja2 templates in `src/alie/templates/` generate SQL code

### Common Issues

| Issue | Solution |
|-------|----------|
| `schema` field conflict | Use `table_schema` with `Field(alias="schema")` |
| Python 3.9 type errors | Ensure `eval_type_backport` is in dependencies |
| Release workflow fails | Check `permissions: contents: write` in workflow |

---

## Information Lookup Protocol

### Priority Order

```
1. Knowledge Base (kb-lsdp/, kb-cicd/)     → Target: ≥95% confidence
2. URL Reference (URL_REFERENCE.md)        → Get URL for topic
3. WebFetch specific documentation URL     → When KB < 95% confidence
4. General web search                      → Last resort
```

### Decision Flow

```
┌─────────────────────────────────────────┐
│ User asks about LSDP/CI/CD topic        │
└─────────────────┬───────────────────────┘
                  ▼
┌─────────────────────────────────────────┐
│ Search relevant KB file(s)              │
│ (see Topic → File Mapping below)        │
└─────────────────┬───────────────────────┘
                  ▼
         ┌────────────────┐
         │ Confidence ≥95%? │
         └───────┬────────┘
           Yes   │   No
            ▼    │    ▼
┌──────────────┐ │ ┌──────────────────────┐
│ Use KB answer│ │ │ Get URL from         │
│ directly     │ │ │ URL_REFERENCE.md     │
└──────────────┘ │ └──────────┬───────────┘
                 │            ▼
                 │   ┌────────────────────┐
                 │   │ Web info > KB info? │
                 │   └───────┬────────────┘
                 │     Yes   │   No
                 │      ▼    │    ▼
                 │ ┌─────────┴──┐ ┌────────────┐
                 │ │Use web info│ │Use KB info │
                 │ │+ UPDATE KB │ │            │
                 │ └────────────┘ └────────────┘
                 ▼
            ┌─────────┐
            │ Respond │
            └─────────┘
```

---

## Topic → File Mapping

### LSDP Topics

| Topic | Primary KB File | Backup URL (from URL_REFERENCE.md) |
|-------|-----------------|-----------------------------------|
| **Streaming tables** | `kb-lsdp/01-core-concepts.md` | https://docs.databricks.com/aws/en/ldp/streaming-tables |
| **Materialized views** | `kb-lsdp/01-core-concepts.md` | https://docs.databricks.com/aws/en/ldp/materialized-views |
| **Flows (append, CDC)** | `kb-lsdp/01-core-concepts.md` | https://docs.databricks.com/aws/en/ldp/flows |
| **SQL syntax** | `kb-lsdp/02-sql-reference.md` | https://docs.databricks.com/aws/en/ldp/developer/sql-ref |
| **Python decorators/API** | `kb-lsdp/03-python-reference.md` | https://docs.databricks.com/aws/en/ldp/developer/python-ref |
| **Pipeline configuration** | `kb-lsdp/04-configuration.md` | https://docs.databricks.com/aws/en/ldp/configure-pipeline |
| **Pipeline properties** | `kb-lsdp/04-configuration.md` | https://docs.databricks.com/aws/en/ldp/properties |
| **Data quality/expectations** | `kb-lsdp/05-data-quality.md` | https://docs.databricks.com/aws/en/ldp/expectations |
| **CDC/APPLY CHANGES** | `kb-lsdp/06-cdc.md` | https://docs.databricks.com/aws/en/ldp/cdc |
| **SCD Type 1/2** | `kb-lsdp/06-cdc.md` | https://docs.databricks.com/aws/en/ldp/cdc |
| **Event logs/monitoring** | `kb-lsdp/07-monitoring.md` | https://docs.databricks.com/aws/en/ldp/monitor-event-logs |
| **Limitations** | `kb-lsdp/08-limitations.md` | https://docs.databricks.com/aws/en/ldp/limitations |
| **Unity Catalog integration** | `kb-lsdp/08-limitations.md` | https://docs.databricks.com/aws/en/ldp/unity-catalog |
| **Auto Loader** | `kb-lsdp/09-autoloader.md` | https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/ |
| **Auto Loader options** | `kb-lsdp/09-autoloader.md` | https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/options.html |
| **Schema inference/evolution** | `kb-lsdp/09-autoloader.md` | https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/schema.html |
| **File detection modes** | `kb-lsdp/09-autoloader.md` | https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/file-detection-modes.html |
| **GCS ingestion** | `kb-lsdp/09-autoloader.md` | https://docs.databricks.com/gcp/en/ingestion/cloud-object-storage/auto-loader/ |

### CI/CD Topics

| Topic | Primary KB File | Backup URL (from URL_REFERENCE.md) |
|-------|-----------------|-----------------------------------|
| **What are bundles** | `kb-cicd/01-asset-bundles.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/ |
| **Bundle YAML syntax** | `kb-cicd/02-bundle-yaml.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/settings |
| **Variables/substitutions** | `kb-cicd/02-bundle-yaml.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/variables |
| **Resources (jobs, pipelines)** | `kb-cicd/02-bundle-yaml.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/resources |
| **CLI commands** | `kb-cicd/03-cli-commands.md` | https://docs.databricks.com/aws/en/dev-tools/cli/bundle-commands |
| **CLI installation** | `kb-cicd/03-cli-commands.md` | https://docs.databricks.com/aws/en/dev-tools/cli/install |
| **Authentication (OAuth M2M)** | `kb-cicd/04-authentication.md` | https://docs.databricks.com/aws/en/dev-tools/auth/oauth-m2m |
| **Workload identity federation** | `kb-cicd/04-authentication.md` | https://docs.databricks.com/aws/en/dev-tools/auth/oauth-federation |
| **GitHub Actions** | `kb-cicd/05-github-actions.md` | https://docs.databricks.com/aws/en/dev-tools/ci-cd/github |
| **GitHub federation setup** | `kb-cicd/05-github-actions.md` | https://docs.databricks.com/aws/en/dev-tools/auth/provider-github |
| **Deployment modes** | `kb-cicd/01-asset-bundles.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/deployment-modes |
| **run_as configuration** | `kb-cicd/02-bundle-yaml.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/run-as |
| **Permissions** | `kb-cicd/02-bundle-yaml.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/permissions |
| **Job configuration** | `kb-cicd/06-jobs.md` | https://docs.databricks.com/aws/en/jobs/ |
| **Task types** | `kb-cicd/06-jobs.md` | https://docs.databricks.com/aws/en/dev-tools/bundles/job-task-types |

---

## Quick Reference Files

Always read these first for quick lookups:

```
.claude/kb-lsdp/00-index.md  → LSDP quick reference, decorators, SQL keywords
.claude/kb-cicd/00-index.md  → CI/CD quick reference, CLI commands, patterns
```

---

## Project Initialization Checklist

When starting a new LSDP + CI/CD project, verify these in order:

### 1. Project Structure
**KB Reference:** `kb-cicd/01-asset-bundles.md` (Bundle Structure section)

```
project/
├── databricks.yml           # Bundle config
├── resources/
│   ├── pipelines.yml        # LSDP pipeline definitions
│   └── jobs.yml             # Job definitions
├── src/
│   ├── bronze/              # Bronze layer notebooks
│   ├── silver/              # Silver layer notebooks
│   └── gold/                # Gold layer notebooks
└── .github/workflows/       # CI/CD workflows
```

### 2. Pipeline Definition
**KB Reference:** `kb-lsdp/02-sql-reference.md` or `kb-lsdp/03-python-reference.md`

Check syntax for:
- Streaming tables vs materialized views
- Auto Loader configuration
- Expectations/data quality
- CDC if needed

### 3. Bundle Configuration
**KB Reference:** `kb-cicd/02-bundle-yaml.md`

Essential sections:
- `bundle.name`
- `workspace` settings
- `resources.pipelines`
- `targets` (dev, prod)
- `run_as` for production

### 4. Authentication Setup
**KB Reference:** `kb-cicd/04-authentication.md`

Determine method:
- Development: OAuth U2M (interactive)
- CI/CD: OAuth M2M or Workload Identity Federation

### 5. GitHub Actions Workflow
**KB Reference:** `kb-cicd/05-github-actions.md`

Template selection:
- Workload identity (preferred)
- Service principal secret (fallback)

---

## Code Pattern Lookup

### LSDP Patterns

| I need to... | Look in | Section |
|--------------|---------|---------|
| Create streaming table (Python) | `kb-lsdp/03-python-reference.md` | `@dp.table()` |
| Create streaming table (SQL) | `kb-lsdp/02-sql-reference.md` | Streaming Table |
| Create materialized view | `kb-lsdp/03-python-reference.md` or `02-sql-reference.md` | Materialized View |
| Load from cloud files | `kb-lsdp/03-python-reference.md` | Auto Loader section |
| Add data quality checks | `kb-lsdp/05-data-quality.md` | Python/SQL Syntax |
| Implement CDC (SCD1/SCD2) | `kb-lsdp/06-cdc.md` | Complete Examples |
| Combine multiple sources | `kb-lsdp/01-core-concepts.md` | Flows section |
| Query event logs | `kb-lsdp/07-monitoring.md` | Common Queries |
| Check limitations | `kb-lsdp/08-limitations.md` | Full file |

### CI/CD Patterns

| I need to... | Look in | Section |
|--------------|---------|---------|
| Initialize bundle | `kb-cicd/03-cli-commands.md` | bundle init |
| Define pipeline in YAML | `kb-cicd/02-bundle-yaml.md` | Resources > Pipelines |
| Define job in YAML | `kb-cicd/06-jobs.md` | Bundle Job Configuration |
| Set up variables | `kb-cicd/02-bundle-yaml.md` | Variables |
| Configure dev/prod targets | `kb-cicd/02-bundle-yaml.md` | Targets |
| Set up GitHub Actions | `kb-cicd/05-github-actions.md` | Complete Workflow Examples |
| Configure service principal | `kb-cicd/04-authentication.md` | OAuth M2M |
| Set up workload identity | `kb-cicd/05-github-actions.md` | Federation Policy Setup |
| Deploy bundle | `kb-cicd/03-cli-commands.md` | bundle deploy |
| Run job/pipeline | `kb-cicd/03-cli-commands.md` | bundle run |

---

## When to Update Knowledge Base

Update the KB file when:

1. **Web search provides newer/better information**
   - Verify it's from official Databricks docs
   - Update relevant KB file with new content
   - Add date comment if significant change

2. **User provides correction**
   - Verify with documentation
   - Update KB if confirmed

3. **New feature discovered**
   - Add to appropriate KB file
   - Update index if new category

### Update Format

```markdown
<!-- Updated: YYYY-MM-DD - Brief reason -->
## New Section

Content here...
```

---

## Confidence Calibration

### 95%+ Confidence (Use KB directly)

- Exact syntax matches KB examples
- Question is clearly covered in KB
- No version-specific concerns
- Standard use case

### 80-94% Confidence (Verify with docs)

- Syntax is similar but not exact match
- Edge case not explicitly covered
- User mentions specific version
- Complex combination of features

### <80% Confidence (Search required)

- Topic not in KB
- New feature mentioned
- User reports KB info doesn't work
- Integration with external tools

---

## URL Reference File

When KB confidence is low, get URLs from:

```
.claude/URL_REFERENCE.md  → All documentation URLs organized by topic
```

Then use `WebFetch` with the specific URL.

---

## Common Scenarios

### Scenario 1: User asks about streaming table syntax

```
1. Read kb-lsdp/00-index.md (quick reference)
2. Read kb-lsdp/02-sql-reference.md OR kb-lsdp/03-python-reference.md
3. If confident → respond
4. If not → WebFetch https://docs.databricks.com/aws/en/ldp/streaming-tables
```

### Scenario 2: User wants to set up GitHub Actions

```
1. Read kb-cicd/05-github-actions.md
2. Read kb-cicd/04-authentication.md for auth setup
3. If confident → provide complete workflow
4. If not → WebFetch https://docs.databricks.com/aws/en/dev-tools/ci-cd/github
```

### Scenario 3: User asks about feature not in KB

```
1. Check kb-**/00-index.md for related topics
2. Search relevant KB files
3. If not found → get URL from URL_REFERENCE.md
4. WebFetch the URL
5. Respond AND update KB with new info
```

### Scenario 4: User reports something doesn't work

```
1. Check kb-**/08-limitations.md first
2. Verify syntax in relevant KB file
3. If KB seems correct → WebFetch latest docs
4. If docs differ → update KB
5. Provide corrected answer
```

---

## External Resources (Last Resort)

Only use if KB + official docs insufficient:

| Resource | URL | Use For |
|----------|-----|---------|
| Bundle Examples | https://github.com/databricks/bundle-examples | Real-world YAML examples |
| MLOps Stacks | https://github.com/databricks/mlops-stacks | ML project templates |
| Setup CLI Action | https://github.com/databricks/setup-cli | GitHub Actions reference |
| Databricks Community | https://community.databricks.com | Edge cases, workarounds |

---

## Summary

1. **Always start with KB files** - they're optimized for your use
2. **Use 00-index.md** for quick lookups
3. **Match topic to specific file** using the mapping tables
4. **WebFetch official docs** when confidence < 95%
5. **Update KB** when web provides better info
6. **Never guess** - if unsure, verify with documentation
