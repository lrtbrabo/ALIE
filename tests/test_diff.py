"""Tests for ALIE diff functionality."""

from pathlib import Path

import pytest
from rich.console import Console

from alie.diff import (
    compute_file_changes,
    generate_unified_diff,
    get_syntax_lexer,
)
from alie.models import FileChangeType, GeneratedFile, GenerationResult


@pytest.fixture
def generation_result() -> GenerationResult:
    """Create a sample generation result."""
    result = GenerationResult()
    result.add_file("src/bronze/customers_raw.sql", "-- customers raw table\nSELECT * FROM raw")
    result.add_file("src/serving/customers.sql", "-- customers serving\nSELECT * FROM serving")
    result.add_file("databricks.yml", "bundle:\n  name: test")
    return result


class TestComputeFileChanges:
    """Tests for file change computation."""

    def test_all_new_files(self, tmp_path: Path, generation_result: GenerationResult):
        """All files should be marked as ADDED when directory is empty."""
        changes = compute_file_changes(generation_result, tmp_path)

        assert len(changes) == 3
        assert all(c.change_type == FileChangeType.ADDED for c in changes)

    def test_unchanged_file(self, tmp_path: Path, generation_result: GenerationResult):
        """Existing file with same content should be UNCHANGED."""
        # Write one file with matching content
        file_path = tmp_path / "databricks.yml"
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("bundle:\n  name: test")

        changes = compute_file_changes(generation_result, tmp_path)

        databricks_change = next(c for c in changes if "databricks.yml" in c.path)
        assert databricks_change.change_type == FileChangeType.UNCHANGED

    def test_modified_file(self, tmp_path: Path, generation_result: GenerationResult):
        """Existing file with different content should be MODIFIED."""
        # Write one file with different content
        file_path = tmp_path / "databricks.yml"
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("bundle:\n  name: old_name")

        changes = compute_file_changes(generation_result, tmp_path)

        databricks_change = next(c for c in changes if "databricks.yml" in c.path)
        assert databricks_change.change_type == FileChangeType.MODIFIED
        assert databricks_change.old_content == "bundle:\n  name: old_name"
        assert databricks_change.new_content == "bundle:\n  name: test"

    def test_mixed_changes(self, tmp_path: Path, generation_result: GenerationResult):
        """Should correctly identify mixed change types."""
        # Create existing files with various states
        (tmp_path / "databricks.yml").write_text("bundle:\n  name: test")  # Unchanged
        bronze_dir = tmp_path / "src" / "bronze"
        bronze_dir.mkdir(parents=True, exist_ok=True)
        (bronze_dir / "customers_raw.sql").write_text("-- old content")  # Modified
        # serving file doesn't exist -> Added

        changes = compute_file_changes(generation_result, tmp_path)

        by_path = {c.path: c for c in changes}

        assert by_path["databricks.yml"].change_type == FileChangeType.UNCHANGED
        assert by_path["src/bronze/customers_raw.sql"].change_type == FileChangeType.MODIFIED
        assert by_path["src/serving/customers.sql"].change_type == FileChangeType.ADDED


class TestGenerateUnifiedDiff:
    """Tests for unified diff generation."""

    def test_diff_new_file(self):
        """Diff for new file should show all lines as additions."""
        diff = generate_unified_diff(None, "line1\nline2\n", "test.sql")

        assert "+line1" in diff
        assert "+line2" in diff
        assert "--- a/test.sql" in diff
        assert "+++ b/test.sql" in diff

    def test_diff_deleted_file(self):
        """Diff for deleted file should show all lines as removals."""
        diff = generate_unified_diff("line1\nline2\n", None, "test.sql")

        assert "-line1" in diff
        assert "-line2" in diff

    def test_diff_modified_file(self):
        """Diff for modified file should show changes."""
        old = "line1\nline2\nline3\n"
        new = "line1\nmodified\nline3\n"

        diff = generate_unified_diff(old, new, "test.sql")

        assert "-line2" in diff
        assert "+modified" in diff
        assert "line1" in diff  # Context

    def test_diff_empty_for_identical(self):
        """Diff for identical content should be empty."""
        content = "same content\n"
        diff = generate_unified_diff(content, content, "test.sql")

        # No actual diff lines (just headers potentially)
        assert "-" not in diff or diff.count("-") == diff.count("--- a/")
        assert "+" not in diff or diff.count("+") == diff.count("+++ b/")


