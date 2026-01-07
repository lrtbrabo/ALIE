"""Tests for ALIE configuration models."""

import pytest
from pydantic import ValidationError

from alie.models import (
    AlieConfig,
    AutoloaderConfig,
    DefaultsConfig,
    ProjectConfig,
    SoftDeleteConfig,
    TableConfig,
    TransformConfig,
    ValidationConfig,
    ValidationRule,
    is_valid_spark_type,
    is_valid_sql_identifier,
)


class TestValidators:
    """Tests for validation helper functions."""

    def test_valid_sql_identifiers(self):
        assert is_valid_sql_identifier("customer_id") is True
        assert is_valid_sql_identifier("Customer_ID") is True
        assert is_valid_sql_identifier("_private") is True
        assert is_valid_sql_identifier("col1") is True

    def test_invalid_sql_identifiers(self):
        assert is_valid_sql_identifier("1column") is False
        assert is_valid_sql_identifier("column-name") is False
        assert is_valid_sql_identifier("column name") is False
        assert is_valid_sql_identifier("") is False

    def test_valid_spark_types(self):
        assert is_valid_spark_type("STRING") is True
        assert is_valid_spark_type("INT") is True
        assert is_valid_spark_type("LONG") is True
        assert is_valid_spark_type("DECIMAL(10,2)") is True
        assert is_valid_spark_type("ARRAY<STRING>") is True
        assert is_valid_spark_type("MAP<STRING, INT>") is True

    def test_invalid_spark_types(self):
        assert is_valid_spark_type("VARCHAR") is False
        assert is_valid_spark_type("CUSTOM") is False


class TestSoftDeleteConfig:
    """Tests for SoftDeleteConfig model."""

    def test_default_values(self):
        config = SoftDeleteConfig()
        assert config.enabled is True
        assert config.column == "is_deleted"
        assert config.timestamp_column == "deleted_at"

    def test_custom_values(self):
        config = SoftDeleteConfig(
            enabled=False,
            column="deleted",
            timestamp_column="deleted_timestamp",
        )
        assert config.enabled is False
        assert config.column == "deleted"
        assert config.timestamp_column == "deleted_timestamp"

    def test_invalid_column_name(self):
        with pytest.raises(ValidationError):
            SoftDeleteConfig(column="invalid-name")


class TestAutoloaderConfig:
    """Tests for AutoloaderConfig model."""

    def test_default_values(self):
        config = AutoloaderConfig()
        assert config.infer_column_types is True
        assert config.rescued_data_column == "_rescued_data"
        assert config.schema_evolution_mode == "addNewColumns"

    def test_valid_schema_evolution_modes(self):
        for mode in ["addNewColumns", "rescue", "failOnNewColumns", "none"]:
            config = AutoloaderConfig(schema_evolution_mode=mode)
            assert config.schema_evolution_mode == mode

    def test_invalid_schema_evolution_mode(self):
        with pytest.raises(ValidationError):
            AutoloaderConfig(schema_evolution_mode="invalid")


