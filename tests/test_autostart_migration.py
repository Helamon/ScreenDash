"""Autostart migration from elevated task to user-level execution."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import autostart  # noqa: E402


def test_migrate_elevated_task_to_limited(monkeypatch):
    calls = []
    levels = iter(("highest", "limited"))
    monkeypatch.setattr(autostart, "task_run_level", lambda: next(levels))

    def fake_run(args):
        calls.append(args)
        return 0, "SUCCESS"

    monkeypatch.setattr(autostart, "_run", fake_run)
    assert autostart.migrate_task_to_limited() is True
    assert calls[0][0] == "powershell.exe"
    assert "Schedule.Service" in calls[0][-1]
    assert "RunLevel=0" in calls[0][-1]
    assert "RegisterTaskDefinition" in calls[0][-1]


def test_migrate_skips_limited_or_missing_task(monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "task_exists", lambda: True)
    monkeypatch.setattr(autostart, "_run",
                        lambda args: (calls.append(args) or (0, "<RunLevel>LeastPrivilege</RunLevel>")))
    assert autostart.migrate_task_to_limited() is False
    assert len(calls) == 1 and calls[0][-1] == "/XML"

    calls.clear()
    monkeypatch.setattr(autostart, "task_exists", lambda: False)
    assert autostart.migrate_task_to_limited() is False
    assert calls == []


def test_dry_run_reports_without_modifying(monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "task_exists", lambda: True)
    monkeypatch.setattr(autostart, "_run", lambda args: (calls.append(args) or (0, "<RunLevel>HighestAvailable</RunLevel>")))
    assert autostart.migrate_task_to_limited(dry_run=True) is True
    assert len(calls) == 1 and "/Create" not in " ".join(calls[0])


def test_task_creation_limits_scope_not_runtime(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', r"C:\User's Data\ScreenDash.exe")
    monkeypatch.setattr(autostart, '_run', lambda args: (calls.append(args) or (0, '')))
    assert autostart._enable_task()
    script = calls[0][-1]
    assert "ExecutionTimeLimit='PT0S'" in script and 'RunLevel=0' in script
    assert 'StopIfGoingOnBatteries=$false' in script and 'DisallowStartIfOnBatteries=$false' in script
    assert 'Triggers.Create(9)' in script and '$trigger.UserId=$user' in script
    assert r"$a.Path='C:\User''s Data\ScreenDash.exe'" in script


def test_no_duplicate_run_key_when_task_delete_fails(monkeypatch):
    monkeypatch.setattr(autostart, 'is_admin', lambda: False)
    monkeypatch.setattr(autostart, '_disable_task', lambda: False)
    monkeypatch.setattr(autostart, '_enable_run', lambda: True)
    assert not autostart.enable()
