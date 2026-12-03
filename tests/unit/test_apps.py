import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rei.capabilities.builtin import apps as apps_mod
from rei.capabilities.builtin.apps import (
    CloseAppArgs,
    OpenAppArgs,
    apps_close_handler,
    apps_open_handler,
    clear_tracked_pids,
    get_tracked_pids,
    set_app_resolver,
    track_launched_pid,
)


def setup_function() -> None:
    clear_tracked_pids()
    set_app_resolver(None)


def teardown_function() -> None:
    clear_tracked_pids()
    set_app_resolver(None)


def test_apps_open_tracks_pid_and_uses_resolver() -> None:
    set_app_resolver(lambda name: "C:\\Tools\\custom.exe" if name == "Custom App" else None)
    with (
        patch("subprocess.Popen", return_value=SimpleNamespace(pid=4242)) as popen_mock,
        patch("rei.capabilities.builtin._win_input.note_launch") as note_mock,
    ):
        res = apps_open_handler(OpenAppArgs(app="Custom App"))

    popen_mock.assert_called_once_with(["C:\\Tools\\custom.exe"])
    note_mock.assert_called_once_with(4242)
    assert res["status"] == "success"
    assert res["pid"] == 4242
    assert get_tracked_pids("custom app") == [4242]


def test_apps_close_requires_tracked_instance() -> None:
    with pytest.raises(ValueError, match="No tracked running instance"):
        apps_close_handler(CloseAppArgs(app="notepad"))


def test_apps_close_sends_polite_wm_close_first_without_terminate() -> None:
    track_launched_pid("notepad", 9001)
    with (
        patch.object(apps_mod, "_is_pid_alive", return_value=True),
        patch.object(apps_mod, "_find_windows_for_pids", return_value=[111, 222]) as find_mock,
        patch.object(apps_mod, "_post_wm_close", return_value=True) as wm_close_mock,
        patch.object(apps_mod, "_wait_pid_exit", return_value=True),
        patch.object(apps_mod, "_terminate_pid") as term_mock,
    ):
        res = apps_close_handler(CloseAppArgs(app="notepad"))

    find_mock.assert_called_once_with({9001})
    assert wm_close_mock.call_count == 2
    term_mock.assert_not_called()
    assert res["status"] == "success"
    assert res["action"] == "wm_close"
    assert res["wm_close_windows"] == 2
    assert get_tracked_pids("notepad") == []


def test_apps_close_falls_back_to_win32_terminate_after_wm_close_timeout() -> None:
    track_launched_pid("notepad", 9002)
    with (
        patch.object(apps_mod, "_is_pid_alive", return_value=True),
        patch.object(apps_mod, "_find_windows_for_pids", return_value=[333]),
        patch.object(apps_mod, "_post_wm_close", return_value=True) as wm_close_mock,
        patch.object(apps_mod, "_wait_pid_exit", return_value=False),
        patch.object(apps_mod, "_terminate_pid", return_value=True) as term_mock,
    ):
        res = apps_close_handler(CloseAppArgs(app="notepad"), polite_timeout_s=0.01)

    wm_close_mock.assert_called_once_with(333)
    term_mock.assert_called_once_with(9002)
    assert res["action"] == "terminated_after_wm_close"
    assert res["terminated_pids"] == [9002]
    assert get_tracked_pids("notepad") == []


def test_apps_close_handles_already_exited_pid() -> None:
    track_launched_pid("calculator", 9003)
    with patch.object(apps_mod, "_is_pid_alive", return_value=False):
        res = apps_close_handler(CloseAppArgs(app="calculator"))
    assert res["action"] == "already_exited"
    assert get_tracked_pids("calculator") == []


def test_apps_close_has_no_subprocess_or_taskkill() -> None:
    source = Path("src/rei/capabilities/builtin/apps.py").read_text(encoding="utf-8")
    assert "taskkill" not in source.lower()
    tree = ast.parse(source)
    close_fn = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "apps_close_handler"
    )
    for node in ast.walk(close_fn):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise AssertionError("apps_close_handler must not import subprocess")
