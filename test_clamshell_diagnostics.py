"""Tests for the read-only diagnostics behind ``clamshell diagnose``.

Every probe is faked: the suite never touches pmset, launchctl, ioreg or the
real install directories, and the fail-safe paths (unreadable command output)
are asserted explicitly.
"""

from __future__ import annotations

import json
import plistlib
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import clamshell_core as core
import clamshell_diagnostics as diag

ASSERTIONS_REPORT = """Assertion status system-wide:
   BackgroundTask                 0
   PreventUserIdleDisplaySleep    1
   PreventSystemSleep             0
   PreventUserIdleSystemSleep     1
Listed by owning process:
   pid 100(powerd): [0000] 01:00:00 PreventUserIdleSystemSleep named: "Powerd"
   pid 777(KeepingYouAwake): [0001] 02:00:00 PreventUserIdleSystemSleep named: "CYA"
   pid 100(powerd): [0002] 00:10:00 PreventUserIdleDisplaySleep named: "display"
Kernel Assertions: 0x104=USB
   id=506  level=255 0x100=MAGICWAKE description=x owner=y
"""

SYSTEM_OWNER_ROWS = 2
DISPLAY_OWNER_ROWS = 1
LIVE_PID = 42
DEAD_STATUS = 3


def _report(**overrides: object) -> diag.DiagnosticReport:
    fields: dict[str, object] = {
        "running_from": "/x",
        "running_version": "0.6.0",
        "support_version": "0.6.0",
        "lib_version": "0.6.0",
        "app_version": "0.6.0",
        "menu_target": "/x/clamshell",
        "cli_target": "/x/clamshell",
        "version_skew": False,
        "unused_copy": None,
        "sleep_disabled": False,
        "system_owners": (),
        "system_markers": (),
        "display_owners": (),
        "power_settings": {},
        "lid_closed": None,
        "external_display": None,
        "watcher_pid": None,
        "watcher_status": None,
        "state": core.TimerState(deadline=None, floor=0, watching=False),
        "helper_installed": True,
        "sudoers_rule_installed": True,
        "watcher_log": (),
        "helper_log": (),
    }
    fields.update(overrides)
    return diag.DiagnosticReport(**fields)


def test_parse_assertions_splits_owners_markers_and_display() -> None:
    system, _markers, display = diag.parse_assertions(ASSERTIONS_REPORT)
    assert any("KeepingYouAwake" in line for line in system)
    assert len(system) == SYSTEM_OWNER_ROWS
    assert len(display) == DISPLAY_OWNER_ROWS


def test_parse_assertion_markers_keep_only_system_kinds() -> None:
    _system, markers, _display = diag.parse_assertions(ASSERTIONS_REPORT)
    assert markers == ("PreventUserIdleSystemSleep",)


@pytest.mark.parametrize("text", ["", "nonsense", "Assertion status system-wide:"])
def test_parse_assertions_tolerates_missing_blocks(text: str) -> None:
    assert diag.parse_assertions(text) == ((), (), ())


def test_parse_power_settings_keeps_allowlisted_keys() -> None:
    text = " sleep 1\n displaysleep 10\n wombat 5\n\nbroken line here\n"
    assert diag.parse_power_settings(text) == {"sleep": "1", "displaysleep": "10"}


