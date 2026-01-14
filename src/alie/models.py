"""Pydantic models for ALIE configuration validation."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Valid Spark SQL types for schema hints
VALID_SPARK_TYPES = {
    "STRING",
    "INT",
    "INTEGER",
    "LONG",
    "BIGINT",
    "SHORT",
    "SMALLINT",
    "BYTE",
    "TINYINT",
    "FLOAT",
    "DOUBLE",
    "BOOLEAN",
    "DATE",
    "TIMESTAMP",
    "BINARY",
}

# Valid file formats for Auto Loader
VALID_FORMATS = {"json", "csv", "parquet", "avro", "xml", "text", "binaryFile"}


def is_valid_sql_identifier(name: str) -> bool:
    """Check if name is a valid SQL identifier."""
    return bool(re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name))


def is_valid_spark_type(type_str: str) -> bool:
    """Check if type string is a valid Spark SQL type."""
    # Handle simple types
    upper_type = type_str.upper().strip()
    if upper_type in VALID_SPARK_TYPES:
        return True

    # Handle parameterized types like DECIMAL(10,2), ARRAY<STRING>, MAP<STRING, INT>
    if re.match(r"^DECIMAL\s*\(\s*\d+\s*(,\s*\d+\s*)?\)$", upper_type):
        return True
    if re.match(r"^ARRAY\s*<.+>$", upper_type):
        return True
    if re.match(r"^MAP\s*<.+,.+>$", upper_type):
        return True
    if re.match(r"^STRUCT\s*<.+>$", upper_type):
        return True

    return False


class SoftDeleteConfig(BaseModel):
    """Configuration for soft delete handling."""

    enabled: bool = True
    column: str = "is_deleted"
    timestamp_column: str = "deleted_at"

    @field_validator("column", "timestamp_column")
    @classmethod
    def validate_column_names(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"'{v}' is not a valid SQL column name")
        return v


class AutoloaderConfig(BaseModel):
    """Configuration for Auto Loader settings."""

    infer_column_types: bool = True
    rescued_data_column: str = "_rescued_data"
    schema_evolution_mode: Literal["addNewColumns", "rescue", "failOnNewColumns", "none"] = (
        "addNewColumns"
    )

    @field_validator("rescued_data_column")
    @classmethod
    def validate_rescued_column(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"'{v}' is not a valid column name")
        return v


class ValidationRule(BaseModel):
    """A single validation rule."""

    name: str
    condition: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Validation rule name '{v}' is not a valid identifier")
        return v


class ValidationConfig(BaseModel):
    """Configuration for data validation."""

    rules: list[ValidationRule] = Field(default_factory=list)
    on_failure: Literal["quarantine", "drop", "warn"] = "quarantine"


class TransformConfig(BaseModel):
    """Configuration for data transformations."""

    expressions: dict[str, str] | None = None
    python_file: str | None = None

    @model_validator(mode="after")
    def validate_transform_options(self) -> TransformConfig:
        if self.expressions and self.python_file:
            raise ValueError("Cannot specify both 'expressions' and 'python_file'")
        if not self.expressions and not self.python_file:
            raise ValueError("Must specify either 'expressions' or 'python_file'")
        return self

    @field_validator("expressions")
    @classmethod
    def validate_expressions(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v:
            for col_name in v:
                if not is_valid_sql_identifier(col_name):
                    raise ValueError(f"Transform column name '{col_name}' is not valid")
        return v


class TableConfig(BaseModel):
    """Configuration for a single table."""

    name: str
    source_path: str
    primary_key: str | list[str]
    sequence_by: str
    operation_column: str = "operation"
    format: str | None = None  # None means use defaults.format
    table_schema: str | None = Field(default=None, alias="schema")
    schema_hints: dict[str, str] | None = None
    validation: ValidationConfig | None = None
    transform: TransformConfig | None = None
    soft_delete: SoftDeleteConfig | None = None
    reset_allowed: bool = True  # Allow full refresh by default for schema changes

    @model_validator(mode="after")
    def validate_schema_options(self) -> TableConfig:
        """Ensure schema and schema_hints are mutually exclusive, and validate required columns."""
        if self.table_schema and self.schema_hints:
            raise ValueError(
                "Cannot specify both 'schema' and 'schema_hints'. "
                "Use 'schema' for full schema definition or 'schema_hints' for type overrides."
            )

        # If explicit schema is provided, validate that required columns exist
        if self.table_schema:
            schema_columns = self._extract_schema_columns(self.table_schema)

            # Check primary key columns
            pk_columns = (
                [self.primary_key] if isinstance(self.primary_key, str) else self.primary_key
            )
            for pk in pk_columns:
                if pk not in schema_columns:
                    raise ValueError(
                        f"Primary key column '{pk}' not found in schema. "
                        f"Schema columns: {', '.join(sorted(schema_columns))}"
                    )

            # Check sequence_by column
            if self.sequence_by not in schema_columns:
                raise ValueError(
                    f"sequence_by column '{self.sequence_by}' not found in schema. "
                    f"Schema columns: {', '.join(sorted(schema_columns))}"
                )

            # Check operation_column
            if self.operation_column not in schema_columns:
                raise ValueError(
                    f"operation_column '{self.operation_column}' not found in schema. "
                    f"Schema columns: {', '.join(sorted(schema_columns))}"
                )

        return self

    @staticmethod
    def _extract_schema_columns(schema: str) -> set[str]:
        """Extract column names from a schema DDL string."""
        columns = set()
        current = ""
        depth = 0
        for char in schema:
            if char in "(<":
                depth += 1
                current += char
            elif char in ")>":
                depth -= 1
                current += char
            elif char == "," and depth == 0:
                if current.strip():
                    col_name = current.strip().split()[0]
                    columns.add(col_name)
                current = ""
            else:
                current += char
        if current.strip():
            col_name = current.strip().split()[0]
            columns.add(col_name)
        return columns

    @field_validator("table_schema")
    @classmethod
    def validate_table_schema(cls, v: str | None) -> str | None:
        """Validate schema DDL string format."""
        if v is None:
            return v

        # Basic validation: should contain at least one column definition
        v = v.strip()
        if not v:
            raise ValueError("Schema cannot be empty")

        # Split on commas, but respect nested structures (parentheses and angle brackets)
        # e.g., "id STRING, amount DECIMAL(10,2), data STRUCT<a:INT,b:STRING>"
        parts = []
        current = ""
        depth = 0
        for char in v:
            if char in "(<":
                depth += 1
                current += char
            elif char in ")>":
                depth -= 1
                current += char
            elif char == "," and depth == 0:
                parts.append(current.strip())
                current = ""
            else:
                current += char
        if current.strip():
            parts.append(current.strip())

        # Validate each column definition
        for part in parts:
            tokens = part.split()
            if len(tokens) < 2:
                raise ValueError(
                    f"Invalid schema format: '{part}'. "
                    "Expected 'column_name TYPE' format (e.g., 'id STRING, amount DECIMAL(10,2)')"
                )
            col_name = tokens[0]
            if not is_valid_sql_identifier(col_name):
                raise ValueError(f"Invalid column name in schema: '{col_name}'")

        return v

    @field_validator("name")
    @classmethod
    def validate_table_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Table name '{v}' is not a valid SQL identifier")
        return v

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v.lower() not in VALID_FORMATS:
            raise ValueError(
                f"Invalid format '{v}'. Must be one of: {', '.join(sorted(VALID_FORMATS))}"
            )
        return v.lower()

    @field_validator("primary_key")
    @classmethod
    def validate_primary_key(cls, v: str | list[str]) -> str | list[str]:
        keys = [v] if isinstance(v, str) else v
        for key in keys:
            if not is_valid_sql_identifier(key):
                raise ValueError(f"Primary key column '{key}' is not a valid identifier")
        return v

    @field_validator("sequence_by", "operation_column")
    @classmethod
    def validate_column_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Column name '{v}' is not a valid identifier")
        return v

    @field_validator("schema_hints")
    @classmethod
    def validate_schema_hints(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v:
            for col_name, col_type in v.items():
                if not is_valid_sql_identifier(col_name):
                    raise ValueError(f"Column name '{col_name}' in schema_hints is not valid")
                if not is_valid_spark_type(col_type):
                    raise ValueError(
                        f"Invalid type '{col_type}' in schema_hints for column '{col_name}'"
                    )
        return v

    @property
    def primary_key_list(self) -> list[str]:
        """Return primary key as a list."""
        if isinstance(self.primary_key, str):
            return [self.primary_key]
        return self.primary_key

    @property
    def has_validation(self) -> bool:
        """Check if validation is enabled."""
        return self.validation is not None and len(self.validation.rules) > 0

    @property
    def has_transform(self) -> bool:
        """Check if transform is configured."""
        return self.transform is not None

    @property
    def uses_python_transform(self) -> bool:
        """Check if table uses Python transform file."""
        return self.transform is not None and self.transform.python_file is not None

    @property
    def has_explicit_schema(self) -> bool:
        """Check if table has an explicit schema defined (no inference)."""
        return self.table_schema is not None

    model_config = {"populate_by_name": True}


class DefaultsConfig(BaseModel):
    """Default configuration values."""

    format: str = "json"
    scd_type: Literal[1] = 1  # Only SCD Type 1 supported initially
    soft_delete: SoftDeleteConfig = Field(default_factory=SoftDeleteConfig)
    autoloader: AutoloaderConfig = Field(default_factory=AutoloaderConfig)

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        if v.lower() not in VALID_FORMATS:
            raise ValueError(
                f"Invalid format '{v}'. Must be one of: {', '.join(sorted(VALID_FORMATS))}"
            )
        return v.lower()


class ProjectConfig(BaseModel):
    """Project-level configuration."""

    name: str
    catalog: str
    schema_name: str = Field(alias="schema")
    # Support both source_path (preferred) and source_bucket (backward compatible)
    source_path: str | None = Field(default=None)
    source_bucket: str | None = Field(default=None)
    # Optional workspace host URL for databricks.yml
    workspace_host: str | None = Field(default=None)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Project name '{v}' is not a valid identifier")
        return v

    @field_validator("catalog")
    @classmethod
    def validate_catalog(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Catalog name '{v}' is not a valid identifier")
        return v

    @field_validator("schema_name")
    @classmethod
    def validate_schema(cls, v: str) -> str:
        if not is_valid_sql_identifier(v):
            raise ValueError(f"Schema name '{v}' is not a valid identifier")
        return v

    @field_validator("workspace_host")
    @classmethod
    def validate_workspace_host(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v.startswith("https://"):
            raise ValueError(f"workspace_host must be a valid HTTPS URL, got '{v}'")
        # Remove trailing slash for consistency
        return v.rstrip("/")

    @model_validator(mode="after")
    def validate_source_location(self) -> ProjectConfig:
        """Validate source path - supports Volumes and cloud storage."""
        # Handle backward compatibility: source_bucket -> source_path
        if self.source_path is None and self.source_bucket is not None:
            self.source_path = self.source_bucket
        elif self.source_path is None and self.source_bucket is None:
            raise ValueError("Either 'source_path' or 'source_bucket' must be specified")

        path = self.source_path
        assert path is not None  # Guaranteed by check above
        valid_prefixes = (
            "/Volumes/",  # Unity Catalog Volumes (preferred, cloud-agnostic)
            "gs://",  # Google Cloud Storage
            "s3://",  # Amazon S3
            "s3a://",  # Amazon S3 (Hadoop)
            "abfss://",  # Azure Data Lake Storage Gen2
            "wasbs://",  # Azure Blob Storage
        )

        if not any(path.startswith(prefix) for prefix in valid_prefixes):
            raise ValueError(
                f"source_path must be a Volume path (/Volumes/...) or cloud storage path "
                f"(gs://, s3://, abfss://, wasbs://), got '{path}'"
            )

        # Normalize: remove trailing slash
        self.source_path = path.rstrip("/")
        # Also update source_bucket for backward compatibility
        self.source_bucket = self.source_path
        return self

    model_config = {"populate_by_name": True}


class AlieConfig(BaseModel):
    """Root configuration for ALIE."""

    project: ProjectConfig
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    tables: list[TableConfig]

    @field_validator("tables")
    @classmethod
    def validate_tables(cls, v: list[TableConfig]) -> list[TableConfig]:
        if not v:
            raise ValueError("At least one table must be defined")

        # Check for duplicate table names
        names = [t.name for t in v]
        duplicates = [name for name in names if names.count(name) > 1]
        if duplicates:
            raise ValueError(f"Duplicate table name(s): {', '.join(set(duplicates))}")

        return v

    def get_table(self, name: str) -> TableConfig | None:
        """Get table configuration by name."""
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def resolve_table_config(self, table: TableConfig) -> TableConfig:
        """Resolve table configuration with defaults applied."""
        # Create a copy with defaults applied
        data = table.model_dump()

        # Apply format default only if not explicitly specified
        if data.get("format") is None:
            data["format"] = self.defaults.format

        # Apply soft_delete default if not specified
        if data.get("soft_delete") is None:
            data["soft_delete"] = self.defaults.soft_delete.model_dump()

        return TableConfig(**data)

    def validate_files(self, base_path: Path) -> list[str]:
        """Validate that referenced files exist."""
        errors: list[str] = []

        for table in self.tables:
            if table.transform and table.transform.python_file:
                transform_path = base_path / table.transform.python_file
                if not transform_path.exists():
                    errors.append(
                        f"Transform file not found for table '{table.name}': "
                        f"{table.transform.python_file}"
                    )

        return errors


class GeneratedFile(BaseModel):
    """Represents a file to be generated."""

    path: str
    content: str
    is_new: bool = True


class GenerationResult(BaseModel):
    """Result of code generation."""

    files: list[GeneratedFile] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def success(self) -> bool:
        return len(self.errors) == 0

    def add_file(self, path: str, content: str, is_new: bool = True) -> None:
        self.files.append(GeneratedFile(path=path, content=content, is_new=is_new))

    def add_error(self, error: str) -> None:
        self.errors.append(error)

    def add_warning(self, warning: str) -> None:
        self.warnings.append(warning)


# =============================================================================
# State Tracking Models (for smart regeneration and diff preview)
# =============================================================================


class TableFingerprint(BaseModel):
    """Fingerprint of a resolved table configuration.

    Used to detect when a table's configuration has changed and needs regeneration.
    The fingerprint includes the config hash and the ALIE version that generated it.
    """

    table_name: str
    config_hash: str  # SHA256 of resolved TableConfig JSON
    template_version: str  # ALIE version used to generate


class FileState(BaseModel):
    """State of a generated file.

    Tracks the content hash and metadata for a generated file,
    allowing detection of changes between generations.
    """

    path: str
    content_hash: str  # SHA256 of file content
    source_tables: list[str]  # Tables that contributed to this file
    generated_at: datetime


class GenerationState(BaseModel):
    """Complete state of a generation run.

    Persisted to .alie/state.json to enable smart regeneration
    and change detection between runs.
    """

    version: str  # ALIE version
    generated_at: datetime
    config_hash: str  # SHA256 of entire alie.yml content
    table_fingerprints: dict[str, TableFingerprint]  # table_name -> fingerprint
    files: dict[str, FileState]  # path -> FileState


class FileChangeType(str, Enum):
    """Type of change detected for a file."""

    ADDED = "added"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"
    DELETED = "deleted"  # File exists on disk but not in current generation


class FileChange(BaseModel):
    """Represents a change between generated and existing file.

    Used by the diff module to display changes to the user.
    """

    path: str
    change_type: FileChangeType
    old_content: str | None = None  # Content on disk (None if new file)
    new_content: str | None = None  # Generated content (None if deleted)
    source_tables: list[str] = Field(default_factory=list)
