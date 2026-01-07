# Auto Loader

## Overview

Auto Loader = Structured Streaming source (`cloudFiles`) that incrementally processes new files as they arrive in cloud storage.

**Key capabilities:**
- Exactly-once processing with RocksDB checkpointing
- Automatic schema inference and evolution
- Supports billions of files, millions per hour
- Integrates with LSDP pipelines

## Supported Sources

| Cloud | Protocol |
|-------|----------|
| Amazon S3 | `s3://` |
| Azure Data Lake Storage | `abfss://` |
| Azure Blob Storage | `wasbs://` |
| Google Cloud Storage | `gs://` |
| Databricks File System | `dbfs:/` |
| Unity Catalog Volumes | `/Volumes/catalog/schema/volume/` |

## File Formats

Supported: `json`, `csv`, `xml`, `parquet`, `avro`, `orc`, `text`, `binaryFile`

## File Detection Modes

| Mode | How it Works | Best For |
|------|--------------|----------|
| **Directory Listing** | Lists input directory for new files | Quick start, simple setup |
| **File Notification** | Uses cloud notifications (SNS/SQS, Event Grid, Pub/Sub) | Production workloads, high performance |

**Recommendation:** Use file notification mode for production workloads.

## SQL Syntax (LSDP)

### Basic read_files()

```sql
SELECT * FROM STREAM read_files(
  path,
  format => "json" | "csv" | "parquet" | "avro" | "xml" | "text" | "binaryFile",
  [option => value, ...]
)
```

### Complete Example with Options

```sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.orders_raw
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false
  )
AS SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file,
  _metadata.file_path AS source_path
FROM STREAM read_files(
  "${source}/orders",
  format => "json",
  inferColumnTypes => "true",
  rescuedDataColumn => "_rescued_data"
);
```

### GCS Source Example

```sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.events_raw
AS SELECT
  *,
  _metadata.file_name AS source_file
FROM STREAM read_files(
  "gs://my-bucket/events/",
  format => "json"
);
```

### Volume Source Example

```sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.data_raw
AS SELECT * FROM STREAM read_files(
  "/Volumes/${catalog}/default/raw/data/",
  format => "parquet"
);
```

## Python Syntax

### Basic Usage

```python
from pyspark import pipelines as dp

@dp.table()
def raw_events():
    return (
        spark.readStream
        .format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("cloudFiles.inferColumnTypes", "true")
        .load("/path/to/source/")
    )
```

### With Schema Location

```python
@dp.table()
def raw_events():
    return (
        spark.readStream
        .format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("cloudFiles.schemaLocation", "/path/to/schema/")
        .option("cloudFiles.schemaEvolutionMode", "addNewColumns")
        .load("/path/to/source/")
    )
```

## Common Options

### Core Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `cloudFiles.format` | String | Required | File format: json, csv, parquet, etc. |
| `cloudFiles.schemaLocation` | String | None | Location for inferred schema storage |
| `cloudFiles.inferColumnTypes` | Boolean | `false` | Infer exact column types (not just strings) |
| `cloudFiles.schemaEvolutionMode` | String | `addNewColumns` | How to handle schema changes |
| `cloudFiles.schemaHints` | String | None | Override inferred types (SQL syntax) |

### Performance Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `cloudFiles.maxFilesPerTrigger` | Integer | 1000 | Max new files per micro-batch |
| `cloudFiles.maxBytesPerTrigger` | String | None | Max bytes per trigger (e.g., "10g") |
| `cloudFiles.includeExistingFiles` | Boolean | `true` | Process existing files on start |

### Data Quality Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `rescuedDataColumn` | String | None | Column for unparseable data |
| `columnNameOfCorruptRecord` | String | `_corrupt_record` | Column for corrupt records |
| `mode` | String | `PERMISSIVE` | PERMISSIVE, DROPMALFORMED, FAILFAST |

### File Notification Mode

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `cloudFiles.useNotifications` | Boolean | `false` | Enable file notification mode |
| `cloudFiles.useManagedFileEvents` | Boolean | N/A | Use file events for external locations (DBR 14.3+) |

## Schema Evolution Modes

| Mode | Behavior |
|------|----------|
| `addNewColumns` | Add new columns automatically (default) |
| `rescue` | Put new columns in rescued data column |
| `failOnNewColumns` | Fail stream on new columns |
| `none` | Ignore new columns |

## Schema Hints

Override inferred types:

```sql
-- In SQL
SELECT * FROM STREAM read_files(
  "/path/",
  format => "json",
  schemaHints => "customer_id INT, amount DECIMAL(10,2), tags ARRAY<STRING>"
)
```

```python
# In Python
.option("cloudFiles.schemaHints", "customer_id INT, amount DECIMAL(10,2)")
```

## Source File Metadata

Available `_metadata` fields:

| Field | Description |
|-------|-------------|
| `_metadata.file_path` | Full path to source file |
| `_metadata.file_name` | File name only |
| `_metadata.file_size` | Size in bytes |
| `_metadata.file_modification_time` | Last modified timestamp |

