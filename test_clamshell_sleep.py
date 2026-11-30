"""Tests for the lid-aware sleep decisions in clamshell_sleep.

The probes are stubbed, so no real lid, display list or pmset call is touched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import clamshell_sleep as sleepmod

LID_YES = '"AppleClamshellState" = Yes'
LID_NO = '"AppleClamshellState" = No'
_INTERNAL = {"spdisplays_connection_type": "spdisplays_internal"}
_EXTERNAL = {"spdisplays_connection_type": "spdisplays_displayport"}
INTERNAL_ONLY = json.dumps({"SPDisplaysDataType": [{"spdisplays_ndrvs": [_INTERNAL]}]})
WITH_EXTERNAL = json.dumps(
    {"SPDisplaysDataType": [{"spdisplays_ndrvs": [_INTERNAL, _EXTERNAL]}]}
)


def _stub_capture(monkeypatch: pytest.MonkeyPatch, answers: dict[str, str]) -> None:
    def capture(argv: list[str], timeout: float = 30.0) -> str:
        joined = " ".join(argv)
        for key, answer in answers.items():
            if key in joined:
                return answer
        return ""

    monkeypatch.setattr(sleepmod, "capture", capture)


def test_parse_lid_closed_reads_yes_no_and_unknown() -> None:
    assert sleepmod.parse_lid_closed(LID_YES) is True
    assert sleepmod.parse_lid_closed(LID_NO) is False
    assert sleepmod.parse_lid_closed("") is None
    assert sleepmod.parse_lid_closed("garbage") is None


def test_parse_external_display_counts_panels() -> None:
    assert sleepmod.parse_external_display(INTERNAL_ONLY) is False
    assert sleepmod.parse_external_display(WITH_EXTERNAL) is True


@pytest.mark.parametrize("text", ["", "   ", "not json", "{}", "[]"])
def test_parse_external_display_unknown_shapes(text: str) -> None:
    assert sleepmod.parse_external_display(text) is None


def test_lid_closed_is_fail_safe_on_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_capture(monkeypatch, {})
    assert sleepmod.lid_closed() is False
    _stub_capture(monkeypatch, {"ioreg": LID_YES})
    assert sleepmod.lid_closed() is True


def test_external_display_unknown_counts_as_attached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_capture(monkeypatch, {"system_profiler": INTERNAL_ONLY})
    assert sleepmod.external_display_attached() is False
    _stub_capture(monkeypatch, {})
    assert sleepmod.external_display_attached() is True


def test_sleep_now_calls_pmset_without_sudo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(sleepmod, "run", lambda argv, **k: calls.append(list(argv)))
    sleepmod.sleep_now()
    assert calls == [[str(sleepmod.PMSET), "sleepnow"]]
    assert "sudo" not in calls[0]


def test_sleep_if_lid_shut_forces_only_in_the_clamshell_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forced: list[bool] = []
    monkeypatch.setattr(sleepmod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(sleepmod, "lid_closed", lambda: True)
    monkeypatch.setattr(sleepmod, "external_display_attached", lambda: False)
    monkeypatch.setattr(sleepmod, "sleep_now", lambda: forced.append(True))
    assert sleepmod.sleep_if_lid_shut() is True
    assert forced == [True]


@pytest.mark.parametrize(
    ("lid", "external"),
    [(False, False), (True, True), (False, True)],
)
def test_sleep_if_lid_shut_holds_back(
    monkeypatch: pytest.MonkeyPatch, lid: bool, external: bool
) -> None:
    monkeypatch.setattr(sleepmod, "lid_closed", lambda: lid)
    monkeypatch.setattr(sleepmod, "external_display_attached", lambda: external)
    monkeypatch.setattr(
        sleepmod, "sleep_now", lambda: pytest.fail("sleep must not be forced")
    )
    assert sleepmod.sleep_if_lid_shut() is False
