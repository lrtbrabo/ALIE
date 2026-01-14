"""Tests for ALIE state management."""

from datetime import datetime
from pathlib import Path

import pytest

from alie.models import (
    AlieConfig,
    DefaultsConfig,
    GeneratedFile,
    GenerationResult,
    GenerationState,
    ProjectConfig,
    TableConfig,
    TableFingerprint,
)
from alie.state import (
    build_state,
    compute_config_hash,
    compute_content_hash,
    compute_table_fingerprint,
    find_changed_tables,
    find_deleted_tables,
    get_state_path,
    load_state,
    save_state,
)


@pytest.fixture
def minimal_config() -> AlieConfig:
    """Create minimal test configuration."""
    return AlieConfig(
        project=ProjectConfig(
            name="test_project",
            catalog="test_catalog",
            schema_name="test_schema",
            source_bucket="gs://test-bucket/data/",
        ),
        defaults=DefaultsConfig(),
        tables=[
            TableConfig(
                name="customers",
                source_path="customers/",
                primary_key="customer_id",
                sequence_by="updated_at",
            ),
        ],
    )


@pytest.fixture
def multi_table_config() -> AlieConfig:
    """Create configuration with multiple tables."""
    return AlieConfig(
        project=ProjectConfig(
            name="test_project",
            catalog="test_catalog",
            schema_name="test_schema",
            source_bucket="gs://test-bucket/data/",
        ),
        defaults=DefaultsConfig(),
        tables=[
            TableConfig(
                name="customers",
                source_path="customers/",
                primary_key="customer_id",
                sequence_by="updated_at",
            ),
            TableConfig(
                name="orders",
                source_path="orders/",
                primary_key="order_id",
                sequence_by="order_date",
            ),
        ],
    )


class TestContentHash:
    """Tests for content hashing."""

    def test_compute_content_hash_deterministic(self):
        """Same content should produce same hash."""
        content = "SELECT * FROM table"
        hash1 = compute_content_hash(content)
        hash2 = compute_content_hash(content)
        assert hash1 == hash2

    def test_compute_content_hash_different_content(self):
        """Different content should produce different hash."""
        hash1 = compute_content_hash("SELECT * FROM table1")
        hash2 = compute_content_hash("SELECT * FROM table2")
        assert hash1 != hash2

    def test_compute_content_hash_format(self):
        """Hash should be a hex string."""
        content = "test content"
        hash_value = compute_content_hash(content)
        assert len(hash_value) == 64  # SHA256 hex
        assert all(c in "0123456789abcdef" for c in hash_value)


class TestTableFingerprint:
    """Tests for table fingerprint computation."""

    def test_fingerprint_deterministic(self, minimal_config: AlieConfig):
        """Same config should produce same fingerprint."""
        table = minimal_config.tables[0]
        defaults = minimal_config.defaults

        fp1 = compute_table_fingerprint(table, defaults, "0.2.3")
        fp2 = compute_table_fingerprint(table, defaults, "0.2.3")

        assert fp1.config_hash == fp2.config_hash
        assert fp1.table_name == fp2.table_name
        assert fp1.template_version == fp2.template_version

    def test_fingerprint_changes_with_config(self, minimal_config: AlieConfig):
        """Different config should produce different fingerprint."""
        table = minimal_config.tables[0]
        defaults = minimal_config.defaults

        fp1 = compute_table_fingerprint(table, defaults, "0.2.3")

        # Modify table config
        modified_table = TableConfig(
            name="customers",
            source_path="customers/",
            primary_key="customer_id",
            sequence_by="modified_at",  # Changed
        )
        fp2 = compute_table_fingerprint(modified_table, defaults, "0.2.3")

        assert fp1.config_hash != fp2.config_hash

    def test_fingerprint_changes_with_version(self, minimal_config: AlieConfig):
        """Different version should produce different fingerprint."""
        table = minimal_config.tables[0]
        defaults = minimal_config.defaults

        fp1 = compute_table_fingerprint(table, defaults, "0.2.3")
        fp2 = compute_table_fingerprint(table, defaults, "0.2.4")

        assert fp1.config_hash != fp2.config_hash
        assert fp1.template_version != fp2.template_version

    def test_fingerprint_includes_defaults(self, minimal_config: AlieConfig):
        """Fingerprint should change when defaults change."""
        table = minimal_config.tables[0]

        defaults1 = DefaultsConfig(format="json")
        defaults2 = DefaultsConfig(format="parquet")

        fp1 = compute_table_fingerprint(table, defaults1, "0.2.3")
        fp2 = compute_table_fingerprint(table, defaults2, "0.2.3")

        assert fp1.config_hash != fp2.config_hash


class TestStatePersistence:
    """Tests for state save/load."""

    def test_state_path(self, tmp_path: Path):
        """State path should be .alie/state.json."""
        path = get_state_path(tmp_path)
        assert path == tmp_path / ".alie" / "state.json"

    def test_load_state_missing(self, tmp_path: Path):
        """Loading missing state should return None."""
        state = load_state(tmp_path)
        assert state is None

    def test_save_and_load_state(self, tmp_path: Path, minimal_config: AlieConfig):
        """State should be saved and loaded correctly."""
        # Create a state
        state = GenerationState(
            version="0.2.3",
            generated_at=datetime(2024, 1, 15, 10, 30, 0),
            config_hash="abc123",
            table_fingerprints={
                "customers": TableFingerprint(
                    table_name="customers",
                    config_hash="def456",
                    template_version="0.2.3",
                )
            },
            files={},
        )

        # Save
        save_state(tmp_path, state)

        # Verify file exists
        assert (tmp_path / ".alie" / "state.json").exists()

        # Load
        loaded = load_state(tmp_path)
        assert loaded is not None
        assert loaded.version == state.version
        assert loaded.config_hash == state.config_hash
        assert "customers" in loaded.table_fingerprints
        assert loaded.table_fingerprints["customers"].config_hash == "def456"

    def test_load_corrupted_state(self, tmp_path: Path):
        """Loading corrupted state should return None."""
        state_path = tmp_path / ".alie" / "state.json"
        state_path.parent.mkdir(parents=True)
        state_path.write_text("not valid json {{{")

        state = load_state(tmp_path)
        assert state is None


