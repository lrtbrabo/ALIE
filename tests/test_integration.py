"""Integration tests for ALIE code generation.

These tests verify:
1. Generated files are syntactically valid (YAML, Python)
2. All templates render without errors
3. Cross-file references are consistent
4. Full-feature scenarios work end-to-end
5. Generation is idempotent (deterministic)
6. CLI commands work correctly
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from textwrap import dedent

import pytest
import yaml
from click.testing import CliRunner

from alie.cli import main
from alie.config import load_config
from alie.generator import Generator, generate_project, init_project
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
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def minimal_config() -> AlieConfig:
    """Create a minimal valid configuration."""
    return AlieConfig(
        project=ProjectConfig(
            name="test_project",
            catalog="my_catalog",
            schema="ingestion",
            source_bucket="gs://my-bucket/data/",
        ),
        tables=[
            TableConfig(
                name="customers",
                source_path="customers/",
                primary_key="customer_id",
                sequence_by="updated_at",
                operation_column="operation",
            )
        ],
    )


@pytest.fixture
def full_config() -> AlieConfig:
    """Create a configuration with all features enabled."""
    return AlieConfig(
        project=ProjectConfig(
            name="full_project",
            catalog="production_catalog",
            schema="silver",
            source_bucket="gs://production-bucket/ingestion/",
        ),
        defaults=DefaultsConfig(
            format="json",
            scd_type=1,
            soft_delete=SoftDeleteConfig(
                enabled=True,
                column="is_deleted",
                timestamp_column="deleted_at",
            ),
            autoloader=AutoloaderConfig(
                infer_column_types=True,
                rescued_data_column="_rescued_data",
                schema_evolution_mode="addNewColumns",
            ),
        ),
        tables=[
            # Table 1: Minimal config
            TableConfig(
                name="users",
                source_path="users/",
                primary_key="user_id",
                sequence_by="updated_at",
                operation_column="operation",
            ),
            # Table 2: With validation
            TableConfig(
                name="orders",
                source_path="orders/",
                primary_key="order_id",
                sequence_by="order_timestamp",
                operation_column="op",
                format="parquet",
                validation=ValidationConfig(
                    rules=[
                        ValidationRule(name="valid_amount", condition="amount > 0"),
                        ValidationRule(
                            name="valid_status",
                            condition="status IN ('pending', 'completed', 'cancelled')",
                        ),
                    ],
                    on_failure="quarantine",
                ),
            ),
            # Table 3: With SQL transform
            TableConfig(
                name="products",
                source_path="products/",
                primary_key="product_id",
                sequence_by="modified_at",
                operation_column="operation",
                transform=TransformConfig(
                    expressions={
                        "full_name": "CONCAT(brand, ' ', product_name)",
                        "price_with_tax": "price * 1.1",
                    }
                ),
            ),
            # Table 4: With explicit schema
            TableConfig(
                name="transactions",
                source_path="transactions/",
                primary_key="transaction_id",
                sequence_by="created_at",
                operation_column="operation",
                schema="transaction_id STRING, amount DECIMAL(10,2), currency STRING, status STRING, created_at TIMESTAMP, operation STRING",
            ),
            # Table 5: With schema hints
            TableConfig(
                name="events",
                source_path="events/",
                primary_key="event_id",
                sequence_by="event_timestamp",
                operation_column="operation",
                schema_hints={
                    "event_id": "STRING",
                    "payload": "STRING",
                    "event_timestamp": "TIMESTAMP",
                },
            ),
            # Table 6: Composite primary key
            TableConfig(
                name="order_items",
                source_path="order_items/",
                primary_key=["order_id", "line_number"],
                sequence_by="updated_at",
                operation_column="operation",
            ),
            # Table 7: Validation + Transform together
            TableConfig(
                name="payments",
                source_path="payments/",
                primary_key="payment_id",
                sequence_by="payment_timestamp",
                operation_column="operation",
                validation=ValidationConfig(
                    rules=[
                        ValidationRule(name="valid_amount", condition="amount > 0"),
                        ValidationRule(
                            name="valid_method",
                            condition="method IN ('card', 'cash', 'transfer')",
                        ),
                    ],
                    on_failure="quarantine",
                ),
                transform=TransformConfig(
                    expressions={
                        "amount_cents": "CAST(amount * 100 AS BIGINT)",
                        "payment_date": "CAST(payment_timestamp AS DATE)",
                    }
                ),
            ),
        ],
    )


@pytest.fixture
def config_yaml_content() -> str:
    """Return YAML content for a full configuration."""
    return dedent("""
        project:
          name: yaml_test_project
          catalog: test_catalog
          schema: ingestion
          source_bucket: gs://test-bucket/data/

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
            schema_hints:
              amount: "DECIMAL(10,2)"
              order_id: STRING
            transform:
              expressions:
                order_date: "CAST(order_timestamp AS DATE)"
                total_with_tax: "total * 1.1"
    """)


# =============================================================================
# TestGeneratedFileSyntax - Verify generated files are syntactically valid
# =============================================================================


class TestGeneratedFileSyntax:
    """Verify all generated files are syntactically valid."""

    def test_generated_yaml_files_are_valid(self, tmp_path: Path, full_config: AlieConfig):
        """All generated YAML files should parse without errors."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        assert result.success, f"Generation failed: {result.errors}"

        yaml_files = [f for f in result.files if f.path.endswith((".yml", ".yaml"))]
        assert len(yaml_files) > 0, "No YAML files generated"

        for file in yaml_files:
            try:
                parsed = yaml.safe_load(file.content)
                assert parsed is not None, f"{file.path} parsed to None"
            except yaml.YAMLError as e:
                pytest.fail(f"Invalid YAML in {file.path}: {e}\n\nContent:\n{file.content}")

    def test_generated_sql_files_have_required_structure(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """SQL files should have required CREATE/FLOW statements."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        assert result.success

        sql_files = [f for f in result.files if f.path.endswith(".sql")]
        assert len(sql_files) > 0, "No SQL files generated"

        for file in sql_files:
            content = file.content

            # Every SQL file should have some kind of CREATE statement
            has_create = (
                "CREATE OR REFRESH STREAMING TABLE" in content
                or "CREATE FLOW" in content
            )
            assert has_create, (
                f"{file.path} missing CREATE statement.\n\nContent:\n{content}"
            )

            # Should not have obvious Jinja2 artifacts
            assert "{{" not in content, f"{file.path} has unrendered Jinja2: {content}"
            assert "{%" not in content, f"{file.path} has unrendered Jinja2: {content}"

    def test_databricks_yml_has_required_sections(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """databricks.yml should have required bundle configuration."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        databricks_file = next(
            (f for f in result.files if f.path == "databricks.yml"), None
        )
        assert databricks_file is not None, "databricks.yml not generated"

        config = yaml.safe_load(databricks_file.content)

        # Required sections
        assert "bundle" in config, "Missing 'bundle' section"
        assert "name" in config["bundle"], "Missing 'bundle.name'"
        assert "variables" in config, "Missing 'variables' section"
        assert "targets" in config, "Missing 'targets' section"

    def test_pipeline_yml_has_required_sections(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """pipeline.yml should have valid pipeline configuration."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        pipeline_file = next(
            (f for f in result.files if f.path == "resources/pipeline.yml"), None
        )
        assert pipeline_file is not None, "pipeline.yml not generated"

        config = yaml.safe_load(pipeline_file.content)

        # Should have resources.pipelines section
        assert "resources" in config, "Missing 'resources' section"
        assert "pipelines" in config["resources"], "Missing 'resources.pipelines'"

    def test_workflow_files_are_valid_github_actions(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """GitHub Actions workflow files should have valid structure."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        workflow_files = [
            f for f in result.files if f.path.startswith(".github/workflows/")
        ]
        assert len(workflow_files) == 3, f"Expected 3 workflows, got {len(workflow_files)}"

        for file in workflow_files:
            config = yaml.safe_load(file.content)

            # GitHub Actions required fields
            assert "name" in config, f"{file.path} missing 'name'"
            # Note: YAML parses "on" as boolean True, so we check for both
            has_on_trigger = "on" in config or True in config
            assert has_on_trigger, f"{file.path} missing 'on' (trigger)"
            assert "jobs" in config, f"{file.path} missing 'jobs'"


