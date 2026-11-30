"""Read-only system snapshot explaining why this Mac will or will not sleep.

``clamshell diagnose`` answers what the logs cannot: at the moment of the
question, is sleep disabled, who holds a power assertion, is the lid shut, is an
external display attached, is the watcher alive, and do the menu and the
terminal run the same code. Every probe here is a read: no helper calls, no
state writes, no privileges.
"""

from __future__ import annotations

import plistlib
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import clamshell_core as core
import clamshell_sleep as sleep
from clamshell_core import PMSET
from clamshell_core import parse_timer_job as parse_job
from clamshell_probe_parse import (
    launcher_dir,
    parse_assertions,
    parse_power_settings,
    tail_lines,
    version_of,
)

APP_INFO_PLIST = Path("/Applications/Clamshell.app/Contents/Info.plist")
WATCHER_LOG = Path.home() / "Library/Logs/clamshell.log"
HELPER_LOG = Path("/var/log/clamshell-helper.log")


@dataclass(frozen=True)
class DiagnosticReport:
    """One read-only snapshot of everything that gates sleep."""

    running_from: str
    running_version: str | None
    support_version: str | None
    lib_version: str | None
    app_version: str | None
    menu_target: str
    cli_target: str
    version_skew: bool
    unused_copy: str | None
    sleep_disabled: bool
    system_owners: tuple[str, ...]
    system_markers: tuple[str, ...]
    display_owners: tuple[str, ...]
    power_settings: dict[str, str]
    lid_closed: bool | None
    external_display: bool | None
    watcher_pid: int | None
    watcher_status: int | None
    state: core.TimerState
    helper_installed: bool
    sudoers_rule_installed: bool
    watcher_log: tuple[str, ...]
    helper_log: tuple[str, ...]


def _run(*argv: str) -> str:
    """stdout of a read-only command, empty when it is unavailable."""
    return sleep.capture(list(argv))


def app_version(path: Path | None = None) -> str | None:
    """``CFBundleShortVersionString`` of the installed menu bar app.

    The default is resolved at call time so the module constant stays the
    single knob for where the bundle lives.
    """
    target = APP_INFO_PLIST if path is None else path
    try:
        with target.open("rb") as handle:
            payload = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException):
        return None
    value = payload.get("CFBundleShortVersionString")
    return str(value) if isinstance(value, str) else None


def _unused_copy(
    menu_dir: Path | None,
    cli_dir: Path | None,
    support_version: str | None,
    lib_version: str | None,
) -> str | None:
    """Name an installed copy that neither launcher actually runs."""
    used = {menu_dir, cli_dir}
    if lib_version is not None and core.LIB_DIR not in used:
        return "lib"
    if support_version is not None and core.SUPPORT_DIR not in used:
        return "support"
    return None


def collect() -> DiagnosticReport:
    """Gather every read-only fact that explains the current sleep state."""
    menu_path = core.SUPPORT_DIR / "clamshell"
    if not menu_path.is_file():
        menu_path = core.CLI_PATH
    system, markers, display = parse_assertions(_run(str(PMSET), "-g", "assertions"))
    pid, status = parse_job(_run("/bin/launchctl", "list"))
    support_version = version_of(core.SUPPORT_DIR)
    lib_version = version_of(core.LIB_DIR)
    menu_dir = launcher_dir(menu_path) or menu_path.parent
    cli_dir = launcher_dir(core.CLI_PATH)
    menu_version = version_of(menu_dir)
    cli_version = version_of(cli_dir) if cli_dir is not None else None
    return DiagnosticReport(
        running_from=str(core.MODULE_DIR),
        running_version=core.VERSION,
        support_version=support_version,
        lib_version=lib_version,
        app_version=app_version(),
        menu_target=str(menu_path),
        cli_target=str(core.CLI_PATH),
        version_skew=bool(menu_version and cli_version and menu_version != cli_version),
        unused_copy=_unused_copy(menu_dir, cli_dir, support_version, lib_version),
        sleep_disabled=core.sleep_disabled(),
        system_owners=system,
        system_markers=markers,
        display_owners=display,
        power_settings=parse_power_settings(_run(str(PMSET), "-g")),
        lid_closed=sleep.parse_lid_closed(
            _run(sleep.IOREG, "-r", "-k", "AppleClamshellState", "-d", "1")
        ),
        external_display=sleep.parse_external_display(
            _run(sleep.SYSTEM_PROFILER, "-json", "SPDisplaysDataType")
        ),
        watcher_pid=pid,
        watcher_status=status,
        state=core.read_state(),
        helper_installed=core.HELPER_PATH.is_file(),
        sudoers_rule_installed=core.SUDOERS_PATH.exists(),
        watcher_log=tail_lines(WATCHER_LOG),
        helper_log=tail_lines(HELPER_LOG),
    )


