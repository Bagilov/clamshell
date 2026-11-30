"""Tests that the installer payload is complete.

The 0.6.0 package shipped a hand-written module list that missed the three new
modules, so the installed CLI died on import. These tests keep the payload and
the import graph in sync.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

_IMPORT_RE = re.compile(r"^(?:import|from) (clamshell_[a-z_]+)", re.M)
_GLOBBED_INSTALL_RE = re.compile(r'"\$REPO_DIR"/clamshell_\*\.py')


def _reachable_modules(entry: str) -> set[str]:
    """Every local module imported, directly or transitively, from ``entry``."""
    seen: set[str] = set()
    pending = [entry]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        source = REPO / f"{name}.py"
        if not source.is_file():
            pytest.fail(f"{name} is imported by the CLI but has no file")
        pending.extend(_IMPORT_RE.findall(source.read_text()))
    return seen


def test_package_stages_every_cli_module() -> None:
    script = (REPO / "package.sh").read_text()
    globbed = _GLOBBED_INSTALL_RE.search(script) is not None
    staged = set(re.findall(r'"\$REPO_DIR/(clamshell_[a-z_]+\.py)"', script))
    for module in sorted(_reachable_modules("clamshell_cli")):
        assert globbed or f"{module}.py" in staged, (
            f"package.sh does not stage {module}.py into the payload"
        )


def test_package_stages_version_marker() -> None:
    """The lib payload needs the VERSION file or diagnose cannot see it."""
    script = (REPO / "package.sh").read_text()
    assert '"$PAYLOAD/usr/local/lib/clamshell/VERSION"' in script


def test_package_stages_timer_and_helper() -> None:
    """The watcher and the helper are payload files with modes that matter."""
    script = (REPO / "package.sh").read_text()
    assert 'install -m 755 "$REPO_DIR/clamshell_timer.sh"' in script
    assert (
        'install -m 755 "$REPO_DIR/clamshell_helper.sh" '
        '"$PAYLOAD/usr/local/sbin/clamshell-helper"' in script
    )
