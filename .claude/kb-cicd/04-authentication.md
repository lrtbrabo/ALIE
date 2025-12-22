# Databricks Authentication

## Methods Overview

| Method | Use Case | Secrets Required |
|--------|----------|------------------|
| Workload Identity Federation | CI/CD (GitHub, Azure DevOps) | No |
| OAuth M2M | Service principal automation | Yes (client_id/secret) |
| OAuth U2M | Interactive user | No (browser auth) |
| PAT | Legacy | Yes (token) |

## Priority Order

CLI/SDK evaluates in order:
1. Bundle settings
2. Environment variables
3. Config profiles (`.databrickscfg`)

## OAuth M2M (Service Principals)

### Setup

1. Create service principal in Account Console
2. Add to workspace
3. Generate OAuth secret (valid up to 2 years)
4. Configure credentials

### Environment Variables

**Workspace operations:**
```bash
export DATABRICKS_HOST="https://workspace.cloud.databricks.com"
export DATABRICKS_CLIENT_ID="service-principal-app-id"
export DATABRICKS_CLIENT_SECRET="secret-value"
```

**Account operations:**
```bash
export DATABRICKS_HOST="https://accounts.cloud.databricks.com"
export DATABRICKS_ACCOUNT_ID="account-id"
export DATABRICKS_CLIENT_ID="service-principal-app-id"
export DATABRICKS_CLIENT_SECRET="secret-value"
```

### Config Profile

`~/.databrickscfg`:
```ini
[prod]
host          = https://workspace.cloud.databricks.com
client_id     = service-principal-app-id
client_secret = secret-value

[account]
host          = https://accounts.cloud.databricks.com
account_id    = account-id
client_id     = service-principal-app-id
client_secret = secret-value
```

Use: `databricks bundle deploy -p prod`

### Token Endpoint (Manual)

**Workspace:**
```bash
curl --request POST \
  --url "https://workspace.cloud.databricks.com/oidc/v1/token" \
  --user "$CLIENT_ID:$CLIENT_SECRET" \
  --data "grant_type=client_credentials&scope=all-apis"
```

**Account:**
```bash
curl --request POST \
  --url "https://accounts.cloud.databricks.com/oidc/accounts/$ACCOUNT_ID/v1/token" \
  --user "$CLIENT_ID:$CLIENT_SECRET" \
  --data "grant_type=client_credentials&scope=all-apis"
```

Response: `access_token` valid for 3600 seconds (1 hour).

## Workload Identity Federation

No secrets stored. CI/CD platform provides identity tokens exchanged for Databricks tokens.

### Supported Providers
- GitHub Actions
- Azure DevOps
- GitLab CI/CD
- CircleCI
- Terraform Cloud
- Bitbucket Pipelines

### Setup Steps

1. Create service principal
2. Create federation policy (via CLI or API)
3. Configure CI/CD workflow

### Federation Policy (GitHub Example)

```bash
databricks account service-principal-federation-policy create $SP_ID \
  --json '{
    "oidc_policy": {
      "issuer": "https://token.actions.githubusercontent.com",
      "audiences": ["your-account-id"],
      "subject": "repo:org/repo:environment:prod"
    }
  }'
```

### GitHub Actions Configuration

```yaml
permissions:
  id-token: write
  contents: read

jobs:
  deploy:
    environment: prod
    env:
      DATABRICKS_AUTH_TYPE: github-oidc
      DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
      DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
    steps:
      - uses: databricks/setup-cli@main
      - run: databricks bundle deploy -t prod
```

## OAuth U2M (Interactive)

For development/manual use:

```bash
databricks auth login --host https://workspace.cloud.databricks.com
```

Opens browser, stores short-lived token (~1 hour).

## Personal Access Token (Legacy)

**Not recommended.** Use for legacy compatibility only.

```bash
export DATABRICKS_HOST="https://workspace.cloud.databricks.com"
export DATABRICKS_TOKEN="dapi..."
```

Or in `.databrickscfg`:
```ini
[legacy]
host  = https://workspace.cloud.databricks.com
token = dapi...
```

## Bundle Authentication

In `databricks.yml`:

```yaml
workspace:
  host: https://workspace.cloud.databricks.com
  # One of:
  profile: my-profile           # Use config profile
  auth_type: oauth-m2m          # Explicit type
  client_id: ${var.client_id}   # From variable
```

**Note:** Cannot use variables for auth values (`host`, `client_id`, `client_secret`).

## Troubleshooting

| Issue | Check |
|-------|-------|
| 401 Unauthorized | Verify credentials, check SP workspace access |
| Token expired | OAuth auto-refreshes; PAT needs manual renewal |
| Wrong workspace | Check `DATABRICKS_HOST` has no `/api` suffix |
| Multiple configs | Unset conflicting env vars |
| Connection failed | `curl -I https://your-host` to test |

## Service Principal Permissions

For CI/CD deployment, service principal needs:
- Workspace access (added to workspace)
- `CAN_MANAGE` on resources being deployed
- Unity Catalog privileges if using UC
- Cluster create/attach permissions for jobs