class TestFindChangedTables:
    """Tests for change detection."""

    def test_first_run_all_new(self, multi_table_config: AlieConfig):
        """First run (no state) should mark all tables as new."""
        unchanged, modified, new = find_changed_tables(multi_table_config, None)

        assert unchanged == []
        assert modified == []
        assert set(new) == {"customers", "orders"}

    def test_no_changes(self, multi_table_config: AlieConfig):
        """Unchanged config should show no changes."""
        from alie import __version__

        # Create state matching current config
        fingerprints = {}
        for table in multi_table_config.tables:
            fp = compute_table_fingerprint(
                table, multi_table_config.defaults, __version__
            )
            fingerprints[table.name] = fp

        old_state = GenerationState(
            version=__version__,
            generated_at=datetime.utcnow(),
            config_hash=compute_config_hash(multi_table_config),
            table_fingerprints=fingerprints,
            files={},
        )

        unchanged, modified, new = find_changed_tables(multi_table_config, old_state)

        assert set(unchanged) == {"customers", "orders"}
        assert modified == []
        assert new == []

    def test_modified_table(self, multi_table_config: AlieConfig):
        """Modified table should be detected."""
        from alie import __version__

        # Create state with different fingerprint for one table
        fingerprints = {}
        for table in multi_table_config.tables:
            fp = compute_table_fingerprint(
                table, multi_table_config.defaults, __version__
            )
            fingerprints[table.name] = fp

        # Modify one fingerprint to simulate old config
        fingerprints["customers"] = TableFingerprint(
            table_name="customers",
            config_hash="different_hash",
            template_version=__version__,
        )

        old_state = GenerationState(
            version=__version__,
            generated_at=datetime.utcnow(),
            config_hash="old_hash",
            table_fingerprints=fingerprints,
            files={},
        )

        unchanged, modified, new = find_changed_tables(multi_table_config, old_state)

        assert unchanged == ["orders"]
        assert modified == ["customers"]
        assert new == []

    def test_new_table(self, multi_table_config: AlieConfig):
        """New table should be detected."""
        from alie import __version__

        # Create state with only one table
        old_state = GenerationState(
            version=__version__,
            generated_at=datetime.utcnow(),
            config_hash="old_hash",
            table_fingerprints={
                "customers": TableFingerprint(
                    table_name="customers",
                    config_hash=compute_table_fingerprint(
                        multi_table_config.tables[0],
                        multi_table_config.defaults,
                        __version__,
                    ).config_hash,
                    template_version=__version__,
                )
            },
            files={},
        )

        unchanged, modified, new = find_changed_tables(multi_table_config, old_state)

        assert unchanged == ["customers"]
        assert modified == []
        assert new == ["orders"]


class TestFindDeletedTables:
    """Tests for detecting deleted tables."""

    def test_no_deletions(self, multi_table_config: AlieConfig):
        """No state or matching tables should return empty list."""
        deleted = find_deleted_tables(multi_table_config, None)
        assert deleted == []

    def test_deleted_table(self, minimal_config: AlieConfig):
        """Deleted table should be detected."""
        from alie import __version__

        # Create state with extra table
        old_state = GenerationState(
            version=__version__,
            generated_at=datetime.utcnow(),
            config_hash="old_hash",
            table_fingerprints={
                "customers": TableFingerprint(
                    table_name="customers",
                    config_hash="hash1",
                    template_version=__version__,
                ),
                "old_table": TableFingerprint(
                    table_name="old_table",
                    config_hash="hash2",
                    template_version=__version__,
                ),
            },
            files={},
        )

        deleted = find_deleted_tables(minimal_config, old_state)
        assert deleted == ["old_table"]


class TestBuildState:
    """Tests for building state from generation result."""

    def test_build_state(self, minimal_config: AlieConfig):
        """Build state should capture all files and fingerprints."""
        result = GenerationResult()
        result.add_file("src/bronze/customers_raw.sql", "-- raw sql")
        result.add_file("src/serving/customers.sql", "-- serving sql")
        result.add_file("databricks.yml", "bundle: {}")

        state = build_state(minimal_config, result)

        assert state.version is not None
        assert state.config_hash is not None
        assert "customers" in state.table_fingerprints
        assert "src/bronze/customers_raw.sql" in state.files
        assert "src/serving/customers.sql" in state.files
        assert "databricks.yml" in state.files

    def test_build_state_source_tables(self, minimal_config: AlieConfig):
        """Build state should track source tables for each file."""
        result = GenerationResult()
        result.add_file("src/bronze/customers_raw.sql", "-- raw sql")
        result.add_file("databricks.yml", "bundle: {}")

        state = build_state(minimal_config, result)

        # Per-table file should reference the table
        assert "customers" in state.files["src/bronze/customers_raw.sql"].source_tables

        # Shared file should reference all tables
        assert "customers" in state.files["databricks.yml"].source_tables