def test_version_of_and_app_version(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text("0.6.0\n")
    assert diag.version_of(tmp_path) == "0.6.0"
    assert diag.version_of(tmp_path / "absent") is None
    plist = tmp_path / "Info.plist"
    with plist.open("wb") as handle:
        plistlib.dump({"CFBundleShortVersionString": "0.5.0"}, handle)
    assert diag.app_version(plist) == "0.5.0"
    assert diag.app_version(tmp_path / "absent.plist") is None


def test_launcher_dir_finds_the_executed_copy(tmp_path: Path) -> None:
    target = tmp_path / "modules"
    launcher = tmp_path / "clamshell"
    entry = target / "clamshell_cli.py"
    launcher.write_text(f'#!/bin/sh\nexec "/usr/bin/python3" "{entry}" "$@"\n')
    assert diag.launcher_dir(launcher) == target
    assert diag.launcher_dir(tmp_path / "absent") is None
    plain = tmp_path / "plain"
    plain.write_text("#!/bin/sh\nexec /usr/bin/python3 x\n")
    assert diag.launcher_dir(plain) is None


def test_tail_lines_reads_only_the_short_end(tmp_path: Path) -> None:
    log = tmp_path / "a.log"
    log.write_text("\n".join(f"line {i}" for i in range(20)))
    assert diag.tail_lines(log, 3) == ("line 17", "line 18", "line 19")
    assert diag.tail_lines(tmp_path / "absent.log") == ()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Fake install layout and command answers; returns the mutable answers."""
    support = tmp_path / "support"
    lib = tmp_path / "lib"
    support.mkdir()
    lib.mkdir()
    (support / "VERSION").write_text("0.6.0\n")
    (lib / "VERSION").write_text("0.6.0\n")
    (support / "clamshell").write_text(
        f'#!/bin/sh\nexec "/usr/bin/python3" "{support / "clamshell_cli.py"}" "$@"\n'
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cli = bin_dir / "clamshell"
    cli.write_text(
        f'#!/bin/sh\nexec "/usr/bin/python3" "{lib / "clamshell_cli.py"}" "$@"\n'
    )
    monkeypatch.setattr(core, "SUPPORT_DIR", support)
    monkeypatch.setattr(core, "LIB_DIR", lib)
    monkeypatch.setattr(core, "CLI_PATH", cli)
    monkeypatch.setattr(core, "HELPER_PATH", tmp_path / "helper")
    monkeypatch.setattr(core, "SUDOERS_PATH", tmp_path / "sudoers")
    monkeypatch.setattr(diag, "APP_INFO_PLIST", tmp_path / "absent.plist")
    monkeypatch.setattr(diag, "WATCHER_LOG", tmp_path / "watcher.log")
    monkeypatch.setattr(diag, "HELPER_LOG", tmp_path / "helper.log")
    answers: dict[str, str] = {"assertions": "", "pmset": "", "launchctl": ""}

    def fake_run(*argv: str) -> str:
        joined = " ".join(argv)
        if "assertions" in joined:
            return answers["assertions"]
        if "launchctl" in joined:
            return answers["launchctl"]
        if joined.endswith("pmset -g"):
            return answers["pmset"]
        return ""

    monkeypatch.setattr(diag, "_run", fake_run)
    monkeypatch.setattr(core, "sleep_disabled", lambda: answers.get("disabled"))
    return answers


def test_collect_on_a_quiet_machine(world: dict) -> None:
    world["disabled"] = False
    report = diag.collect()
    assert report.sleep_disabled is False
    assert report.watcher_pid is None
    assert report.version_skew is False
    assert report.unused_copy is None
    assert report.app_version is None
    assert report.lid_closed is None
    assert report.helper_installed is False
    assert diag.verdict(report) == "sleep is allowed and nothing holds it"


def test_collect_flags_version_skew_between_active_copies(world: dict) -> None:
    world["disabled"] = False
    (core.LIB_DIR / "VERSION").write_text("0.5.0\n")
    report = diag.collect()
    assert report.lib_version == "0.5.0"
    assert report.version_skew is True
    assert "different versions" in diag.verdict(report)


def test_collect_reports_an_orphan_copy(world: dict) -> None:
    world["disabled"] = False
    (core.CLI_PATH).write_text(
        f'#!/bin/sh\nexec "/usr/bin/python3" "{core.SUPPORT_DIR / "cli.py"}" "$@"\n'
    )
    report = diag.collect()
    assert report.unused_copy == "lib"


def test_collect_flags_a_dead_watcher_with_sleep_disabled(world: dict) -> None:
    world["disabled"] = True
    world["launchctl"] = f"PID\tStatus\tLabel\n-\t{DEAD_STATUS}\t{core.TIMER_LABEL}"
    report = diag.collect()
    assert report.watcher_pid is None
    assert report.watcher_status == DEAD_STATUS
    note = diag.verdict(report)
    assert "no live watcher" in note
    assert f"exited with status {DEAD_STATUS}" in note


def test_collect_describes_a_live_session(world: dict) -> None:
    world["disabled"] = True
    world["launchctl"] = f"PID\tStatus\tLabel\n{LIVE_PID}\t0\t{core.TIMER_LABEL}"
    core.write_state(int(time.time()) + 300, watching=True)
    report = diag.collect()
    assert report.watcher_pid == LIVE_PID
    note = diag.verdict(report)
    assert f"live session: watcher pid {LIVE_PID}" in note
    assert "restores in" in note


def test_collect_names_holders_even_when_sleep_is_allowed(world: dict) -> None:
    world["disabled"] = False
    world["assertions"] = ASSERTIONS_REPORT
    report = diag.collect()
    assert len(report.system_owners) == SYSTEM_OWNER_ROWS
    assert "KeepingYouAwake" in diag.verdict(report)


def test_render_ends_with_the_verdict_and_covers_the_basics(
    world: dict,
) -> None:
    world["disabled"] = True
    world["launchctl"] = f"PID\tStatus\tLabel\n{LIVE_PID}\t0\t{core.TIMER_LABEL}"
    core.write_state(int(time.time()) + 300, watching=True)
    text = diag.render(diag.collect())
    assert text.rstrip().splitlines()[-1].startswith("verdict: live session")
    assert "sleep disabled: yes" in text
    assert f"watcher: pid {LIVE_PID}" in text


def test_as_json_is_serialisable(world: dict) -> None:
    world["disabled"] = False
    payload = json.loads(json.dumps(diag.as_json(diag.collect()), default=str))
    assert payload["sleep_disabled"] is False
    assert payload["state"]["deadline"] is None


def test_verdict_hints_force_sleep_under_a_shut_lid() -> None:
    report = _report(lid_closed=True, external_display=False)
    assert "forces sleep" in diag.verdict(report)
    open_lid = _report(lid_closed=False, external_display=False)
    assert diag.verdict(open_lid) == "sleep is allowed and nothing holds it"
