"""Tests for Start Menu application discovery index."""

from __future__ import annotations

from pathlib import Path

from rei.system.app_index import StartMenuIndex


def test_start_menu_index_discovery_ranking_and_filtering(tmp_path: Path) -> None:
    menu = tmp_path / "StartMenu"
    sub = menu / "Dev"
    sub.mkdir(parents=True)

    vscode_exe = tmp_path / "Code.exe"
    vscode_exe.write_bytes(b"MZ")
    notepad_exe = tmp_path / "notepad.exe"
    notepad_exe.write_bytes(b"MZ")
    uninst_exe = tmp_path / "unins000.exe"
    uninst_exe.write_bytes(b"MZ")
    script_bat = tmp_path / "danger.bat"
    script_bat.write_text("echo hi", encoding="utf-8")

    (sub / "Visual Studio Code.lnk").write_text("lnk1", encoding="utf-8")
    (menu / "Notepad.lnk").write_text("lnk2", encoding="utf-8")
    (sub / "Uninstall Code.lnk").write_text("lnk3", encoding="utf-8")
    (menu / "Danger Script.lnk").write_text("lnk4", encoding="utf-8")
    (menu / "Fallback App.lnk").write_text("lnk5", encoding="utf-8")

    mapping = {
        "Visual Studio Code.lnk": (str(vscode_exe), "--new-window", str(tmp_path)),
        "Notepad.lnk": (str(notepad_exe), "", ""),
        "Uninstall Code.lnk": (str(uninst_exe), "", ""),
        "Danger Script.lnk": (str(script_bat), "", ""),
        "Fallback App.lnk": None,
    }

    idx = StartMenuIndex(
        search_dirs=[menu],
        lnk_resolver=lambda p: mapping[p.name],
        include_registry=False,
    )
    apps = idx.list_apps()
    names = {a.name for a in apps}
    assert "Visual Studio Code" in names
    assert "Notepad" in names
    assert "Fallback App" in names
    # Uninstallers and non-exe/lnk scripts are excluded
    assert "Uninstall Code" not in names
    assert "Danger Script" not in names

    # Exact & partial search
    assert idx.resolve("notepad") is not None
    assert idx.resolve("notepad").target_path == str(notepad_exe)  # type: ignore[union-attr]
    assert idx.resolve("vs") is None  # not a substring of "visual studio code"
    assert idx.resolve("code") is not None
    # Because Visual Studio Code shortcut has arguments, resolve_target returns the .lnk
    assert idx.resolve_target("visual studio code") == str(sub / "Visual Studio Code.lnk")
    assert idx.resolve_target("notepad") == str(notepad_exe)
    assert idx.resolve_target("nonexistent-app-xyz") is None
