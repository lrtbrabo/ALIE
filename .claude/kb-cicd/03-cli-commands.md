# Databricks CLI Bundle Commands

## Installation

```bash
# macOS/Linux (Homebrew)
brew tap databricks/tap
brew install databricks

# Windows (WinGet)
winget install Databricks.DatabricksCLI

# All platforms (curl)
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh

# Verify
databricks -v  # Should be 0.205.0+
```

## Update

```bash
brew upgrade databricks           # Homebrew
winget upgrade Databricks.DatabricksCLI  # WinGet
```

## Global Flags

All commands support:

| Flag | Description |
|------|-------------|
| `-t, --target` | Specify target (dev, prod) |
| `-p, --profile` | Config profile name |
| `--var` | Set variable: `--var="key=value"` |
| `-o, --output` | Output format: `text` or `json` |
| `--debug` | Enable debug logging |
| `-h, --help` | Show help |

## Commands Reference

### bundle init

Create bundle from template.

```bash
databricks bundle init                        # Interactive
databricks bundle init default-python         # Default Python template
databricks bundle init default-sql            # Default SQL template
databricks bundle init https://github.com/org/template  # Custom
databricks bundle init --config-file params.json  # With params
databricks bundle init --output-dir ./my-project
```

**Flags:**
- `--branch` - Git branch for template
- `--tag` - Git tag for template
- `--config-file` - JSON with input parameters
- `--output-dir` - Output directory

### bundle validate

Verify configuration.

```bash
databricks bundle validate
databricks bundle validate -t prod
databricks bundle validate --output json
```

### bundle deploy

Deploy to workspace.

```bash
databricks bundle deploy
databricks bundle deploy -t prod
databricks bundle deploy --auto-approve       # Skip prompts
databricks bundle deploy --force              # Override Git validation
databricks bundle deploy --fail-on-active-runs
databricks bundle deploy --cluster-id 1234-567890-abc  # Dev mode only
```

**Flags:**
- `--auto-approve` - Skip interactive approvals
- `--force` - Override Git branch validation
- `--force-lock` - Force lock acquisition
- `--fail-on-active-runs` - Fail if jobs/pipelines running
- `-c, --cluster-id` - Override cluster (dev mode only)

### bundle plan

Preview changes without deploying.

```bash
databricks bundle plan
databricks bundle plan -t prod
```

### bundle run

Execute jobs, pipelines, or scripts.

```bash
# Basic
databricks bundle run my_job
databricks bundle run my_job -t prod

# With parameters
databricks bundle run my_job --params key1=val1,key2=val2
databricks bundle run my_job --notebook-params key=value

# Job control
databricks bundle run my_job --no-wait        # Don't wait for completion
databricks bundle run my_job --restart        # Restart if running

# Pipeline specific
databricks bundle run my_pipeline --validate-only
databricks bundle run my_pipeline --full-refresh-all
databricks bundle run my_pipeline --refresh-all
databricks bundle run my_pipeline --full-refresh table1,table2

# Run script
databricks bundle run -- python3 -c 'print("hello")'
```

**Job Flags:**
- `--no-wait` - Return immediately
- `--restart` - Restart if already running
- `--params` - Job parameters (k=v,k=v)
- `--notebook-params` - Notebook parameters
- `--python-params` - Python task parameters
- `--jar-params` - JAR task parameters
- `--sql-params` - SQL task parameters

**Pipeline Flags:**
- `--validate-only` - Validate without running
- `--full-refresh-all` - Full refresh all tables
- `--full-refresh` - Full refresh specific tables
- `--refresh-all` - Incremental refresh all
- `--refresh` - Incremental refresh specific tables

### bundle destroy

Remove deployed resources.

```bash
databricks bundle destroy
databricks bundle destroy -t prod
databricks bundle destroy --auto-approve
databricks bundle destroy --force-lock
```

### bundle summary

Display bundle info and resource links.

```bash
databricks bundle summary
databricks bundle summary -t prod
databricks bundle summary --force-pull
```

### bundle open

Open resource in browser.

```bash
databricks bundle open my_job
databricks bundle open my_pipeline
```

### bundle sync

Sync files to workspace.

```bash
databricks bundle sync                # One-time sync
databricks bundle sync --watch        # Watch for changes
databricks bundle sync --full         # Full sync (not incremental)
databricks bundle sync --dry-run      # Preview changes
```

### bundle generate

Generate config from existing resources.

```bash
# Job
databricks bundle generate job --existing-job-id 123456
databricks bundle generate job --existing-job-id 123456 --bind

# Pipeline
databricks bundle generate pipeline --existing-pipeline-id abc-123

# Dashboard
databricks bundle generate dashboard --existing-id xyz-789

# App
databricks bundle generate app --existing-app-name my-app
```

**Flags:**
- `--bind` - Auto-bind resource
- `-f, --force` - Overwrite existing files
- `-d, --config-dir` - Output directory (default: `resources`)
- `-s, --source-dir` - Source directory (default: `src`)

### bundle deployment bind/unbind

Link bundle to existing resources.

```bash
# Bind
databricks bundle deployment bind my_job 123456
databricks bundle deployment bind my_job 123456 --auto-approve

# Unbind
databricks bundle deployment unbind my_job
```

Supported: `app`, `cluster`, `dashboard`, `job`, `pipeline`, `model_serving_endpoint`, `quality_monitor`, `registered_model`, `schema`, `volume`

### bundle schema

Output JSON schema for config validation.

```bash
databricks bundle schema > bundle_schema.json
```

## Common Workflows

### Development Cycle

```bash
databricks bundle validate
databricks bundle deploy -t dev
databricks bundle run my_job -t dev
# Make changes...
databricks bundle deploy -t dev
databricks bundle run my_job -t dev --restart
```

### Production Deployment

```bash
databricks bundle validate -t prod
databricks bundle deploy -t prod --auto-approve
```

### CI/CD Pipeline

```bash
# In GitHub Actions / Azure DevOps
databricks bundle validate
databricks bundle deploy -t $ENVIRONMENT --auto-approve
databricks bundle run my_job -t $ENVIRONMENT --no-wait
```

### Migrate Existing Job

```bash
databricks bundle generate job --existing-job-id 123456 --bind
databricks bundle validate
databricks bundle deploy
```
