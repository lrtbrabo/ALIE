"""Tests for ALIE configuration loading."""

from pathlib import Path
from textwrap import dedent

import pytest

from alie.config import ConfigError, load_config, load_yaml, validate_config


@pytest.fixture
def valid_config_content() -> str:
    """Return valid ALIE configuration YAML."""
    return dedent("""
        project:
          name: test_project
          catalog: my_catalog
          schema: ingestion
          source_bucket: gs://my-bucket/data/

        defaults:
          format: json
          scd_type: 1
          soft_delete:
            enabled: true
            column: is_deleted
            timestamp_column: deleted_at
          autoloader:
            infer_column_types: true
            rescued_data_column: _rescued_data
            schema_evolution_mode: addNewColumns

        tables:
          - name: customers
            source_path: customers/
            primary_key: customer_id
            sequence_by: updated_at
            operation_column: operation
    """)


@pytest.fixture
def config_with_validation() -> str:
    """Return configuration with validation rules."""
    return dedent("""
        project:
          name: test_project
          catalog: my_catalog
          schema: ingestion
          source_bucket: gs://my-bucket/data/

        tables:
          - name: orders
            source_path: orders/
            primary_key: order_id
            sequence_by: order_timestamp
            operation_column: operation
            validation:
              rules:
                - name: valid_amount
                  condition: "amount > 0"
                - name: valid_status
                  condition: "status IN ('pending', 'completed')"
              on_failure: quarantine
    """)


class TestLoadYaml:
    """Tests for YAML loading."""

    def test_load_valid_yaml(self, tmp_path: Path, valid_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(valid_config_content)

        data = load_yaml(config_file)
        assert "project" in data
        assert data["project"]["name"] == "test_project"

    def test_load_nonexistent_file(self, tmp_path: Path):
        with pytest.raises(ConfigError) as exc_info:
            load_yaml(tmp_path / "nonexistent.yml")
        assert "not found" in str(exc_info.value)

    def test_load_invalid_yaml(self, tmp_path: Path):
        config_file = tmp_path / "invalid.yml"
        config_file.write_text("invalid: yaml: content:")

        with pytest.raises(ConfigError) as exc_info:
            load_yaml(config_file)
        assert "Invalid YAML" in str(exc_info.value)


class TestLoadConfig:
    """Tests for configuration loading."""

    def test_load_valid_config(self, tmp_path: Path, valid_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(valid_config_content)

        config = load_config(config_file)
        assert config.project.name == "test_project"
        assert len(config.tables) == 1
        assert config.tables[0].name == "customers"

    def test_load_config_with_validation(self, tmp_path: Path, config_with_validation: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_with_validation)

        config = load_config(config_file)
        assert config.tables[0].has_validation is True
        assert len(config.tables[0].validation.rules) == 2

    def test_load_config_missing_required_field(self, tmp_path: Path):
        config_content = dedent("""
            project:
              name: test
              catalog: my_catalog
              # Missing schema
              source_bucket: gs://bucket/

            tables:
              - name: table1
                source_path: data/
                primary_key: id
                sequence_by: ts
        """)
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError) as exc_info:
            load_config(config_file)
        assert "schema" in str(exc_info.value).lower() or len(exc_info.value.errors) > 0


class TestValidateConfig:
    """Tests for configuration validation."""

    def test_validate_valid_config(self, tmp_path: Path, valid_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(valid_config_content)

        is_valid, errors = validate_config(config_file)
        assert is_valid is True
        assert len(errors) == 0

    def test_validate_invalid_config(self, tmp_path: Path):
        config_content = dedent("""
            project:
              name: test
              catalog: my_catalog
              schema: schema
              source_bucket: http://invalid-protocol/  # Invalid protocol

            tables:
              - name: table1
                source_path: data/
                primary_key: id
                sequence_by: ts
        """)
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_content)

        is_valid, errors = validate_config(config_file)
        assert is_valid is False
        assert len(errors) > 0

    def test_validate_missing_python_transform(self, tmp_path: Path):
        config_content = dedent("""
            project:
              name: test
              catalog: my_catalog
              schema: schema
              source_bucket: gs://bucket/

            tables:
              - name: table1
                source_path: data/
                primary_key: id
                sequence_by: ts
                operation_column: op
                transform:
                  python_file: transforms/nonexistent.py
        """)
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_content)

        is_valid, errors = validate_config(config_file)
        assert is_valid is False
        assert any("not found" in e.lower() for e in errors)