class TestTableConfig:
    """Tests for TableConfig model."""

    def test_minimal_config(self):
        config = TableConfig(
            name="customers",
            source_path="customers/",
            primary_key="customer_id",
            sequence_by="updated_at",
        )
        assert config.name == "customers"
        assert config.format == "json"
        assert config.operation_column == "operation"

    def test_primary_key_as_list(self):
        config = TableConfig(
            name="orders",
            source_path="orders/",
            primary_key=["order_id", "line_id"],
            sequence_by="updated_at",
        )
        assert config.primary_key_list == ["order_id", "line_id"]

    def test_primary_key_as_string(self):
        config = TableConfig(
            name="orders",
            source_path="orders/",
            primary_key="order_id",
            sequence_by="updated_at",
        )
        assert config.primary_key_list == ["order_id"]

    def test_invalid_table_name(self):
        with pytest.raises(ValidationError):
            TableConfig(
                name="invalid-name",
                source_path="data/",
                primary_key="id",
                sequence_by="ts",
            )

    def test_invalid_format(self):
        with pytest.raises(ValidationError):
            TableConfig(
                name="data",
                source_path="data/",
                primary_key="id",
                sequence_by="ts",
                format="invalid",
            )

    def test_valid_formats(self):
        for fmt in ["json", "csv", "parquet", "avro"]:
            config = TableConfig(
                name="data",
                source_path="data/",
                primary_key="id",
                sequence_by="ts",
                format=fmt,
            )
            assert config.format == fmt

    def test_schema_hints(self):
        config = TableConfig(
            name="data",
            source_path="data/",
            primary_key="id",
            sequence_by="ts",
            schema_hints={"id": "STRING", "amount": "DECIMAL(10,2)"},
        )
        assert config.schema_hints == {"id": "STRING", "amount": "DECIMAL(10,2)"}

    def test_invalid_schema_hints_type(self):
        with pytest.raises(ValidationError):
            TableConfig(
                name="data",
                source_path="data/",
                primary_key="id",
                sequence_by="ts",
                schema_hints={"id": "INVALID_TYPE"},
            )

    def test_has_validation(self):
        config_without = TableConfig(
            name="data",
            source_path="data/",
            primary_key="id",
            sequence_by="ts",
        )
        assert config_without.has_validation is False

        config_with = TableConfig(
            name="data",
            source_path="data/",
            primary_key="id",
            sequence_by="ts",
            validation=ValidationConfig(
                rules=[ValidationRule(name="valid_id", condition="id IS NOT NULL")]
            ),
        )
        assert config_with.has_validation is True


class TestTransformConfig:
    """Tests for TransformConfig model."""

    def test_expressions_only(self):
        config = TransformConfig(
            expressions={"full_name": "CONCAT(first, last)"}
        )
        assert config.expressions is not None
        assert config.python_file is None

    def test_python_file_only(self):
        config = TransformConfig(python_file="transforms/custom.py")
        assert config.python_file is not None
        assert config.expressions is None

    def test_both_raises_error(self):
        with pytest.raises(ValidationError):
            TransformConfig(
                expressions={"col": "expr"},
                python_file="transforms/custom.py",
            )

    def test_neither_raises_error(self):
        with pytest.raises(ValidationError):
            TransformConfig()


class TestProjectConfig:
    """Tests for ProjectConfig model."""

    def test_valid_config(self):
        config = ProjectConfig(
            name="my_project",
            catalog="my_catalog",
            schema="ingestion",
            source_bucket="gs://my-bucket/data/",
        )
        assert config.name == "my_project"
        assert config.source_bucket == "gs://my-bucket/data"  # trailing slash stripped

    def test_invalid_source_bucket(self):
        with pytest.raises(ValidationError):
            ProjectConfig(
                name="project",
                catalog="catalog",
                schema="schema",
                source_bucket="s3://bucket/",  # Not GCS
            )


class TestAlieConfig:
    """Tests for AlieConfig root model."""

    def test_minimal_config(self):
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="catalog",
                schema="schema",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="table1",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                )
            ],
        )
        assert config.project.name == "test"
        assert len(config.tables) == 1

    def test_empty_tables_raises_error(self):
        with pytest.raises(ValidationError):
            AlieConfig(
                project=ProjectConfig(
                    name="test",
                    catalog="catalog",
                    schema="schema",
                    source_bucket="gs://bucket/",
                ),
                tables=[],
            )

    def test_duplicate_table_names_raises_error(self):
        with pytest.raises(ValidationError):
            AlieConfig(
                project=ProjectConfig(
                    name="test",
                    catalog="catalog",
                    schema="schema",
                    source_bucket="gs://bucket/",
                ),
                tables=[
                    TableConfig(
                        name="duplicate",
                        source_path="data1/",
                        primary_key="id",
                        sequence_by="ts",
                    ),
                    TableConfig(
                        name="duplicate",
                        source_path="data2/",
                        primary_key="id",
                        sequence_by="ts",
                    ),
                ],
            )

    def test_get_table(self):
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="catalog",
                schema="schema",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="customers",
                    source_path="customers/",
                    primary_key="id",
                    sequence_by="ts",
                ),
                TableConfig(
                    name="orders",
                    source_path="orders/",
                    primary_key="id",
                    sequence_by="ts",
                ),
            ],
        )
        assert config.get_table("customers") is not None
        assert config.get_table("customers").name == "customers"
        assert config.get_table("nonexistent") is None
