"""Tests for ALIE code generation."""

from pathlib import Path
from textwrap import dedent

import pytest

from alie.config import load_config
from alie.generator import Generator, generate_project, init_project


@pytest.fixture
def minimal_config_content() -> str:
    """Return minimal valid configuration."""
    return dedent("""
        project:
          name: test_project
          catalog: my_catalog
          schema: ingestion
          source_bucket: gs://my-bucket/data/

        tables:
          - name: customers
            source_path: customers/
            primary_key: customer_id
            sequence_by: updated_at
            operation_column: operation
    """)


@pytest.fixture
def config_with_features() -> str:
    """Return configuration with validation and transforms."""
    return dedent("""
        project:
          name: full_project
          catalog: my_catalog
          schema: ingestion
          source_bucket: gs://my-bucket/data/

        tables:
          - name: customers
            source_path: customers/
            primary_key: customer_id
            sequence_by: updated_at
            operation_column: operation
            validation:
              rules:
                - name: valid_id
                  condition: "customer_id IS NOT NULL"
                - name: valid_email
                  condition: "email LIKE '%@%'"
              on_failure: quarantine

          - name: orders
            source_path: orders/
            primary_key: order_id
            sequence_by: order_timestamp
            operation_column: op
            format: parquet
            transform:
              expressions:
                order_date: "CAST(order_timestamp AS DATE)"
                total_with_tax: "total * 1.1"
    """)


class TestGenerator:
    """Tests for Generator class."""

    def test_generate_minimal_project(self, tmp_path: Path, minimal_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        assert result.success is True
        assert len(result.errors) == 0

        # Check expected files are generated
        file_paths = [f.path for f in result.files]

        # Raw table
        assert "src/bronze/customers_raw.sql" in file_paths

        # Transactional table
        assert "src/serving/customers.sql" in file_paths

        # Bundle config
        assert "databricks.yml" in file_paths

        # Resources
        assert "resources/pipeline.yml" in file_paths
        assert "resources/job.yml" in file_paths

        # Workflows
        assert ".github/workflows/validate.yml" in file_paths
        assert ".github/workflows/deploy-dev.yml" in file_paths
        assert ".github/workflows/deploy-prod.yml" in file_paths

    def test_generate_with_validation(self, tmp_path: Path, config_with_features: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_with_features)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        assert result.success is True
        file_paths = [f.path for f in result.files]

        # Validation tables for customers
        assert "src/validation/customers_validated.sql" in file_paths
        assert "src/validation/customers_quarantine.sql" in file_paths

        # No validation for orders
        assert "src/validation/orders_validated.sql" not in file_paths

    def test_generate_raw_table_content(self, tmp_path: Path, minimal_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find raw table content
        raw_file = next(f for f in result.files if "customers_raw.sql" in f.path)
        content = raw_file.content

        # Check key elements
        assert "CREATE OR REFRESH STREAMING TABLE" in content
        assert (
            "customers_raw" in content
        )  # Table name without catalog/schema prefix (LSDP uses pipeline settings)
        assert "pipelines.reset.allowed" in content
        assert "read_files" in content
        assert "${source_bucket}/customers/" in content
        assert "processing_time" in content
        assert "source_file" in content

    def test_generate_transactional_table_content(
        self, tmp_path: Path, minimal_config_content: str
    ):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find transactional table content
        trans_file = next(f for f in result.files if f.path == "src/serving/customers.sql")
        content = trans_file.content

        # Check key elements
        assert "AUTO CDC INTO" in content
        assert "KEYS (customer_id)" in content
        assert "SEQUENCE BY updated_at" in content
        assert "is_deleted" in content  # Soft delete
        assert "deleted_at" in content
        assert "STORED AS SCD TYPE 1" in content
        # Should NOT have APPLY AS DELETE (soft delete pattern)
        assert "APPLY AS DELETE" not in content

    def test_generate_validated_table_content(self, tmp_path: Path, config_with_features: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_with_features)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find validated table content
        validated_file = next(f for f in result.files if "customers_validated.sql" in f.path)
        content = validated_file.content

        # Check validation elements
        assert "is_valid" in content
        assert "validation_errors" in content
        assert "ARRAY_COMPACT" in content
        assert "valid_id" in content
        assert "valid_email" in content

    def test_generate_raw_table_with_explicit_schema(self, tmp_path: Path):
        """Test that explicit schema generates correct SQL with no inference."""
        config_content = dedent("""
            project:
              name: test_project
              catalog: my_catalog
              schema: ingestion
              source_bucket: gs://my-bucket/data/

            tables:
              - name: transactions
                source_path: transactions/
                primary_key: transaction_id
                sequence_by: created_at
                operation_column: operation
                schema: "transaction_id STRING, amount DECIMAL(10,2), status STRING, created_at TIMESTAMP, operation STRING"
        """)
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_content)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find raw table content
        raw_file = next(f for f in result.files if "transactions_raw.sql" in f.path)
        content = raw_file.content

        # Check explicit schema is used
        assert (
            'schema => "transaction_id STRING, amount DECIMAL(10,2), status STRING, created_at TIMESTAMP, operation STRING"'
            in content
        )
        assert 'inferColumnTypes => "false"' in content
        # Should NOT have schemaHints when explicit schema is used
        assert "schemaHints" not in content

    def test_generate_raw_table_with_inference(self, tmp_path: Path, minimal_config_content: str):
        """Test that inference mode generates correct SQL with inferColumnTypes."""
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find raw table content
        raw_file = next(f for f in result.files if "customers_raw.sql" in f.path)
        content = raw_file.content

        # Check inference mode is used
        assert 'inferColumnTypes => "true"' in content
        # Should NOT have explicit schema
        assert "schema =>" not in content


class TestGenerateProject:
    """Tests for generate_project function."""

    def test_generate_project_dry_run(self, tmp_path: Path, minimal_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        result = generate_project(config, tmp_path, dry_run=True)

        assert result.success is True
        assert len(result.files) > 0

        # Files should not be written
        assert not (tmp_path / "databricks.yml").exists()
        assert not (tmp_path / "src" / "bronze").exists()

    def test_generate_project_writes_files(self, tmp_path: Path, minimal_config_content: str):
        config_file = tmp_path / "alie.yml"
        config_file.write_text(minimal_config_content)

        config = load_config(config_file)
        result = generate_project(config, tmp_path, dry_run=False)

        assert result.success is True

        # Files should be written
        assert (tmp_path / "databricks.yml").exists()
        assert (tmp_path / "src" / "bronze" / "customers_raw.sql").exists()
        assert (tmp_path / "src" / "serving" / "customers.sql").exists()
        assert (tmp_path / "resources" / "pipeline.yml").exists()
        assert (tmp_path / ".github" / "workflows" / "validate.yml").exists()


class TestInitProject:
    """Tests for init_project function."""

    def test_init_creates_alie_yml(self, tmp_path: Path):
        result = init_project("my_project", tmp_path)

        assert result.success is True
        assert (tmp_path / "alie.yml").exists()

        content = (tmp_path / "alie.yml").read_text()
        assert "my_project" in content
        assert "project:" in content
        assert "tables:" in content

    def test_init_creates_transforms_directory(self, tmp_path: Path):
        init_project("test", tmp_path)

        assert (tmp_path / "transforms").is_dir()
        assert (tmp_path / "transforms" / "__init__.py").exists()

    def test_init_warns_if_exists(self, tmp_path: Path):
        # Create existing file
        (tmp_path / "alie.yml").write_text("existing content")

        result = init_project("test", tmp_path)

        assert len(result.warnings) > 0
        assert "exists" in result.warnings[0].lower()
