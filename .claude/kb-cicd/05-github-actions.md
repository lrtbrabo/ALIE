# GitHub Actions for Databricks

## Setup Action

```yaml
- uses: databricks/setup-cli@main
```

Installs and configures Databricks CLI in workflow.

## Authentication Methods

### 1. Workload Identity Federation (Recommended)

No secrets stored. Uses GitHub OIDC tokens.

**Prerequisites:**
1. Create service principal
2. Configure federation policy
3. Set repository variables

**Workflow:**
```yaml
name: Deploy Bundle

on:
  push:
    branches: [main]

permissions:
  id-token: write
  contents: read

jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: prod  # Must match federation policy
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - run: databricks bundle deploy -t prod
```

### 2. OAuth M2M (Service Principal Secret)

Store `DATABRICKS_CLIENT_SECRET` as GitHub secret.

```yaml
jobs:
  deploy:
    runs-on: ubuntu-latest
    env:
      DATABRICKS_HOST: ${{ secrets.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ secrets.DATABRICKS_CLIENT_ID }}
      DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - run: databricks bundle deploy -t prod
```

### 3. Personal Access Token (Legacy)

```yaml
env:
  DATABRICKS_HOST: ${{ secrets.DATABRICKS_HOST }}
  DATABRICKS_TOKEN: ${{ secrets.DATABRICKS_TOKEN }}
```

## Complete Workflow Examples

### Validate on PR, Deploy on Merge

```yaml
name: CI/CD

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

permissions:
  id-token: write
  contents: read

jobs:
  validate:
    runs-on: ubuntu-latest
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - run: databricks bundle validate -t prod

  deploy:
    needs: validate
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: prod
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - run: databricks bundle deploy -t prod --auto-approve
```

### Multi-Environment Deployment

```yaml
name: Deploy

on:
  push:
    branches:
      - develop
      - main

permissions:
  id-token: write
  contents: read

jobs:
  set-environment:
    runs-on: ubuntu-latest
    outputs:
      environment: ${{ steps.set-env.outputs.environment }}
      target: ${{ steps.set-env.outputs.target }}
    steps:
      - id: set-env
        run: |
          if [[ "${{ github.ref }}" == "refs/heads/main" ]]; then
            echo "environment=prod" >> $GITHUB_OUTPUT
            echo "target=prod" >> $GITHUB_OUTPUT
          else
            echo "environment=dev" >> $GITHUB_OUTPUT
            echo "target=dev" >> $GITHUB_OUTPUT
          fi

  deploy:
    needs: set-environment
    runs-on: ubuntu-latest
    environment: ${{ needs.set-environment.outputs.environment }}
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - run: |
          databricks bundle validate -t ${{ needs.set-environment.outputs.target }}
          databricks bundle deploy -t ${{ needs.set-environment.outputs.target }} --auto-approve
```

### Deploy and Run Job

```yaml
name: Deploy and Run

on:
  workflow_dispatch:
    inputs:
      target:
        description: 'Target environment'
        required: true
        default: 'dev'
        type: choice
        options:
          - dev
          - prod

jobs:
  deploy-and-run:
    runs-on: ubuntu-latest
    environment: ${{ inputs.target }}
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: databricks/setup-cli@main
      - name: Deploy
        run: databricks bundle deploy -t ${{ inputs.target }} --auto-approve
      - name: Run Job
        run: databricks bundle run my_job -t ${{ inputs.target }}
```

### Build Python Wheel and Deploy

```yaml
name: Build and Deploy

on:
  push:
    branches: [main]

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.10'
      - run: |
          pip install build
          python -m build
      - uses: actions/upload-artifact@v4
        with:
          name: wheel
          path: dist/*.whl

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment: prod
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/download-artifact@v4
        with:
          name: wheel
          path: dist
      - uses: databricks/setup-cli@main
      - run: databricks bundle deploy -t prod --auto-approve
```

### Prevent Concurrent Runs

```yaml
concurrency:
  group: deploy-${{ github.ref }}
  cancel-in-progress: false

jobs:
  deploy:
    # ... deployment steps
```

## Repository Configuration

### Variables (Settings → Secrets and variables → Actions → Variables)

| Variable | Value |
|----------|-------|
| `DATABRICKS_HOST` | `https://workspace.cloud.databricks.com` |
| `DATABRICKS_CLIENT_ID` | Service principal application ID |

### Secrets (for OAuth M2M only)

| Secret | Value |
|--------|-------|
| `DATABRICKS_CLIENT_SECRET` | Service principal secret |

### Environments

Create environments (dev, staging, prod) for:
- Environment-specific variables
- Approval rules
- Federation policy matching

## Federation Policy Setup

```bash
# Get service principal ID
SP_ID=$(databricks service-principals list --output json | jq -r '.[] | select(.display_name=="my-sp") | .id')

# Create federation policy
databricks account service-principal-federation-policy create $SP_ID \
  --json '{
    "oidc_policy": {
      "issuer": "https://token.actions.githubusercontent.com",
      "audiences": ["your-account-id"],
      "subject": "repo:your-org/your-repo:environment:prod"
    }
  }'
```

**Subject patterns:**
- `repo:org/repo:environment:prod` - Specific environment
- `repo:org/repo:ref:refs/heads/main` - Specific branch
- `repo:org/repo:pull_request` - Any PR