**Example:**
```sql
SELECT
  *,
  _metadata.file_name AS source_file,
  _metadata.file_modification_time AS file_timestamp
FROM STREAM read_files("/path/", format => "json")
```

## Rescued Data Column

Captures data that couldn't be parsed:

```sql
SELECT * FROM STREAM read_files(
  "/path/",
  format => "json",
  rescuedDataColumn => "_rescued_data"
)
```

**Contents:** JSON with unmatched data due to:
- Missing columns in schema
- Type mismatches
- Case mismatches (when case-sensitive)

## JSON Format Options

| Option | Default | Description |
|--------|---------|-------------|
| `multiLine` | `false` | Records span multiple lines |
| `allowComments` | `false` | Allow Java/C++ style comments |
| `allowSingleQuotes` | `true` | Allow single quotes for strings |
| `dateFormat` | `yyyy-MM-dd` | Date parsing format |
| `timestampFormat` | `yyyy-MM-dd'T'HH:mm:ss[.SSS][XXX]` | Timestamp format |
| `inferTimestamp` | `false` | Infer timestamp strings |
| `primitivesAsString` | `false` | Infer all primitives as strings |

## CSV Format Options

| Option | Default | Description |
|--------|---------|-------------|
| `header` | `false` | First line is header |
| `sep` / `delimiter` | `,` | Column separator |
| `quote` | `"` | Quote character |
| `escape` | `\` | Escape character |
| `multiLine` | `false` | Records span multiple lines |
| `inferSchema` | `false` | Infer column types |
| `nullValue` | `""` | Null value representation |
| `dateFormat` | `yyyy-MM-dd` | Date parsing format |

## Parquet/Avro Options

| Option | Default | Description |
|--------|---------|-------------|
| `mergeSchema` | `false` | Merge schema across files |
| `readerCaseSensitive` | `true` | Case-sensitive column matching |

## GCS-Specific Options

| Option | Description |
|--------|-------------|
| `cloudFiles.projectId` | GCS project ID for bucket and Pub/Sub |
| `cloudFiles.subscription` | Google Cloud Pub/Sub subscription name |
| `databricks.serviceCredential` | Databricks service credential name (DBR 16.1+) |
| `cloudFiles.client` | Google Service Account client ID |
| `cloudFiles.clientEmail` | Google Service Account email |
| `cloudFiles.privateKey` | Google Service Account private key |
| `cloudFiles.privateKeyId` | Google Service Account private key ID |

## File Cleanup Options

| Option | Default | Description |
|--------|---------|-------------|
| `cloudFiles.cleanSource` | `OFF` | OFF, DELETE, or MOVE |
| `cloudFiles.cleanSource.retentionDuration` | 30 days | Time before cleanup |
| `cloudFiles.cleanSource.moveDestination` | None | Destination for MOVE |

## Partition Inference

Auto Loader infers Hive-style partitions:

```
/data/event=click/date=2024-01-01/file.json
      ↓
Columns: event, date (inferred from path)
```

Manual configuration:
```sql
SELECT * FROM STREAM read_files(
  "/path/",
  format => "json",
  partitionColumns => "event,date"
)
```

## Best Practices

### 1. Always Use Rescued Data Column

```sql
SELECT * FROM STREAM read_files(
  "${source}/data",
  format => "json",
  rescuedDataColumn => "_rescued_data"
)
```

### 2. Prevent Accidental Full Refresh on Raw Tables

```sql
CREATE OR REFRESH STREAMING TABLE raw_data
  TBLPROPERTIES ("pipelines.reset.allowed" = false)
AS SELECT * FROM STREAM read_files(...)
```

### 3. Track Source File for Lineage

```sql
SELECT
  *,
  _metadata.file_name AS source_file,
  _metadata.file_modification_time AS file_timestamp
FROM STREAM read_files(...)
```

### 4. Use Schema Hints for Critical Columns

```sql
SELECT * FROM STREAM read_files(
  "/path/",
  format => "json",
  inferColumnTypes => "true",
  schemaHints => "customer_id LONG, order_id STRING"
)
```

### 5. Set Appropriate Trigger Limits for Large Backlogs

```python
.option("cloudFiles.maxFilesPerTrigger", "10000")
.option("cloudFiles.maxBytesPerTrigger", "50g")
```

## Limitations

- Schema inference samples first 50GB or 1000 files (whichever first)
- Schema location required for schema evolution tracking
- File notification mode requires additional cloud permissions
- Cannot use with non-Delta streaming sinks outside LSDP

## Complete LSDP Example

```sql
-- Bronze: Raw ingestion from GCS with Auto Loader
CREATE OR REFRESH STREAMING TABLE ${catalog}.${bronze_schema}.events_raw
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false
  )
AS SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file,
  _metadata.file_path AS source_path,
  _metadata.file_modification_time AS file_timestamp
FROM STREAM read_files(
  "${source}/events",
  format => "json",
  inferColumnTypes => "true",
  rescuedDataColumn => "_rescued_data",
  schemaEvolutionMode => "addNewColumns"
);
```
