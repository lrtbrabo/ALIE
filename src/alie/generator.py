"""Code generation logic for ALIE."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, select_autoescape

from .models import AlieConfig, GenerationResult, TableConfig
from .state import build_state, save_state


class Generator:
    """Generates LSDP pipeline code from ALIE configuration."""

    def __init__(self, config: AlieConfig, output_dir: Path):
        """Initialize the generator.

        Args:
            config: Validated ALIE configuration
            output_dir: Directory to write generated files
        """
        self.config = config
        self.output_dir = output_dir
        self.env = Environment(
            loader=PackageLoader("alie", "templates"),
            autoescape=select_autoescape(),
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )

    def generate(self) -> GenerationResult:
        """Generate all files.

        Returns:
            GenerationResult with generated files and any errors/warnings
        """
        result = GenerationResult()

        # Generate SQL files for each table
        for table in self.config.tables:
            self._generate_table_files(table, result)

        # Generate bundle configuration
        self._generate_bundle_config(result)

        # Generate resource files
        self._generate_resource_files(result)

        # Generate GitHub Actions workflows
        self._generate_workflows(result)

        return result

    def _get_table_context(self, table: TableConfig) -> dict[str, Any]:
        """Build template context for a table."""
        # Resolve table config with defaults
        resolved = self.config.resolve_table_config(table)

        return {
            "table": resolved,
            "project": self.config.project,
            "defaults": self.config.defaults,
            "autoloader": self.config.defaults.autoloader,
            "soft_delete": resolved.soft_delete or self.config.defaults.soft_delete,
            "validation": resolved.validation,
            "transform": resolved.transform,
        }

    def _generate_table_files(self, table: TableConfig, result: GenerationResult) -> None:
        """Generate SQL/Python files for a single table."""
        ctx = self._get_table_context(table)

        # Always generate raw table
        raw_template = self.env.get_template("raw_table.sql.j2")
        raw_content = raw_template.render(**ctx)
        result.add_file(f"src/bronze/{table.name}_raw.sql", raw_content)

        # Generate validation layer if configured
        if table.has_validation:
            validated_template = self.env.get_template("validated_table.sql.j2")
            validated_content = validated_template.render(**ctx)
            result.add_file(f"src/validation/{table.name}_validated.sql", validated_content)

            # Generate quarantine table if on_failure is quarantine
            if table.validation and table.validation.on_failure == "quarantine":
                quarantine_template = self.env.get_template("quarantine_table.sql.j2")
                quarantine_content = quarantine_template.render(**ctx)
                result.add_file(f"src/validation/{table.name}_quarantine.sql", quarantine_content)

        # Generate transactional table (SQL or Python based on transform)
        if table.uses_python_transform:
            trans_template = self.env.get_template("transactional_table_python.py.j2")
            trans_content = trans_template.render(**ctx)
            result.add_file(f"src/serving/{table.name}.py", trans_content)
        else:
            trans_template = self.env.get_template("transactional_table.sql.j2")
            trans_content = trans_template.render(**ctx)
            result.add_file(f"src/serving/{table.name}.sql", trans_content)

    def _generate_bundle_config(self, result: GenerationResult) -> None:
        """Generate databricks.yml bundle configuration."""
        template = self.env.get_template("databricks.yml.j2")
        content = template.render(project=self.config.project)
        result.add_file("databricks.yml", content)

    def _generate_resource_files(self, result: GenerationResult) -> None:
        """Generate resource YAML files (pipeline, job)."""
        # Check if any table has validation
        has_validation = any(t.has_validation for t in self.config.tables)

        # Check if any table uses Python transforms
        has_python_transforms = any(t.uses_python_transform for t in self.config.tables)

        # Generate pipeline.yml
        pipeline_template = self.env.get_template("pipeline.yml.j2")
        pipeline_content = pipeline_template.render(
            project=self.config.project,
            has_validation=has_validation,
            has_python_transforms=has_python_transforms,
        )
        result.add_file("resources/pipeline.yml", pipeline_content)

        # Generate job.yml
        job_template = self.env.get_template("job.yml.j2")
        job_content = job_template.render(project=self.config.project)
        result.add_file("resources/job.yml", job_content)

    def _generate_workflows(self, result: GenerationResult) -> None:
        """Generate GitHub Actions workflow files."""
        # Validate workflow
        validate_template = self.env.get_template("validate.yml.j2")
        validate_content = validate_template.render(project=self.config.project)
        result.add_file(".github/workflows/validate.yml", validate_content)

        # Deploy dev workflow
        deploy_dev_template = self.env.get_template("deploy-dev.yml.j2")
        deploy_dev_content = deploy_dev_template.render(project=self.config.project)
        result.add_file(".github/workflows/deploy-dev.yml", deploy_dev_content)

        # Deploy prod workflow
        deploy_prod_template = self.env.get_template("deploy-prod.yml.j2")
        deploy_prod_content = deploy_prod_template.render(project=self.config.project)
        result.add_file(".github/workflows/deploy-prod.yml", deploy_prod_content)

    def write_files(
        self,
        result: GenerationResult,
        dry_run: bool = False,
        persist_state: bool = True,
    ) -> None:
        """Write generated files to disk.

        Args:
            result: Generation result containing files to write
            dry_run: If True, don't actually write files
            persist_state: If True, save generation state to .alie/state.json
        """
        for file in result.files:
            file_path = self.output_dir / file.path

            # Check if file already exists
            file.is_new = not file_path.exists()

            if not dry_run:
                # Create parent directories
                file_path.parent.mkdir(parents=True, exist_ok=True)

                # Write file
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(file.content)

        # Save generation state for smart regeneration
        if not dry_run and persist_state:
            state = build_state(self.config, result)
            save_state(self.output_dir, state)


def generate_project(
    config: AlieConfig,
    output_dir: Path,
    dry_run: bool = False,
    save_state_file: bool = True,
) -> GenerationResult:
    """Generate a complete ALIE project.

    Args:
        config: Validated ALIE configuration
        output_dir: Directory to write generated files
        dry_run: If True, don't write files, just return what would be generated
        save_state_file: If True, save state to .alie/state.json for smart regeneration

    Returns:
        GenerationResult with generated files and any errors/warnings
    """
    generator = Generator(config, output_dir)
    result = generator.generate()

    if result.success:
        generator.write_files(result, dry_run=dry_run, persist_state=save_state_file)

    return result


def init_project(project_name: str, output_dir: Path) -> GenerationResult:
    """Initialize a new ALIE project with template configuration.

    Args:
        project_name: Name for the new project
        output_dir: Directory to create the project in

    Returns:
        GenerationResult with the generated alie.yml template
    """
    result = GenerationResult()

    env = Environment(
        loader=PackageLoader("alie", "templates"),
        autoescape=select_autoescape(),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )

    template = env.get_template("alie.yml.j2")
    content = template.render(project_name=project_name)

    result.add_file("alie.yml", content)

    # Write the file
    file_path = output_dir / "alie.yml"
    if file_path.exists():
        result.add_warning(f"alie.yml already exists at {file_path}")
    else:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

    # Create transforms directory placeholder
    transforms_dir = output_dir / "transforms"
    transforms_dir.mkdir(parents=True, exist_ok=True)

    # Create a placeholder transform file
    placeholder = transforms_dir / "__init__.py"
    if not placeholder.exists():
        with open(placeholder, "w", encoding="utf-8") as f:
            f.write('"""User transform functions for ALIE pipelines."""\n')

    return result
