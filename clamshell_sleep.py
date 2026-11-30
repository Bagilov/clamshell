"""Lid-aware sleep decisions shared by the CLI and the diagnostics report.

macOS acts on a closed lid when the lid *event* arrives, not when a standing
ban is lifted: after ``pmset disablesleep 0`` the machine keeps idling awake
under a lid that has not moved since the session started. These helpers make
the missing nudge deliberately, and fail-safe: an unknown lid or display state
never forces sleep, because putting a monitor-attached Mac to sleep is far
worse than leaving a lid-shut session awake.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Sequence

from clamshell_core import PMSET, ClamshellError, run

IOREG = "/usr/sbin/ioreg"
SYSTEM_PROFILER = "/usr/sbin/system_profiler"
#: Pause between lifting the sleep ban and requesting sleep, so the flag
#: change is registered before the system reacts to the lid.
SETTLE_SECONDS = 1.0

_LID_RE = re.compile(r'"AppleClamshellState"\s*=\s*(Yes|No)')


def capture(argv: Sequence[str], timeout: float = 30.0) -> str:
    """Return stdout of a read-only probe, or empty text when unusable.

    Sleep decisions must never crash on a missing or hung helper binary; an
    empty answer reads as "unknown" to every parser, and unknown is fail-safe.
    """
    try:
        return run(argv, check=False, timeout=timeout).stdout
    except (ClamshellError, OSError):
        return ""


def parse_lid_closed(text: str) -> bool | None:
    """Extract ``AppleClamshellState`` from ``ioreg`` output.

    Args:
        text: Raw ``ioreg -r -k AppleClamshellState`` output.

    Returns:
        ``True`` for a shut lid, ``False`` for an open one, ``None`` when the
        key is absent or unreadable.
    """
    match = _LID_RE.search(text)
    return None if match is None else match.group(1) == "Yes"


def lid_closed() -> bool:
    """Whether the lid is shut; an unreadable state counts as open."""
    text = capture([IOREG, "-r", "-k", "AppleClamshellState", "-d", "1"])
    return parse_lid_closed(text) is True


def parse_external_display(text: str) -> bool | None:
    """Whether the display report lists a panel beyond the built-in one.

    Args:
        text: ``system_profiler -json SPDisplaysDataType`` output. The JSON
            keys are locale-stable, unlike the human-readable text.

    Returns:
        ``True`` when an external display is listed, ``False`` for the
        built-in panel alone, ``None`` when the report is empty or unparseable
        — callers must treat ``None`` as "attached" and not force sleep.
    """
    if not text.strip():
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or "SPDisplaysDataType" not in payload:
        return None
    report = json.dumps(payload)
    total = report.count("spdisplays_connection_type")
    internal = report.count("spdisplays_internal")
    if total == 0:
        return None
    return total > internal


def external_display_attached() -> bool:
    """Whether something other than the built-in panel is driven.

    Unknown counts as attached: it is better to leave a lid-shut session awake
    than to sleep a Mac the user is working on through an external display.
    Mirrors the watcher shell script's fail-safe.
    """
    text = capture([SYSTEM_PROFILER, "-json", "SPDisplaysDataType"])
    return parse_external_display(text) is not False


def sleep_now() -> None:
    """Ask macOS to sleep immediately.

    Unlike ``disablesleep``, this needs no root.

    Raises:
        ClamshellError: If ``pmset`` refuses the request.
    """
    run([str(PMSET), "sleepnow"])


def sleep_if_lid_shut() -> bool:
    """Force sleep when a just-ended session sat under a closed lid.

    Returns:
        ``True`` when a sleep was requested: lid shut and no external display
        (an unknown display state counts as external, so nothing is forced).
    """
    if not lid_closed():
        return False
    if external_display_attached():
        return False
    time.sleep(SETTLE_SECONDS)
    sleep_now()
    return True
