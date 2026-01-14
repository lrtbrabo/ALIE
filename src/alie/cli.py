"""CLI for ALIE - Automated Lakehouse Ingestion Engine."""

from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from . import __version__
from .config import ConfigError, find_config_file, load_config, validate_config
from .diff import compute_file_changes, display_change_list, display_diff, display_diff_summary
from .generator import generate_project, init_project
from .models import FileChangeType
from .state import find_changed_tables, find_deleted_tables, load_state

console = Console()


def print_banner() -> None:
    """Print ALIE banner."""
    banner = """
[bold blue]╔═══════════════════════════════════════════════════════════════╗
║     ALIE - Automated Lakehouse Ingestion Engine               ║
║     Generate LSDP pipelines from YAML configuration           ║
╚═══════════════════════════════════════════════════════════════╝[/bold blue]
    """
    console.print(banner)


@click.group()
@click.version_option(version=__version__, prog_name="alie")
def main() -> None:
    """ALIE - Automated Lakehouse Ingestion Engine.

    Generate LSDP (Lakeflow Spark Declarative Pipelines) code from YAML configuration.
    """
    pass


@main.command()
@click.argument("path", type=click.Path(), default=".")
@click.option("--name", "-n", default=None, help="Project name (defaults to directory name)")
def init(path: str, name: str | None) -> None:
    """Initialize a new ALIE project.

    Creates an alie.yml template configuration file in the specified directory.

    PATH: Directory to create the project in (default: current directory)
    """
    print_banner()

    output_dir = Path(path).resolve()

    # Determine project name
    if name is None:
        name = output_dir.name
        if name == ".":
            name = Path.cwd().name

    # Clean the name to be a valid identifier
    clean_name = "".join(c if c.isalnum() or c == "_" else "_" for c in name.lower())

    console.print(f"\n[bold]Initializing ALIE project:[/bold] {clean_name}")
    console.print(f"[dim]Output directory: {output_dir}[/dim]\n")

    # Check if alie.yml already exists
    config_path = output_dir / "alie.yml"
    if config_path.exists():
        console.print("[yellow]⚠ alie.yml already exists. Skipping initialization.[/yellow]")
        return

    # Initialize project
    result = init_project(clean_name, output_dir)

    if result.warnings:
        for warning in result.warnings:
            console.print(f"[yellow]⚠ {warning}[/yellow]")

    console.print("[green]✓ Created alie.yml[/green]")
    console.print("[green]✓ Created transforms/ directory[/green]")

    console.print("\n[bold]Next steps:[/bold]")
    console.print("  1. Edit alie.yml with your table configurations")
    console.print("  2. Run [cyan]alie validate[/cyan] to check your configuration")
    console.print("  3. Run [cyan]alie generate[/cyan] to generate pipeline code")


@main.command()
@click.option(
    "--config",
    "-c",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Path to alie.yml (default: auto-detect)",
)
def validate(config_path: Path | None) -> None:
    """Validate ALIE configuration.

    Checks the alie.yml configuration file for errors without generating code.
    """
    print_banner()

    # Find config file
    if config_path is None:
        config_path = find_config_file()
        if config_path is None:
            console.print("[red]✗ No alie.yml found in current directory or parents[/red]")
            console.print("  Run [cyan]alie init[/cyan] to create a new project")
            raise SystemExit(1)

    console.print(f"\n[bold]Validating configuration:[/bold] {config_path}\n")

    # Validate
    is_valid, errors = validate_config(config_path)

    if is_valid:
        # Load config to show summary
        config = load_config(config_path)

        console.print("[green]✓ Configuration valid[/green]\n")

        # Show summary
        table = Table(title="Configuration Summary")
        table.add_column("Property", style="cyan")
        table.add_column("Value", style="white")

        table.add_row("Project Name", config.project.name)
        table.add_row("Catalog", config.project.catalog)
        table.add_row("Schema", config.project.schema_name)
        table.add_row("Source Bucket", config.project.source_bucket)
        table.add_row("Tables", str(len(config.tables)))

        # Count tables with validation
        tables_with_validation = sum(1 for t in config.tables if t.has_validation)
        table.add_row("Tables with Validation", str(tables_with_validation))

        # Count tables with transforms
        tables_with_transforms = sum(1 for t in config.tables if t.has_transform)
        table.add_row("Tables with Transforms", str(tables_with_transforms))

        console.print(table)

        # List tables
        console.print("\n[bold]Tables:[/bold]")
        for t in config.tables:
            features = []
            if t.has_validation:
                features.append("validation")
            if t.has_transform:
                features.append("transform")
            feature_str = f" [dim]({', '.join(features)})[/dim]" if features else ""
            console.print(f"  • {t.name}{feature_str}")

    else:
        console.print("[red]✗ Configuration validation failed[/red]\n")
        for error in errors:
            console.print(f"  [red]• {error}[/red]")
        raise SystemExit(1)