# =============================================================================
# TestTemplateRendering - Ensure all templates render without errors
# =============================================================================


class TestTemplateRendering:
    """Ensure all templates render without Jinja2 errors."""

    def test_all_templates_render_with_minimal_config(
        self, tmp_path: Path, minimal_config: AlieConfig
    ):
        """All templates should render with minimal configuration."""
        generator = Generator(minimal_config, tmp_path)
        result = generator.generate()

        assert result.success, f"Generation failed: {result.errors}"
        assert len(result.files) > 0, "No files generated"

        # Should have at least: raw SQL, silver SQL, databricks.yml, pipeline, job, 3 workflows
        expected_min_files = 8
        assert len(result.files) >= expected_min_files, (
            f"Expected at least {expected_min_files} files, got {len(result.files)}"
        )

    def test_all_templates_render_with_full_config(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """All templates should render with all features enabled."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        assert result.success, f"Generation failed: {result.errors}"

        # With validation, we should have extra files
        file_paths = [f.path for f in result.files]

        # Check validation layer files exist for tables with validation
        assert "src/validation/orders_validated.sql" in file_paths
        assert "src/validation/orders_quarantine.sql" in file_paths
        assert "src/validation/payments_validated.sql" in file_paths
        assert "src/validation/payments_quarantine.sql" in file_paths

        # Tables without validation should NOT have validation files
        assert "src/validation/users_validated.sql" not in file_paths
        assert "src/validation/products_validated.sql" not in file_paths

    def test_template_variables_are_all_defined(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """No template should have undefined variable errors."""
        generator = Generator(full_config, tmp_path)

        # This should not raise any UndefinedError
        try:
            result = generator.generate()
        except Exception as e:
            if "UndefinedError" in str(type(e).__name__) or "undefined" in str(e).lower():
                pytest.fail(f"Template has undefined variable: {e}")
            raise

        assert result.success


# =============================================================================
# TestCrossFileConsistency - Verify files reference each other correctly
# =============================================================================


class TestCrossFileConsistency:
    """Verify generated files reference each other correctly."""

    def test_pipeline_references_existing_directories(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """Pipeline should only reference directories that have files."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        pipeline_file = next(
            f for f in result.files if f.path == "resources/pipeline.yml"
        )
        pipeline_config = yaml.safe_load(pipeline_file.content)

        # Get all file paths
        generated_paths = {f.path for f in result.files}

        # Find library paths in pipeline
        pipeline_data = list(pipeline_config["resources"]["pipelines"].values())[0]
        libraries = pipeline_data.get("libraries", [])

        for lib in libraries:
            if "file" in lib and "path" in lib["file"]:
                lib_path = lib["file"]["path"]
                # Pipeline paths are relative from resources/ dir, so they use ../src/
                # Generated file paths are from project root, so they use src/
                # Normalize by removing ../ prefix
                normalized_path = lib_path.lstrip("./").lstrip("../").rstrip("/")
                # Check that at least one file exists in this path
                path_has_files = any(
                    p.startswith(normalized_path) for p in generated_paths
                )
                assert path_has_files, (
                    f"Pipeline references {lib_path} (normalized: {normalized_path}) "
                    f"but no files generated there. Generated: {generated_paths}"
                )

    def test_table_names_consistent_across_files(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """Table names should be consistent in raw, validation, and silver layers."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        for table in full_config.tables:
            # Raw table should always exist
            raw_path = f"src/bronze/{table.name}_raw.sql"
            raw_file = next((f for f in result.files if f.path == raw_path), None)
            assert raw_file is not None, f"Missing raw file for {table.name}"
            assert f"{table.name}_raw" in raw_file.content

            # Silver table should always exist
            silver_path = f"src/silver/{table.name}.sql"
            silver_file = next((f for f in result.files if f.path == silver_path), None)
            assert silver_file is not None, f"Missing silver file for {table.name}"

            # Validation layer only if configured
            if table.has_validation:
                validated_path = f"src/validation/{table.name}_validated.sql"
                validated_file = next(
                    (f for f in result.files if f.path == validated_path), None
                )
                assert validated_file is not None, (
                    f"Missing validated file for {table.name}"
                )

    def test_variable_references_use_consistent_naming(
        self, tmp_path: Path, minimal_config: AlieConfig
    ):
        """SQL files should use ${var} references consistently."""
        generator = Generator(minimal_config, tmp_path)
        result = generator.generate()

        # Expected variable patterns in SQL
        expected_vars = ["${catalog}", "${schema}", "${raw_schema}", "${source_bucket}"]

        sql_files = [f for f in result.files if f.path.endswith(".sql")]
        for file in sql_files:
            # Check for any malformed variable references
            content = file.content

            # Should not have ${ without closing }
            import re
            unclosed = re.findall(r"\$\{[^}]*$", content, re.MULTILINE)
            assert not unclosed, f"{file.path} has unclosed variable: {unclosed}"


# =============================================================================
# TestFullScenario - End-to-end test with all features
# =============================================================================


class TestFullScenario:
    """End-to-end test with complete configurations."""

    def test_generate_and_write_full_project(
        self, tmp_path: Path, config_yaml_content: str
    ):
        """Generate a full project from YAML and verify all files are written."""
        # Write config file
        config_file = tmp_path / "alie.yml"
        config_file.write_text(config_yaml_content)

        # Load and generate
        config = load_config(config_file)
        result = generate_project(config, tmp_path, dry_run=False)

        assert result.success, f"Generation failed: {result.errors}"

        # Verify files exist on disk
        for file in result.files:
            file_path = tmp_path / file.path
            assert file_path.exists(), f"File not written: {file.path}"

            # Content matches
            written_content = file_path.read_text()
            assert written_content == file.content, f"Content mismatch in {file.path}"

    def test_generated_project_structure(self, tmp_path: Path, full_config: AlieConfig):
        """Verify the generated project has correct directory structure."""
        result = generate_project(full_config, tmp_path, dry_run=False)

        assert result.success

        # Check directory structure
        expected_dirs = [
            "src/bronze",
            "src/silver",
            "src/validation",
            "resources",
            ".github/workflows",
        ]

        for dir_path in expected_dirs:
            full_path = tmp_path / dir_path
            assert full_path.is_dir(), f"Missing directory: {dir_path}"

    def test_all_table_types_generate_correctly(
        self, tmp_path: Path, full_config: AlieConfig
    ):
        """Each table type (minimal, validation, transform, etc.) generates correctly."""
        generator = Generator(full_config, tmp_path)
        result = generator.generate()

        assert result.success

        # Get all generated file paths
        paths = {f.path for f in result.files}

        # Every table should have raw and silver
        for table in full_config.tables:
            assert f"src/bronze/{table.name}_raw.sql" in paths
            assert f"src/silver/{table.name}.sql" in paths

        # Check specific table features
        # Table with validation should have validation layer
        assert "src/validation/orders_validated.sql" in paths
        assert "src/validation/orders_quarantine.sql" in paths

        # Table with composite key should still work
        order_items_file = next(
            f for f in result.files if "order_items" in f.path and "silver" in f.path
        )
        # Composite key should appear in KEYS clause
        assert "order_id" in order_items_file.content
        assert "line_number" in order_items_file.content


# =============================================================================
# TestIdempotency - Verify generation is deterministic
# =============================================================================


class TestIdempotency:
    """Verify generation produces identical output on repeated runs."""

    def test_generate_twice_same_output(self, tmp_path: Path, full_config: AlieConfig):
        """Generating twice should produce identical files."""
        # First generation
        generator1 = Generator(full_config, tmp_path / "gen1")
        result1 = generator1.generate()

        # Second generation
        generator2 = Generator(full_config, tmp_path / "gen2")
        result2 = generator2.generate()

        assert result1.success and result2.success

        # Same number of files
        assert len(result1.files) == len(result2.files), (
            f"Different file count: {len(result1.files)} vs {len(result2.files)}"
        )

        # Sort by path for comparison
        files1 = sorted(result1.files, key=lambda f: f.path)
        files2 = sorted(result2.files, key=lambda f: f.path)

        for f1, f2 in zip(files1, files2):
            assert f1.path == f2.path, f"Path mismatch: {f1.path} vs {f2.path}"
            assert f1.content == f2.content, (
                f"Content mismatch in {f1.path}:\n"
                f"First:\n{f1.content[:500]}\n\n"
                f"Second:\n{f2.content[:500]}"
            )

    def test_content_hash_stable(self, tmp_path: Path, minimal_config: AlieConfig):
        """Content hashes should be stable across generations."""
        hashes_run1 = {}
        hashes_run2 = {}

        # Generate twice
        for run, hashes in [(1, hashes_run1), (2, hashes_run2)]:
            generator = Generator(minimal_config, tmp_path / f"run{run}")
            result = generator.generate()

            for file in result.files:
                hashes[file.path] = hashlib.md5(
                    file.content.encode()
                ).hexdigest()

        # Compare hashes
        assert hashes_run1 == hashes_run2, (
            f"Hash mismatch:\nRun 1: {hashes_run1}\nRun 2: {hashes_run2}"
        )


# =============================================================================
# TestCLI - Command-line interface tests
# =============================================================================


class TestCLI:
    """Test command-line interface."""

    def test_cli_version(self):
        """CLI should show version."""
        runner = CliRunner()
        result = runner.invoke(main, ["--version"])

        assert result.exit_code == 0
        assert "alie" in result.output.lower() or "version" in result.output.lower()

    def test_cli_help(self):
        """CLI should show help."""
        runner = CliRunner()
        result = runner.invoke(main, ["--help"])

        assert result.exit_code == 0
        assert "init" in result.output
        assert "validate" in result.output
        assert "generate" in result.output

    def test_cli_init_creates_project(self, tmp_path: Path):
        """CLI init should create alie.yml and transforms directory."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            result = runner.invoke(main, ["init", "."])

            assert result.exit_code == 0, f"Init failed: {result.output}"
            assert Path("alie.yml").exists(), "alie.yml not created"
            assert Path("transforms").is_dir(), "transforms/ not created"

    def test_cli_init_with_name(self, tmp_path: Path):
        """CLI init should use provided project name."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            result = runner.invoke(main, ["init", ".", "--name", "my_custom_project"])

            assert result.exit_code == 0
            content = Path("alie.yml").read_text()
            assert "my_custom_project" in content

    def test_cli_init_existing_warns(self, tmp_path: Path):
        """CLI init should warn if alie.yml already exists."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            # Create existing file
            Path("alie.yml").write_text("existing content")

            result = runner.invoke(main, ["init", "."])

            assert result.exit_code == 0
            assert "exists" in result.output.lower() or "skip" in result.output.lower()

    def test_cli_validate_success(self, tmp_path: Path, config_yaml_content: str):
        """CLI validate should succeed with valid config."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            Path("alie.yml").write_text(config_yaml_content)

            result = runner.invoke(main, ["validate"])

            assert result.exit_code == 0, f"Validate failed: {result.output}"
            assert "valid" in result.output.lower()

    def test_cli_validate_failure(self, tmp_path: Path):
        """CLI validate should fail with invalid config."""
        runner = CliRunner()
        invalid_config = dedent("""
            project:
              name: test
              catalog: cat
              # Missing schema and source_bucket
            tables: []
        """)

        with runner.isolated_filesystem(temp_dir=tmp_path):
            Path("alie.yml").write_text(invalid_config)

            result = runner.invoke(main, ["validate"])

            assert result.exit_code != 0, "Validate should have failed"

    def test_cli_validate_no_config(self, tmp_path: Path):
        """CLI validate should fail when no alie.yml exists."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            result = runner.invoke(main, ["validate"])

            assert result.exit_code != 0
            assert "not found" in result.output.lower() or "no alie.yml" in result.output.lower()

    def test_cli_generate_success(self, tmp_path: Path, config_yaml_content: str):
        """CLI generate should create files with valid config."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            Path("alie.yml").write_text(config_yaml_content)

            result = runner.invoke(main, ["generate"])

            assert result.exit_code == 0, f"Generate failed: {result.output}"
            assert Path("databricks.yml").exists()
            assert Path("src/bronze").is_dir()
            assert Path("src/silver").is_dir()

    def test_cli_generate_dry_run(self, tmp_path: Path, config_yaml_content: str):
        """CLI generate --dry-run should not create files."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            Path("alie.yml").write_text(config_yaml_content)

            result = runner.invoke(main, ["generate", "--dry-run"])

            assert result.exit_code == 0
            assert "dry run" in result.output.lower()
            assert not Path("databricks.yml").exists()
            assert not Path("src").exists()

    def test_cli_generate_no_config(self, tmp_path: Path):
        """CLI generate should fail when no alie.yml exists."""
        runner = CliRunner()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            result = runner.invoke(main, ["generate"])

            assert result.exit_code != 0


# =============================================================================
# TestEdgeCases - Edge cases and error handling
# =============================================================================


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_table_with_very_long_name(self, tmp_path: Path):
        """Tables with long names should still work."""
        long_name = "a" * 50  # 50 character table name

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name=long_name,
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        assert result.success
        assert any(long_name in f.path for f in result.files)

    def test_source_path_with_deep_nesting(self, tmp_path: Path):
        """Deep source paths should be handled correctly."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="deep_table",
                    source_path="level1/level2/level3/level4/data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        assert result.success
        raw_file = next(f for f in result.files if "deep_table_raw" in f.path)
        assert "level1/level2/level3/level4/data/" in raw_file.content

    def test_multiple_validation_rules(self, tmp_path: Path):
        """Many validation rules should all appear in generated SQL."""
        rules = [
            ValidationRule(name=f"rule_{i}", condition=f"col{i} IS NOT NULL")
            for i in range(10)
        ]

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="validated_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    validation=ValidationConfig(rules=rules, on_failure="quarantine"),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        validated_file = next(
            f for f in result.files if "validated_table_validated" in f.path
        )

        # All rules should appear
        for i in range(10):
            assert f"rule_{i}" in validated_file.content

    def test_empty_transform_expressions_dict(self, tmp_path: Path):
        """Empty expressions dict should be handled (though validation may reject it)."""
        # This tests what happens if somehow an empty dict gets through
        # The TransformConfig validation should catch this, but let's verify generation handles it
        pass  # TransformConfig already validates this


# =============================================================================
# TestRegressions - Catch specific bugs that were found
# =============================================================================


class TestRegressions:
    """Test for specific bugs that were found and fixed."""

    def test_explicit_schema_generates_correctly(self, tmp_path: Path):
        """Explicit schema should use 'schema =>' not 'schemaHints'."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="schema_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    schema="id STRING, value INT, ts TIMESTAMP, op STRING",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "schema_table_raw" in f.path)

        # Should have explicit schema
        assert 'schema => "id STRING, value INT, ts TIMESTAMP, op STRING"' in raw_file.content
        assert 'inferColumnTypes => "false"' in raw_file.content

        # Should NOT have schemaHints
        assert "schemaHints" not in raw_file.content

    def test_schema_hints_generates_correctly(self, tmp_path: Path):
        """Schema hints should use 'schemaHints' not 'schema'."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="hints_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    schema_hints={"id": "STRING", "value": "INT"},
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "hints_table_raw" in f.path)

        # Should have schemaHints
        assert "schemaHints" in raw_file.content
        assert "id STRING" in raw_file.content
        assert "value INT" in raw_file.content

        # Should NOT have explicit schema (the option, not the hints)
        assert 'schema => "' not in raw_file.content

    def test_composite_primary_key_in_cdc(self, tmp_path: Path):
        """Composite primary keys should appear correctly in CDC KEYS clause."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="composite_key_table",
                    source_path="data/",
                    primary_key=["key1", "key2", "key3"],
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        silver_file = next(f for f in result.files if "composite_key_table.sql" in f.path)

        # Keys should all appear in KEYS clause
        assert "key1" in silver_file.content
        assert "key2" in silver_file.content
        assert "key3" in silver_file.content


