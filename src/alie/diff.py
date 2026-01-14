"""Diff computation and display for ALIE.

This module handles:
- Computing file changes between generated and existing files
- Displaying colored unified diffs using Rich
- Summarizing changes for user feedback
"""

from __future__ import annotations

from difflib import unified_diff
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from .models import FileChange, FileChangeType, GenerationResult


def compute_file_changes(
    result: GenerationResult,
    output_dir: Path,
) -> list[FileChange]:
    """Compare generated files with existing files on disk.

    Args:
        result: Generation result with files to compare
        output_dir: Directory where files would be written

    Returns:
        List of FileChange objects describing each file's status
    """
    changes: list[FileChange] = []

    for file in result.files:
        disk_path = output_dir / file.path

        if not disk_path.exists():
            # New file
            changes.append(
                FileChange(
                    path=file.path,
                    change_type=FileChangeType.ADDED,
                    old_content=None,
                    new_content=file.content,
                )
            )
        else:
            # Existing file - compare content
            try:
                existing_content = disk_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                # Binary file or encoding issue, mark as modified
                existing_content = ""

            if existing_content == file.content:
                changes.append(
                    FileChange(
                        path=file.path,
                        change_type=FileChangeType.UNCHANGED,
                        old_content=existing_content,
                        new_content=file.content,
                    )
                )
            else:
                changes.append(
                    FileChange(
                        path=file.path,
                        change_type=FileChangeType.MODIFIED,
                        old_content=existing_content,
                        new_content=file.content,
                    )
                )

    return changes


def generate_unified_diff(
    old_content: str | None,
    new_content: str | None,
    path: str,
    context_lines: int = 3,
) -> str:
    """Generate unified diff string between old and new content.

    Args:
        old_content: Original content (None for new files)
        new_content: New content (None for deleted files)
        path: File path for diff header
        context_lines: Number of context lines around changes

    Returns:
        Unified diff string
    """
    old_lines = (old_content or "").splitlines(keepends=True)
    new_lines = (new_content or "").splitlines(keepends=True)

    # Ensure lines end with newline for proper diff
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"

    diff_lines = unified_diff(
        old_lines,
        new_lines,
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        n=context_lines,
    )

    return "".join(diff_lines)


def get_syntax_lexer(path: str) -> str:
    """Get Rich Syntax lexer based on file extension.

    Args:
        path: File path

    Returns:
        Lexer name for Rich Syntax
    """
    if path.endswith(".sql"):
        return "sql"
    elif path.endswith((".yml", ".yaml")):
        return "yaml"
    elif path.endswith(".py"):
        return "python"
    else:
        return "text"


def display_diff(
    console: Console,
    change: FileChange,
    context_lines: int = 3,
) -> None:
    """Display a single file diff with syntax highlighting.

    Args:
        console: Rich console for output
        change: FileChange to display
        context_lines: Number of context lines around changes
    """
    # Header with change type
    type_colors = {
        FileChangeType.ADDED: "green",
        FileChangeType.MODIFIED: "yellow",
        FileChangeType.DELETED: "red",
        FileChangeType.UNCHANGED: "dim",
    }
    color = type_colors.get(change.change_type, "white")
    status = change.change_type.value

    console.print(f"\n[bold {color}]{change.path}[/bold {color}] ({status})")
    console.print("[dim]" + "─" * 60 + "[/dim]")

    if change.change_type == FileChangeType.ADDED:
        # Show full content for new files (with + prefix)
        lines = (change.new_content or "").splitlines()
        display_lines = lines[:50]  # Limit display
        content = "\n".join(f"+ {line}" for line in display_lines)
        if len(lines) > 50:
            content += f"\n... ({len(lines) - 50} more lines)"

        syntax = Syntax(content, "diff", theme="monokai", line_numbers=False)
        console.print(syntax)

    elif change.change_type == FileChangeType.MODIFIED:
        # Show unified diff
        diff_text = generate_unified_diff(
            change.old_content,
            change.new_content,
            change.path,
            context_lines,
        )

        if diff_text.strip():
            syntax = Syntax(diff_text, "diff", theme="monokai", line_numbers=False)
            console.print(syntax)
        else:
            console.print("[dim]No visible changes (whitespace only?)[/dim]")

    elif change.change_type == FileChangeType.DELETED:
        # Show removed content (with - prefix)
        lines = (change.old_content or "").splitlines()
        display_lines = lines[:50]
        content = "\n".join(f"- {line}" for line in display_lines)
        if len(lines) > 50:
            content += f"\n... ({len(lines) - 50} more lines)"

        syntax = Syntax(content, "diff", theme="monokai", line_numbers=False)
        console.print(syntax)


def display_diff_summary(
    console: Console,
    changes: list[FileChange],
) -> None:
    """Display summary table of all changes.

    Args:
        console: Rich console for output
        changes: List of all file changes
    """
    # Count by type
    counts = {
        FileChangeType.ADDED: 0,
        FileChangeType.MODIFIED: 0,
        FileChangeType.UNCHANGED: 0,
        FileChangeType.DELETED: 0,
    }

    for change in changes:
        counts[change.change_type] += 1

    # Create summary table
    table = Table(show_header=True, header_style="bold")
    table.add_column("Status", style="dim")
    table.add_column("Count", justify="right")

    if counts[FileChangeType.ADDED] > 0:
        table.add_row("[green]Added[/green]", str(counts[FileChangeType.ADDED]))
    if counts[FileChangeType.MODIFIED] > 0:
        table.add_row("[yellow]Modified[/yellow]", str(counts[FileChangeType.MODIFIED]))
    if counts[FileChangeType.UNCHANGED] > 0:
        table.add_row("[dim]Unchanged[/dim]", str(counts[FileChangeType.UNCHANGED]))
    if counts[FileChangeType.DELETED] > 0:
        table.add_row("[red]Deleted[/red]", str(counts[FileChangeType.DELETED]))

    total_changes = counts[FileChangeType.ADDED] + counts[FileChangeType.MODIFIED]
    table.add_row("[bold]Total changes[/bold]", f"[bold]{total_changes}[/bold]")

    console.print("\n")
    console.print(Panel(table, title="Summary", border_style="blue"))


def display_change_list(
    console: Console,
    changes: list[FileChange],
    show_unchanged: bool = False,
) -> None:
    """Display a compact list of all changes with symbols.

    Args:
        console: Rich console for output
        changes: List of all file changes
        show_unchanged: Whether to show unchanged files
    """
    # Group by directory
    by_dir: dict[str, list[FileChange]] = {}
    for change in changes:
        if not show_unchanged and change.change_type == FileChangeType.UNCHANGED:
            continue

        dir_path = str(Path(change.path).parent)
        if dir_path == ".":
            dir_path = "(root)"

        if dir_path not in by_dir:
            by_dir[dir_path] = []
        by_dir[dir_path].append(change)

    # Display grouped changes
    symbols = {
        FileChangeType.ADDED: "[green]+[/green]",
        FileChangeType.MODIFIED: "[yellow]~[/yellow]",
        FileChangeType.UNCHANGED: "[dim]=[/dim]",
        FileChangeType.DELETED: "[red]-[/red]",
    }

    for dir_path in sorted(by_dir.keys()):
        console.print(f"\n  [cyan]{dir_path}/[/cyan]")
        for change in sorted(by_dir[dir_path], key=lambda c: c.path):
            symbol = symbols.get(change.change_type, " ")
            filename = Path(change.path).name
            console.print(f"    {symbol} {filename}")
