# Pipeline SDP - Databricks Asset Bundle

This project contains a Databricks Asset Bundle for deploying the Lakeflow Spark Declarative Pipeline workshop across multiple environments (dev, qa, prd).

## Overview

This bundle automates the deployment of:
- **Lakeflow Declarative Pipeline**: Processes orders and customer data through medallion architecture (Bronze → Silver → Gold)
- **Setup Job**: Initializes catalog, schemas, and sample data
- **Scheduled Job**: Runs setup followed by pipeline refresh

## Project Structure

```
women_bootcamp/
├── databricks.yml                    # Main bundle configuration
├── resources/
│   ├── pipeline_sdp_pipeline.yml    # Pipeline resource definition
│   └── pipeline_sdp_job.yml         # Job with setup + pipeline tasks
├── src/
│   ├── bronze/                      # Bronze layer (raw ingestion)
│   │   ├── customers.sql            # Customer CDC ingestion + validation
│   │   └── orders.sql               # Orders ingestion
│   ├── silver/                      # Silver layer (cleaned/transformed)
│   │   ├── customers.sql            # Customer CDC processing (SCD Type 1)
│   │   └── orders.sql               # Orders transformation
│   ├── gold/                        # Gold layer (aggregated/analytics)
│   │   ├── customer_summary.sql     # Customer summary metrics
│   │   └── order_summary.sql        # Daily order aggregations
│   └── setup/
│       └── setup.py                 # Environment setup notebook
├── .github/workflows/               # CI/CD pipelines
│   ├── validate.yml                 # PR validation
│   ├── deploy-dev.yml               # Dev deployment
│   └── deploy-prod.yml              # Production deployment
└── README.md                         # This file
```

## Prerequisites

1. **Databricks CLI** installed and configured
   ```bash
   pip install databricks-cli
   ```

2. **Authentication**: OAuth user-to-machine (U2M) authentication
   ```bash
   # For dev/qa environment
   databricks auth login --host https://adb-6313129442315904.4.azuredatabricks.net

   # For prd environment
   databricks auth login --host https://adb-984752964297111.11.azuredatabricks.net
   ```

3. **Unity Catalog**: Workspace must have Unity Catalog enabled

4. **Permissions**:
   - CREATE CATALOG privileges
   - Serverless compute enabled (recommended)

## Environments

The bundle supports three environments:

| Environment | Catalog | Workspace URL |
|------------|---------|---------------|
| **dev** | `lrtbrabo_dev` | `https://adb-6313129442315904.4.azuredatabricks.net` |
| **qa** | `lrtbrabo_qa` | `https://adb-6313129442315904.4.azuredatabricks.net` |
| **prd** | `lrtbrabo_prd` | `https://adb-984752964297111.11.azuredatabricks.net` |

## Quick Start

### 1. Authenticate

```bash
# For dev or qa
databricks auth login --host https://adb-6313129442315904.4.azuredatabricks.net

# For prd (separate workspace)
databricks auth login --host https://adb-984752964297111.11.azuredatabricks.net
```

### 2. Validate Configuration

```bash
# Validate for target environment
databricks bundle validate --target dev
databricks bundle validate --target qa
databricks bundle validate --target prd
```

### 3. Deploy Bundle

```bash
# Deploy to dev
databricks bundle deploy --target dev

# Deploy to qa
databricks bundle deploy --target qa

# Deploy to prd
databricks bundle deploy --target prd
```

### 4. Run the Job

```bash
# Run setup + pipeline for dev
databricks bundle run --target dev pipeline_sdp_job

# Run for qa
databricks bundle run --target qa pipeline_sdp_job

# Run for prd
databricks bundle run --target prd pipeline_sdp_job
```

## What Gets Created

When you deploy and run the bundle, it creates:

### Catalog and Schemas
- **Catalog**: `lrtbrabo_{environment}` (e.g., `lrtbrabo_dev`)
- **Schemas**:
  - `bronze` - Raw data ingestion layer
  - `silver` - Cleaned and validated data
  - `gold` - Business aggregations
  - `default` - For volumes

### Volume
- **Volume**: `lrtbrabo_{environment}.default.raw`
  - Landing zone for source files
  - Contains: `orders/`, `status/`, `customers/` directories

### Pipeline
- **Name**: `pipeline_sdp_{environment}`
- **Serverless**: Yes (recommended)
- **Edition**: ADVANCED
- **Photon**: Enabled
- **Libraries**:
  - `src/bronze/*.sql` - Bronze layer ingestion
  - `src/silver/*.sql` - Silver layer transformations
  - `src/gold/*.sql` - Gold layer aggregations

### Job
- **Name**: `pipeline_sdp_job_{environment}`
- **Tasks**:
  1. **setup_environment**: Runs [setup.py](src/setup/setup.py) with environment parameter (with retry policy)
  2. **refresh_pipeline**: Triggers the Lakeflow pipeline (with retry policy)

### Tables Created

**Orders Pipeline:**
- `bronze.orders` - Raw order JSON
- `silver.orders_clean` - Validated orders
- `gold.order_summary` - Daily aggregations

