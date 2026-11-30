"""Pure text parsers for the read-only probes behind ``clamshell diagnose``.

These turn command output (``pmset``, ``launchctl``, launcher shell scripts,
log files, ``VERSION`` markers) into report values without touching the system
themselves, so every function here is testable on fixture strings.
"""

from __future__ import annotations

import re
from pathlib import Path

#: A short tail keeps the report useful without dumping megabytes of history.
LOG_TAIL_LINES = 8
SYSTEM_MARKERS = (
    "PreventSystemSleep",
    "PreventUserIdleSystemSleep",
    "SleepIsDisabled",
)
DISPLAY_MARKERS = ("PreventUserIdleDisplaySleep",)
POWER_KEYS = ("sleep", "displaysleep", "disksleep", "hibernatemode", "lowpowermode")
#: ``pmset`` summary and power lines are exactly ``name value`` pairs.
_NAME_VALUE_FIELDS = 2
_ZERO_COUNT = "0"
_OWNER_BLOCK = "Listed by owning process:"
_SUMMARY_BLOCK = "Assertion status system-wide:"
_KERNEL_BLOCK = "Kernel Assertions"
_CLI_ENTRY_RE = re.compile(r'"([^"]*clamshell_cli\.py)"')


def version_of(directory: Path) -> str | None:
    """Installed ``VERSION`` marker of a module directory, or None if absent."""
    try:
        value = (directory / "VERSION").read_text().strip()
    except OSError:
        return None
    return value or None


def launcher_dir(launcher: Path) -> Path | None:
    """Module directory a shell launcher execs, if it can be discovered.

    Both install layouts write ``exec <python> "<dir>/clamshell_cli.py"``; the
    quoted entry path is what the terminal really runs, so an orphaned copy is
    not mistaken for a version skew.
    """
    try:
        text = launcher.read_text()
    except OSError:
        return None
    match = _CLI_ENTRY_RE.search(text)
    return Path(match.group(1)).parent if match else None


def parse_assertions(
    text: str,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Split ``pmset -g assertions`` into (system owners, markers, display).

    *owners* are lines of the ``Listed by owning process:`` block holding the
    respective kind of assertion; *markers* are summary lines whose count is
    non-zero. A holder can appear only in the summary, so the verdict needs
    both views.

    Returns:
        ``(system_owner_lines, system_marker_names, display_owner_lines)``;
        empty tuples when the text is not an assertions report.
    """
    lines = text.splitlines()
    owners_start = _block_line(lines, _OWNER_BLOCK)
    summary_start = _block_line(lines, _SUMMARY_BLOCK)
    owner_lines: list[str] = []
    if owners_start is not None:
        for line in lines[owners_start + 1 :]:
            if _KERNEL_BLOCK in line:
                break
            owner_lines.append(line.strip())
    markers: list[str] = []
    if summary_start is not None:
        limit = owners_start if owners_start is not None else len(lines)
        for line in lines[summary_start + 1 : limit]:
            parts = line.split()
            if (
                len(parts) == _NAME_VALUE_FIELDS
                and parts[1].isdigit()
                and parts[1] != _ZERO_COUNT
            ):
                markers.append(parts[0])
    system = tuple(o for o in owner_lines if any(m in o for m in SYSTEM_MARKERS))
    display = tuple(o for o in owner_lines if any(m in o for m in DISPLAY_MARKERS))
    system_markers = tuple(m for m in markers if m in SYSTEM_MARKERS)
    return system, system_markers, display


def _block_line(lines: list[str], marker: str) -> int | None:
    for index, line in enumerate(lines):
        if marker in line:
            return index
    return None


def parse_power_settings(text: str) -> dict[str, str]:
    """Allowlisted ``key value`` lines out of ``pmset -g`` output.

    Only known keys are kept so the report stays stable across macOS releases
    that add settings.
    """
    settings: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == _NAME_VALUE_FIELDS and parts[0] in POWER_KEYS:
            settings[parts[0]] = parts[1]
    return settings


def tail_lines(path: Path, count: int = LOG_TAIL_LINES) -> tuple[str, ...]:
    """Last ``count`` lines of a log file, empty when it cannot be read."""
    try:
        with path.open() as handle:
            return tuple(handle.read().splitlines()[-count:])
    except OSError:
        return ()