@main.command()
@click.option(
    "--config",
    "-c",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Path to alie.yml (default: auto-detect)",
)
@click.option(
    "--output",
    "-o",
    "output_dir",
    type=click.Path(path_type=Path),
    default=None,
    help="Output directory (default: same as config file)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Show what would be generated without writing files",
)
@click.option(
    "--diff",
    is_flag=True,
    default=False,
    help="Show diff of changes without writing files",
)
@click.option(
    "--smart",
    is_flag=True,
    default=False,
    help="Only show/regenerate tables with changed configuration",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Force regeneration of all tables (ignore state)",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    default=False,
    help="Show verbose output",
)
def generate(
    config_path: Path | None,
    output_dir: Path | None,
    dry_run: bool,
    diff: bool,
    smart: bool,
    force: bool,
    verbose: bool,
) -> None:
    """Generate LSDP pipeline code from configuration.

    Reads alie.yml and generates all SQL files, bundle configuration,
    and GitHub Actions workflows.
    """
    print_banner()

    # Find config file
    if config_path is None:
        config_path = find_config_file()
        if config_path is None:
            console.print("[red]✗ No alie.yml found in current directory or parents[/red]")
            console.print("  Run [cyan]alie init[/cyan] to create a new project")
            raise SystemExit(1)

    # Determine output directory
    if output_dir is None:
        output_dir = config_path.parent

    console.print(f"\n[bold]Generating from:[/bold] {config_path}")
    console.print(f"[bold]Output directory:[/bold] {output_dir}")

    # Mode indicators
    if diff:
        console.print("[yellow]DIFF MODE - No files will be written[/yellow]")
    elif dry_run:
        console.print("[yellow]DRY RUN - No files will be written[/yellow]")

    # Load and validate config
    try:
        config = load_config(config_path)
    except ConfigError as e:
        console.print(f"[red]✗ Configuration error: {e}[/red]")
        if e.errors:
            for error in e.errors:
                console.print(f"  [red]• {error}[/red]")
        raise SystemExit(1)

    # Smart regeneration analysis
    if smart and not force:
        old_state = load_state(output_dir)
        if old_state is not None:
            unchanged, modified, new = find_changed_tables(config, old_state)
            deleted = find_deleted_tables(config, old_state)

            console.print(
                f"\n[bold]Smart regeneration:[/bold] "
                f"{len(unchanged)} unchanged, {len(modified)} modified, {len(new)} new"
            )

            if verbose:
                if modified:
                    console.print(f"  [yellow]Modified:[/yellow] {', '.join(modified)}")
                if new:
                    console.print(f"  [green]New:[/green] {', '.join(new)}")
                if deleted:
                    console.print(f"  [red]Removed:[/red] {', '.join(deleted)}")

            # Warn about deleted tables
            if deleted:
                console.print(
                    f"\n[yellow]⚠ {len(deleted)} table(s) removed from config. "
                    "Their files remain on disk.[/yellow]"
                )
        else:
            console.print("\n[dim]First generation - no previous state found[/dim]")

    console.print()

    # Generate files (always generate all for now - smart filtering could be added later)
    # The diff and dry_run modes prevent writing
    should_write = not (diff or dry_run)
    result = generate_project(config, output_dir, dry_run=not should_write)

    if not result.success:
        console.print("[red]✗ Generation failed[/red]")
        for error in result.errors:
            console.print(f"  [red]• {error}[/red]")
        raise SystemExit(1)

    # Diff mode: compute and display changes
    if diff:
        changes = compute_file_changes(result, output_dir)

        # Filter to only show changed files
        changed = [c for c in changes if c.change_type != FileChangeType.UNCHANGED]

        if not changed:
            console.print("[green]✓ No changes detected - all files are up to date[/green]")
        else:
            console.print("[bold]Changes detected:[/bold]")

            # Show file list with change indicators
            display_change_list(console, changes, show_unchanged=verbose)

            # Show detailed diffs for changed files
            for change in changed:
                display_diff(console, change)

            # Summary
            display_diff_summary(console, changes)

        return

    # Show results (normal or dry-run mode)
    if dry_run:
        console.print("[bold]Files that would be generated:[/bold]\n")
    else:
        console.print("[bold]Generated files:[/bold]\n")

    # Group files by directory
    files_by_dir: dict[str, list[str]] = {}
    for file in result.files:
        dir_name = str(Path(file.path).parent)
        if dir_name == ".":
            dir_name = "(root)"
        if dir_name not in files_by_dir:
            files_by_dir[dir_name] = []
        files_by_dir[dir_name].append(Path(file.path).name)

    for dir_name, files in sorted(files_by_dir.items()):
        console.print(f"  [cyan]{dir_name}/[/cyan]")
        for file_name in sorted(files):
            symbol = "+" if not dry_run else "~"
            console.print(f"    {symbol} {file_name}")

    # Show warnings
    if result.warnings:
        console.print("\n[yellow]Warnings:[/yellow]")
        for warning in result.warnings:
            console.print(f"  [yellow]⚠ {warning}[/yellow]")

    # Summary
    console.print()
    if dry_run:
        console.print(f"[green]✓ Would generate {len(result.files)} files[/green]")
    else:
        console.print(f"[green]✓ Generated {len(result.files)} files[/green]")
        console.print("[dim]State saved to .alie/state.json[/dim]")

    # Next steps
    if not dry_run:
        console.print("\n[bold]Next steps:[/bold]")
        console.print("  1. Review the generated files")
        console.print("  2. Run [cyan]databricks bundle validate -t local[/cyan] to validate")
        console.print("  3. Run [cyan]databricks bundle deploy -t local[/cyan] to deploy")
        console.print("  4. Commit the generated code to git")


if __name__ == "__main__":
    main()