**Customers Pipeline (with CDC):**
- `bronze.customers_raw` - Raw CDC events
- `bronze.customers_clean` - Validated CDC events
- `silver.customers` - Current customer state (SCD Type 1)
- `gold.customer_summary` - Customer analytics

## Key Features

### Environment Isolation
- Each environment has its own catalog (`lrtbrabo_dev`, `lrtbrabo_qa`, `lrtbrabo_prd`)
- Dev and QA share a workspace but are isolated by catalog
- Production uses a separate workspace for additional isolation

### Automated Setup
- Job automatically runs setup notebook before pipeline
- Setup creates catalog, schemas, volume, and sample data
- Environment parameter ensures correct catalog is created

### Lakeflow Pipeline Features
- **Medallion Architecture**: Bronze → Silver → Gold
- **Change Data Capture**: Automatic CDC with `AUTO CDC INTO`
- **Data Quality**: Expectations at bronze and silver layers
- **Auto Loader**: Incremental file ingestion with `read_files()`
- **Serverless**: Auto-scaling, cost-effective compute

## Configuration Variables

Each target automatically sets these variables:

```yaml
environment: "dev" | "qa" | "prd"
catalog: "lrtbrabo_{environment}"
bronze_schema: "bronze"
silver_schema: "silver"
gold_schema: "gold"
volume_path: "/Volumes/lrtbrabo_{environment}/default/raw"
```

These variables are passed to:
- The pipeline configuration
- The setup notebook
- The job tasks

## Common Commands

```bash
# Validate bundle configuration
databricks bundle validate --target dev

# Deploy bundle
databricks bundle deploy --target dev

# Run the job (setup + pipeline)
databricks bundle run --target dev pipeline_sdp_job

# View bundle summary
databricks bundle summary --target dev

# Destroy all resources (cleanup)
databricks bundle destroy --target dev
```

## Scheduling

To enable scheduled runs for QA or Production:

1. Edit [resources/pipeline_sdp_job.yml](resources/pipeline_sdp_job.yml)
2. Uncomment and configure the `schedule` section:

```yaml
schedule:
  quartz_cron_expression: "0 0 2 * * ?"  # Daily at 2 AM
  timezone_id: "UTC"
  pause_status: "UNPAUSED"
```

3. Deploy the updated bundle:
```bash
databricks bundle deploy --target qa
```

## Troubleshooting

### Authentication Issues
- Ensure you're authenticated to the correct workspace
- Use `databricks auth login --host <workspace-url>` to authenticate

### "Catalog already exists"
- This is normal if setup has run before
- The setup notebook handles existing catalogs gracefully

### "Volume not found"
- Ensure the setup task completed successfully
- Check job logs in Databricks workspace

### Pipeline Errors
- Check pipeline event logs in the Databricks UI
- Verify configuration variables are set correctly
- Ensure serverless is enabled in your workspace

### Permission Denied
- Verify you have CREATE CATALOG privileges
- Contact workspace admin if needed

## Development Workflow

1. **Make Changes**: Edit SQL files or configuration locally
2. **Validate**: `databricks bundle validate --target dev`
3. **Deploy to Dev**: `databricks bundle deploy --target dev`
4. **Test**: `databricks bundle run --target dev pipeline_sdp_job`
5. **Promote to QA**: `databricks bundle deploy --target qa`
6. **Promote to Prod**: `databricks bundle deploy --target prd`

## CI/CD with GitHub Actions

This project includes GitHub Actions workflows for automated deployment:

### Workflows

| Workflow | Trigger | Description |
|----------|---------|-------------|
| `validate.yml` | Pull request to main/dev | Validates bundle configuration |
| `deploy-dev.yml` | Push to dev branch | Deploys to development environment |
| `deploy-prod.yml` | Push to main branch | Deploys to production environment |

### Required GitHub Secrets/Variables

Configure these in your GitHub repository settings:

| Name | Type | Description |
|------|------|-------------|
| `DATABRICKS_HOST` | Variable | Workspace URL |
| `DATABRICKS_CLIENT_ID` | Variable | Service principal application ID |
| `DATABRICKS_CLIENT_SECRET` | Secret | Service principal secret |
| `SERVICE_PRINCIPAL_ID` | Variable | SP ID for run_as (production only) |

### Setup Instructions

1. Create a service principal in Databricks Account Console
2. Add the service principal to your workspace
3. Generate an OAuth secret for the service principal
4. Configure GitHub repository secrets and variables
5. Push to trigger deployments

## Additional Resources

- [Databricks Asset Bundles Documentation](https://docs.databricks.com/en/dev-tools/bundles/)
- [Lakeflow Declarative Pipelines Documentation](https://docs.databricks.com/en/delta-live-tables/)

## Support

For questions or issues:
1. Review the troubleshooting section above
2. Check Databricks documentation
3. Review job logs in the Databricks workspace
4. Contact your Databricks workspace administrator

---

**Version**: 1.0
**Last Updated**: November 2025
