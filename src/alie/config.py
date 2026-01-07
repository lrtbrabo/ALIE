"""Configuration loading and validation for ALIE."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .models import AlieConfig


class ConfigError(Exception):
    """Exception raised for configuration errors."""

    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.errors = errors or []


def load_yaml(path: Path) -> dict[str, Any]:
    """Load YAML file and return as dictionary."""
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {path}: {e}") from e

    if not isinstance(data, dict):
        raise ConfigError(f"Configuration file must contain a YAML object, got {type(data)}")

    return data


def load_config(path: Path) -> AlieConfig:
    """Load and validate ALIE configuration from file.

    Args:
        path: Path to alie.yml configuration file

    Returns:
        Validated AlieConfig object

    Raises:
        ConfigError: If configuration is invalid
    """
    data = load_yaml(path)

    try:
        config = AlieConfig.model_validate(data)
    except ValidationError as e:
        errors = []
        for error in e.errors():
            loc = " -> ".join(str(x) for x in error["loc"])
            msg = error["msg"]
            errors.append(f"{loc}: {msg}")
        raise ConfigError("Configuration validation failed", errors) from e

    # Validate file references
    file_errors = config.validate_files(path.parent)
    if file_errors:
        raise ConfigError("File validation failed", file_errors)

    return config


def validate_config(path: Path) -> tuple[bool, list[str]]:
    """Validate configuration file without loading fully.

    Args:
        path: Path to alie.yml configuration file

    Returns:
        Tuple of (is_valid, list of error messages)
    """
    try:
        load_config(path)
        return True, []
    except ConfigError as e:
        errors = [str(e)]
        if e.errors:
            errors.extend(e.errors)
        return False, errors


def find_config_file(start_path: Path | None = None) -> Path | None:
    """Find alie.yml configuration file.

    Searches current directory and parent directories for alie.yml.

    Args:
        start_path: Starting directory for search (default: current directory)

    Returns:
        Path to alie.yml if found, None otherwise
    """
    if start_path is None:
        start_path = Path.cwd()

    current = start_path.resolve()

    # Search up to 10 levels up
    for _ in range(10):
        config_path = current / "alie.yml"
        if config_path.exists():
            return config_path

        # Also check for alie.yaml
        config_path = current / "alie.yaml"
        if config_path.exists():
            return config_path

        parent = current.parent
        if parent == current:
            break
        current = parent

    return None