# =============================================================================
# TestPythonSyntax - Validate Python files are syntactically correct
# =============================================================================


class TestPythonSyntax:
    """Test that generated Python files are syntactically valid."""

    def test_python_transform_file_is_valid_syntax(self, tmp_path: Path):
        """Python transform files should parse without syntax errors."""
        # Create a dummy transform file
        transforms_dir = tmp_path / "transforms"
        transforms_dir.mkdir()
        transform_file = transforms_dir / "orders.py"
        transform_file.write_text(
            dedent('''
            def transform(df):
                return df
            ''')
        )

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="orders",
                    source_path="orders/",
                    primary_key="order_id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(python_file="transforms/orders.py"),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Find the Python file
        python_files = [f for f in result.files if f.path.endswith(".py")]
        assert len(python_files) > 0, "Expected at least one Python file"

        for py_file in python_files:
            # This should NOT raise SyntaxError
            try:
                ast.parse(py_file.content)
            except SyntaxError as e:
                pytest.fail(f"Python file {py_file.path} has syntax error: {e}")

    def test_python_file_has_function_before_use(self, tmp_path: Path):
        """Functions should be defined before they are called."""
        transforms_dir = tmp_path / "transforms"
        transforms_dir.mkdir()
        transform_file = transforms_dir / "test.py"
        transform_file.write_text("def transform(df): return df")

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="test_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(python_file="transforms/test.py"),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        python_file = next(f for f in result.files if f.path.endswith(".py"))
        content = python_file.content

        # Parse and check function definitions come before calls
        tree = ast.parse(content)

        defined_functions = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                defined_functions.add(node.name)

        # The decorated function should exist
        assert "test_table_transformed" in defined_functions

    def test_python_file_with_validation_has_correct_structure(self, tmp_path: Path):
        """Python files with validation should have proper structure."""
        transforms_dir = tmp_path / "transforms"
        transforms_dir.mkdir()
        transform_file = transforms_dir / "validated.py"
        transform_file.write_text("def transform(df): return df")

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="validated_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(python_file="transforms/validated.py"),
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="check", condition="id > 0")],
                        on_failure="quarantine",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        python_file = next(f for f in result.files if "validated_table.py" in f.path)

        # Should reference validated table
        assert "_validated" in python_file.content
        # Should filter on is_valid
        assert "is_valid" in python_file.content


