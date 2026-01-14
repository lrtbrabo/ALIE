"""State management for smart regeneration.

This module handles:
- Computing fingerprints for table configurations
- Persisting generation state to .alie/state.json
- Detecting which tables have changed between runs
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from . import __version__
from .models import (
    AlieConfig,
    DefaultsConfig,
    FileState,
    GenerationResult,
    GenerationState,
    TableConfig,
    TableFingerprint,
)

STATE_DIR = ".alie"
STATE_FILE = "state.json"


def compute_content_hash(content: str) -> str:
    """Compute SHA256 hash of content.

    Args:
        content: String content to hash

    Returns:
        Hex-encoded SHA256 hash
    """
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def compute_table_fingerprint(
    table: TableConfig,
    defaults: DefaultsConfig,
    version: str,
) -> TableFingerprint:
    """Compute fingerprint for a resolved table configuration.

    The fingerprint captures all configuration that affects generated output:
    - All TableConfig fields after defaults are applied
    - The ALIE version (template changes between versions)

    Args:
        table: Table configuration
        defaults: Default configuration to apply
        version: ALIE version string

    Returns:
        TableFingerprint with config hash
    """
    # Apply defaults to get the resolved config
    data = table.model_dump()

    # Apply format default if not specified
    if data.get("format") is None:
        data["format"] = defaults.format

    # Apply soft_delete default if not specified
    if data.get("soft_delete") is None:
        data["soft_delete"] = defaults.soft_delete.model_dump()

    # Include autoloader config (affects raw table generation)
    data["_autoloader"] = defaults.autoloader.model_dump()

    # Include version in fingerprint (template changes)
    data["_template_version"] = version

    # Create deterministic JSON string for hashing
    config_json = json.dumps(data, sort_keys=True, default=str)
    config_hash = compute_content_hash(config_json)

    return TableFingerprint(
        table_name=table.name,
        config_hash=config_hash,
        template_version=version,
    )


def compute_config_hash(config: AlieConfig) -> str:
    """Compute hash of the entire configuration.

    Args:
        config: Full ALIE configuration

    Returns:
        Hex-encoded SHA256 hash
    """
    config_json = config.model_dump_json(exclude_none=True)
    return compute_content_hash(config_json)


def get_state_path(project_dir: Path) -> Path:
    """Get the path to the state file.

    Args:
        project_dir: Project root directory

    Returns:
        Path to .alie/state.json
    """
    return project_dir / STATE_DIR / STATE_FILE


def load_state(project_dir: Path) -> GenerationState | None:
    """Load generation state from .alie/state.json.

    Args:
        project_dir: Project root directory

    Returns:
        GenerationState if file exists, None otherwise
    """
    state_path = get_state_path(project_dir)

    if not state_path.exists():
        return None

    try:
        with open(state_path, encoding="utf-8") as f:
            data = json.load(f)
        return GenerationState.model_validate(data)
    except (json.JSONDecodeError, ValueError):
        # Corrupted or invalid state file, treat as missing
        return None


def save_state(project_dir: Path, state: GenerationState) -> None:
    """Save generation state to .alie/state.json.

    Args:
        project_dir: Project root directory
        state: Generation state to save
    """
    state_path = get_state_path(project_dir)

    # Create .alie directory if needed
    state_path.parent.mkdir(parents=True, exist_ok=True)

    with open(state_path, "w", encoding="utf-8") as f:
        # Use model_dump with mode="json" for proper datetime serialization
        json.dump(state.model_dump(mode="json"), f, indent=2, default=str)


def find_changed_tables(
    config: AlieConfig,
    old_state: GenerationState | None,
) -> tuple[list[str], list[str], list[str]]:
    """Compare current config with previous state to find changes.

    Args:
        config: Current ALIE configuration
        old_state: Previous generation state (None if first run)

    Returns:
        Tuple of (unchanged_tables, modified_tables, new_tables)
    """
    if old_state is None:
        # First run, all tables are new
        return [], [], [t.name for t in config.tables]

    unchanged: list[str] = []
    modified: list[str] = []
    new: list[str] = []

    for table in config.tables:
        current_fingerprint = compute_table_fingerprint(
            table, config.defaults, __version__
        )

        if table.name not in old_state.table_fingerprints:
            new.append(table.name)
        elif (
            old_state.table_fingerprints[table.name].config_hash
            != current_fingerprint.config_hash
        ):
            modified.append(table.name)
        else:
            unchanged.append(table.name)

    return unchanged, modified, new


def find_deleted_tables(
    config: AlieConfig,
    old_state: GenerationState | None,
) -> list[str]:
    """Find tables that existed in previous state but are no longer in config.

    Args:
        config: Current ALIE configuration
        old_state: Previous generation state (None if first run)

    Returns:
        List of deleted table names
    """
    if old_state is None:
        return []

    current_tables = {t.name for t in config.tables}
    previous_tables = set(old_state.table_fingerprints.keys())

    return list(previous_tables - current_tables)


def build_state(
    config: AlieConfig,
    result: GenerationResult,
) -> GenerationState:
    """Build generation state from config and result.

    Args:
        config: ALIE configuration used for generation
        result: Generation result with files

    Returns:
        GenerationState ready for persistence
    """
    now = datetime.utcnow()

    # Build table fingerprints
    fingerprints: dict[str, TableFingerprint] = {}
    for table in config.tables:
        fingerprints[table.name] = compute_table_fingerprint(
            table, config.defaults, __version__
        )

    # Build file states with source table tracking
    files: dict[str, FileState] = {}
    for file in result.files:
        # Determine which tables contributed to this file
        source_tables: list[str] = []

        # Per-table files (bronze, validation, serving)
        for table in config.tables:
            if table.name in file.path:
                source_tables.append(table.name)
                break

        # Shared files (databricks.yml, pipeline.yml, job.yml, workflows)
        # These are affected by all tables
        if not source_tables and any(
            name in file.path
            for name in ["databricks.yml", "pipeline.yml", "job.yml", "workflows"]
        ):
            source_tables = [t.name for t in config.tables]

        files[file.path] = FileState(
            path=file.path,
            content_hash=compute_content_hash(file.content),
            source_tables=source_tables,
            generated_at=now,
        )

    return GenerationState(
        version=__version__,
        generated_at=now,
        config_hash=compute_config_hash(config),
        table_fingerprints=fingerprints,
        files=files,
    )
