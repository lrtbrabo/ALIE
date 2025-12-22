# Databricks CI/CD Knowledge Base

## Quick Reference

**CLI Installation:**
```bash
# macOS/Linux
brew tap databricks/tap && brew install databricks

# Windows
winget install Databricks.DatabricksCLI

# curl (all platforms)
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh
```

**Bundle Lifecycle:**
```bash
databricks bundle init          # Create from template
databricks bundle validate      # Check configuration
databricks bundle deploy        # Deploy to workspace
databricks bundle run <job>     # Execute job/pipeline
databricks bundle destroy       # Remove resources
```

## Key Components

| Component | Purpose |
|-----------|---------|
| Databricks Asset Bundles | Infrastructure-as-code for jobs, pipelines, etc. |
| Databricks CLI | Command-line tool for bundle management |
| OAuth M2M | Service principal authentication for CI/CD |
| Workload Identity Federation | Secretless auth for GitHub Actions, etc. |
| Lakeflow Jobs | Workflow orchestration platform |

## Authentication Methods (Priority Order)

1. **Workload Identity Federation** - Best for CI/CD (no secrets)
2. **OAuth M2M** - Service principal with client_id/secret
3. **OAuth U2M** - Interactive user auth
4. **PAT** - Personal Access Token (deprecated)

## Files in This Knowledge Base

- `01-asset-bundles.md` - What bundles are, structure, lifecycle
- `02-bundle-yaml.md` - Configuration syntax and examples
- `03-cli-commands.md` - All bundle CLI commands
- `04-authentication.md` - OAuth, federation, profiles
- `05-github-actions.md` - CI/CD workflow examples
- `06-jobs.md` - Lakeflow Jobs configuration

## Common Patterns

### Development Target
```yaml
targets:
  dev:
    mode: development
    workspace:
      host: https://dev-workspace.cloud.databricks.com
```

### Production Target with Service Principal
```yaml
targets:
  prod:
    mode: production
    run_as:
      service_principal_name: "sp-app-id"
    workspace:
      host: https://prod-workspace.cloud.databricks.com
```

### GitHub Actions Deploy
```yaml
- uses: databricks/setup-cli@main
- run: databricks bundle deploy -t prod
  env:
    DATABRICKS_HOST: ${{ secrets.DATABRICKS_HOST }}
    DATABRICKS_CLIENT_ID: ${{ secrets.DATABRICKS_CLIENT_ID }}
    DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
```