def _remaining_seconds(state: core.TimerState) -> int | None:
    if state.deadline is None:
        return None
    return max(0, state.deadline - int(time.time()))


def verdict(report: DiagnosticReport) -> str:
    """One actionable line summarising what blocks sleep right now."""
    notes: list[str] = []
    if report.sleep_disabled:
        if report.watcher_pid is None:
            notes.append(
                "sleep is disabled with no live watcher: "
                "run 'clamshell off' (or 'reconcile') now"
            )
        else:
            remaining = _remaining_seconds(report.state)
            when = (
                f"restores in {core.format_span(remaining)}"
                if remaining is not None
                else "no deadline"
            )
            notes.append(f"live session: watcher pid {report.watcher_pid}, {when}")
    else:
        holders = list(report.system_owners) or [
            f"{marker} (summary)" for marker in report.system_markers
        ]
        if holders:
            notes.append("sleep is allowed but held by: " + "; ".join(holders[:3]))
        elif report.lid_closed and report.external_display is False:
            notes.append(
                "nothing holds sleep and the lid is shut: "
                "'clamshell off' now also forces sleep"
            )
        else:
            notes.append("sleep is allowed and nothing holds it")
    if report.watcher_pid is None and report.watcher_status not in (None, 0):
        notes.append(f"the watcher last exited with status {report.watcher_status}")
    if report.version_skew:
        notes.append(
            "the menu and the terminal run different versions; reinstall to sync"
        )
    return " | ".join(notes) if notes else "healthy"


def _state_line(report: DiagnosticReport) -> str:
    deadline = report.state.deadline
    if deadline is None:
        trigger = "no deadline"
    else:
        remaining = deadline - int(time.time())
        trigger = (
            f"in {core.format_span(remaining)}"
            if remaining > 0
            else f"passed {core.format_span(-remaining)} ago"
        )
    floor = f"floor {report.state.floor}%" if report.state.floor else "no floor"
    return f"{trigger}, {floor}, watching={report.state.watching}"


def render(report: DiagnosticReport) -> str:
    """Human-readable multi-line rendering, ending with the verdict."""
    yes_no = {True: "yes", False: "no", None: "unknown"}
    versions = (
        f"running {report.running_version} from {report.running_from}; "
        f"support {report.support_version}; lib {report.lib_version}; "
        f"app {report.app_version}"
    )
    lines = [
        f"sleep disabled: {'yes' if report.sleep_disabled else 'no'}",
        f"lid: {yes_no[report.lid_closed]}   "
        f"external display: {yes_no[report.external_display]}",
        f"watcher: pid {report.watcher_pid}   last status {report.watcher_status}",
        f"session state: {_state_line(report)}",
        f"helper: {'installed' if report.helper_installed else 'MISSING'}   "
        f"sudoers rule: {'installed' if report.sudoers_rule_installed else 'MISSING'}",
        f"installs: {versions}",
        f"menu runs: {report.menu_target}   terminal runs: {report.cli_target}",
    ]
    if report.unused_copy is not None:
        lines.append(f"note: the '{report.unused_copy}' copy is not used by either")
    if report.system_owners:
        lines.append("system assertion owners:")
        lines.extend(f"  {owner}" for owner in report.system_owners)
    if report.system_markers:
        lines.append("summary-only holders: " + ", ".join(report.system_markers))
    if report.display_owners:
        lines.append("display assertion owners:")
        lines.extend(f"  {owner}" for owner in report.display_owners)
    if report.power_settings:
        settings = "  ".join(f"{k}={v}" for k, v in report.power_settings.items())
        lines.append(f"power settings: {settings}")
    if report.watcher_log:
        lines.append(f"watcher log tail ({WATCHER_LOG}):")
        lines.extend(f"  {entry}" for entry in report.watcher_log)
    if report.helper_log:
        lines.append(f"helper log tail ({HELPER_LOG}):")
        lines.extend(f"  {entry}" for entry in report.helper_log)
    lines.append(f"verdict: {verdict(report)}")
    return "\n".join(lines)


def as_json(report: DiagnosticReport) -> dict:
    """Plain dataclass view of the report for ``--json`` output."""
    return asdict(report)