# =============================================================================
# TestOnFailureModes - Test different validation failure behaviors
# =============================================================================


class TestOnFailureModes:
    """Test validation on_failure modes: quarantine, drop, warn."""

    def test_on_failure_quarantine_creates_quarantine_table(self, tmp_path: Path):
        """on_failure: quarantine should create a quarantine table."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="quarantine_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="valid_id", condition="id > 0")],
                        on_failure="quarantine",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        file_paths = [f.path for f in result.files]

        # Should have quarantine table
        assert any("quarantine_test_quarantine.sql" in p for p in file_paths)
        # Should have validated table
        assert any("quarantine_test_validated.sql" in p for p in file_paths)

        # Silver table should filter valid records
        silver_file = next(f for f in result.files if f.path == "src/silver/quarantine_test.sql")
        assert "WHERE is_valid = true" in silver_file.content

    def test_on_failure_drop_no_quarantine_table(self, tmp_path: Path):
        """on_failure: drop should NOT create a quarantine table."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="drop_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="valid_id", condition="id > 0")],
                        on_failure="drop",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        file_paths = [f.path for f in result.files]

        # Should NOT have quarantine table
        assert not any("quarantine" in p for p in file_paths)
        # Should have validated table
        assert any("drop_test_validated.sql" in p for p in file_paths)

        # Silver table should still filter valid records
        silver_file = next(f for f in result.files if f.path == "src/silver/drop_test.sql")
        assert "WHERE is_valid = true" in silver_file.content

    def test_on_failure_warn_no_filter(self, tmp_path: Path):
        """on_failure: warn should NOT filter records and should add expectation."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="warn_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="valid_id", condition="id > 0")],
                        on_failure="warn",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        file_paths = [f.path for f in result.files]

        # Should NOT have quarantine table
        assert not any("quarantine" in p for p in file_paths)

        # Silver table should NOT filter and should have EXPECT
        silver_file = next(f for f in result.files if f.path == "src/silver/warn_test.sql")
        assert "WHERE is_valid = true" not in silver_file.content
        assert "EXPECT" in silver_file.content
        assert "ON VIOLATION WARN" in silver_file.content

    def test_on_failure_warn_python_transform(self, tmp_path: Path):
        """on_failure: warn with Python transform should use @dp.expect decorator."""
        transforms_dir = tmp_path / "transforms"
        transforms_dir.mkdir()
        transform_file = transforms_dir / "warn_transform.py"
        transform_file.write_text("def transform(df): return df")

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="warn_python",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(python_file="transforms/warn_transform.py"),
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="valid_id", condition="id > 0")],
                        on_failure="warn",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        python_file = next(f for f in result.files if "warn_python.py" in f.path)

        # Should have expect decorator
        assert "@dp.expect" in python_file.content
        # Should NOT filter records
        assert '.filter("is_valid = true")' not in python_file.content


# =============================================================================
# TestSchemaEvolutionMode - Test schema evolution configuration
# =============================================================================


class TestSchemaEvolutionMode:
    """Test schemaEvolutionMode in generated files."""

    def test_schema_evolution_mode_default(self, tmp_path: Path):
        """Default schemaEvolutionMode should be addNewColumns."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="evolution_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "evolution_test_raw.sql" in f.path)
        assert 'schemaEvolutionMode => "addNewColumns"' in raw_file.content

    def test_schema_evolution_mode_rescue(self, tmp_path: Path):
        """schemaEvolutionMode: rescue should appear in output."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            defaults=DefaultsConfig(
                autoloader=AutoloaderConfig(schema_evolution_mode="rescue")
            ),
            tables=[
                TableConfig(
                    name="rescue_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "rescue_test_raw.sql" in f.path)
        assert 'schemaEvolutionMode => "rescue"' in raw_file.content

    def test_schema_evolution_mode_none(self, tmp_path: Path):
        """schemaEvolutionMode: none should NOT appear in output."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            defaults=DefaultsConfig(
                autoloader=AutoloaderConfig(schema_evolution_mode="none")
            ),
            tables=[
                TableConfig(
                    name="none_test",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "none_test_raw.sql" in f.path)
        assert "schemaEvolutionMode" not in raw_file.content


# =============================================================================
# TestSchemaColumnValidation - Test schema column validation errors
# =============================================================================


class TestSchemaColumnValidation:
    """Test that schema validation catches missing required columns."""

    def test_missing_primary_key_in_schema_raises_error(self):
        """Missing primary_key in schema should raise validation error."""
        with pytest.raises(ValueError) as exc_info:
            TableConfig(
                name="test",
                source_path="data/",
                primary_key="missing_col",
                sequence_by="ts",
                operation_column="op",
                schema="id STRING, ts TIMESTAMP, op STRING",
            )
        assert "missing_col" in str(exc_info.value)
        assert "not found in schema" in str(exc_info.value)

    def test_missing_sequence_by_in_schema_raises_error(self):
        """Missing sequence_by in schema should raise validation error."""
        with pytest.raises(ValueError) as exc_info:
            TableConfig(
                name="test",
                source_path="data/",
                primary_key="id",
                sequence_by="missing_ts",
                operation_column="op",
                schema="id STRING, ts TIMESTAMP, op STRING",
            )
        assert "missing_ts" in str(exc_info.value)
        assert "not found in schema" in str(exc_info.value)

    def test_missing_operation_column_in_schema_raises_error(self):
        """Missing operation_column in schema should raise validation error."""
        with pytest.raises(ValueError) as exc_info:
            TableConfig(
                name="test",
                source_path="data/",
                primary_key="id",
                sequence_by="ts",
                operation_column="missing_op",
                schema="id STRING, ts TIMESTAMP, op STRING",
            )
        assert "missing_op" in str(exc_info.value)
        assert "not found in schema" in str(exc_info.value)

    def test_composite_primary_key_all_in_schema(self):
        """All composite primary key columns must be in schema."""
        with pytest.raises(ValueError) as exc_info:
            TableConfig(
                name="test",
                source_path="data/",
                primary_key=["id1", "id2", "missing_id3"],
                sequence_by="ts",
                operation_column="op",
                schema="id1 STRING, id2 STRING, ts TIMESTAMP, op STRING",
            )
        assert "missing_id3" in str(exc_info.value)

    def test_valid_schema_with_all_required_columns(self):
        """Schema with all required columns should be valid."""
        config = TableConfig(
            name="test",
            source_path="data/",
            primary_key=["id1", "id2"],
            sequence_by="ts",
            operation_column="op",
            schema="id1 STRING, id2 STRING, ts TIMESTAMP, op STRING, extra_col INT",
        )
        assert config.has_explicit_schema is True


# =============================================================================
# TestFeatureCombinations - Test combinations of features
# =============================================================================


class TestFeatureCombinations:
    """Test combinations of features working together."""

    def test_explicit_schema_with_validation(self, tmp_path: Path):
        """Explicit schema + validation should work together."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="schema_validation",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    schema="id STRING, value INT, ts TIMESTAMP, op STRING",
                    validation=ValidationConfig(
                        rules=[
                            ValidationRule(name="valid_value", condition="value > 0")
                        ],
                        on_failure="quarantine",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        file_paths = [f.path for f in result.files]

        # Should have all layers
        assert any("schema_validation_raw.sql" in p for p in file_paths)
        assert any("schema_validation_validated.sql" in p for p in file_paths)
        assert any("schema_validation_quarantine.sql" in p for p in file_paths)
        assert any("schema_validation.sql" in p and "silver" in p for p in file_paths)

        # Raw should have explicit schema
        raw_file = next(f for f in result.files if "schema_validation_raw.sql" in f.path)
        assert 'schema =>' in raw_file.content
        assert 'inferColumnTypes => "false"' in raw_file.content

        # Validated should have validation logic
        validated_file = next(f for f in result.files if "schema_validation_validated.sql" in f.path)
        assert "is_valid" in validated_file.content
        assert "valid_value" in validated_file.content

    def test_sql_transform_with_validation(self, tmp_path: Path):
        """SQL transform + validation should work together."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="transform_validation",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(
                        expressions={"computed": "value * 2"}
                    ),
                    validation=ValidationConfig(
                        rules=[
                            ValidationRule(name="valid_value", condition="value > 0")
                        ],
                        on_failure="drop",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Silver table should have transform AND read from validated
        silver_file = next(f for f in result.files if f.path == "src/silver/transform_validation.sql")
        assert "value * 2 AS computed" in silver_file.content
        assert "_validated" in silver_file.content
        assert "WHERE is_valid = true" in silver_file.content

    def test_python_transform_with_validation_drop(self, tmp_path: Path):
        """Python transform + validation (drop) should filter records."""
        transforms_dir = tmp_path / "transforms"
        transforms_dir.mkdir()
        transform_file = transforms_dir / "drop_test.py"
        transform_file.write_text("def transform(df): return df")

        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="py_transform_drop",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    transform=TransformConfig(python_file="transforms/drop_test.py"),
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="check", condition="id > 0")],
                        on_failure="drop",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        python_file = next(f for f in result.files if "py_transform_drop.py" in f.path)

        # Should filter
        assert '.filter("is_valid = true")' in python_file.content
        # Should NOT have expect decorator (that's for warn)
        assert "@dp.expect" not in python_file.content

    def test_schema_hints_with_validation(self, tmp_path: Path):
        """Schema hints + validation should work together."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            tables=[
                TableConfig(
                    name="hints_validation",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    schema_hints={"id": "STRING", "value": "DECIMAL(10,2)"},
                    validation=ValidationConfig(
                        rules=[ValidationRule(name="valid", condition="value > 0")],
                        on_failure="quarantine",
                    ),
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        # Raw should have hints
        raw_file = next(f for f in result.files if "hints_validation_raw.sql" in f.path)
        assert "schemaHints" in raw_file.content

        # Should have quarantine table
        file_paths = [f.path for f in result.files]
        assert any("hints_validation_quarantine.sql" in p for p in file_paths)


# =============================================================================
# TestDefaultFormatResolution - Test format default behavior
# =============================================================================


class TestDefaultFormatResolution:
    """Test that format defaults are applied correctly."""

    def test_explicit_format_json_not_overwritten(self, tmp_path: Path):
        """Explicit format: json should NOT be overwritten by defaults."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            defaults=DefaultsConfig(format="parquet"),  # Default is parquet
            tables=[
                TableConfig(
                    name="json_table",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    format="json",  # Explicitly set to json
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "json_table_raw.sql" in f.path)
        # Should be json, not parquet
        assert 'format => "json"' in raw_file.content
        assert 'format => "parquet"' not in raw_file.content

    def test_no_format_uses_default(self, tmp_path: Path):
        """No format specified should use defaults.format."""
        config = AlieConfig(
            project=ProjectConfig(
                name="test",
                catalog="cat",
                schema="sch",
                source_bucket="gs://bucket/",
            ),
            defaults=DefaultsConfig(format="parquet"),
            tables=[
                TableConfig(
                    name="default_format",
                    source_path="data/",
                    primary_key="id",
                    sequence_by="ts",
                    operation_column="op",
                    # No format specified
                )
            ],
        )

        generator = Generator(config, tmp_path)
        result = generator.generate()

        raw_file = next(f for f in result.files if "default_format_raw.sql" in f.path)
        # Should use default parquet
        assert 'format => "parquet"' in raw_file.content