class TestGetSyntaxLexer:
    """Tests for syntax lexer selection."""

    def test_sql_lexer(self):
        """SQL files should use sql lexer."""
        assert get_syntax_lexer("test.sql") == "sql"
        assert get_syntax_lexer("path/to/file.sql") == "sql"

    def test_yaml_lexer(self):
        """YAML files should use yaml lexer."""
        assert get_syntax_lexer("test.yml") == "yaml"
        assert get_syntax_lexer("test.yaml") == "yaml"
        assert get_syntax_lexer("databricks.yml") == "yaml"

    def test_python_lexer(self):
        """Python files should use python lexer."""
        assert get_syntax_lexer("test.py") == "python"
        assert get_syntax_lexer("transforms/custom.py") == "python"

    def test_default_lexer(self):
        """Unknown extensions should use text lexer."""
        assert get_syntax_lexer("README.md") == "text"
        assert get_syntax_lexer("file.txt") == "text"
        assert get_syntax_lexer("noextension") == "text"


class TestFileChangeModel:
    """Tests for FileChange model."""

    def test_added_change(self):
        """ADDED change should have new_content but no old_content."""
        from alie.models import FileChange

        change = FileChange(
            path="new_file.sql",
            change_type=FileChangeType.ADDED,
            old_content=None,
            new_content="SELECT * FROM table",
        )

        assert change.change_type == FileChangeType.ADDED
        assert change.old_content is None
        assert change.new_content is not None

    def test_modified_change(self):
        """MODIFIED change should have both old and new content."""
        from alie.models import FileChange

        change = FileChange(
            path="modified_file.sql",
            change_type=FileChangeType.MODIFIED,
            old_content="SELECT * FROM old_table",
            new_content="SELECT * FROM new_table",
        )

        assert change.change_type == FileChangeType.MODIFIED
        assert change.old_content is not None
        assert change.new_content is not None
        assert change.old_content != change.new_content

    def test_unchanged_change(self):
        """UNCHANGED change should have identical content."""
        from alie.models import FileChange

        content = "SELECT * FROM table"
        change = FileChange(
            path="unchanged_file.sql",
            change_type=FileChangeType.UNCHANGED,
            old_content=content,
            new_content=content,
        )

        assert change.change_type == FileChangeType.UNCHANGED
        assert change.old_content == change.new_content


class TestDiffIntegration:
    """Integration tests for diff functionality."""

    def test_full_diff_workflow(self, tmp_path: Path):
        """Test complete diff workflow from generation to display."""
        # Create existing project
        (tmp_path / "databricks.yml").write_text("bundle:\n  name: old_project")

        bronze_dir = tmp_path / "src" / "bronze"
        bronze_dir.mkdir(parents=True, exist_ok=True)
        (bronze_dir / "existing_raw.sql").write_text("-- existing content")

        # Create generation result with changes
        result = GenerationResult()
        result.add_file("databricks.yml", "bundle:\n  name: new_project")  # Modified
        result.add_file("src/bronze/existing_raw.sql", "-- new content")  # Modified
        result.add_file("src/serving/new_table.sql", "-- brand new")  # Added

        # Compute changes
        changes = compute_file_changes(result, tmp_path)

        # Verify changes
        assert len(changes) == 3

        added = [c for c in changes if c.change_type == FileChangeType.ADDED]
        modified = [c for c in changes if c.change_type == FileChangeType.MODIFIED]
        unchanged = [c for c in changes if c.change_type == FileChangeType.UNCHANGED]

        assert len(added) == 1
        assert len(modified) == 2
        assert len(unchanged) == 0

        # Verify diff content
        for change in modified:
            diff = generate_unified_diff(
                change.old_content, change.new_content, change.path
            )
            assert "-" in diff  # Has removals
            assert "+" in diff  # Has additions
