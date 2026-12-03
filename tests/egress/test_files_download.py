from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from rei.audit.writer import AuditLogWriter
from rei.capabilities.builtin.files import DownloadFileArgs, files_download_handler, set_egress_gate
from rei.egress.gate import EgressBlockedError, EgressGate
from rei.egress.socket_guard import install_socket_guard
from rei.policy.config import (
    DefaultsConfig,
    DisabledConfig,
    EgressHostConfig,
    PolicyConfig,
    PreauthoriseConfig,
    UrlPolicyConfig,
)
from rei.policy.schemas import PrivacyMode


def _make_gate(
    tmp_path: Path,
    *,
    mode: PrivacyMode = PrivacyMode.LOCAL_PLUS_WEB,
    allowed_host: str = "files.example.com",
) -> tuple[EgressGate, AuditLogWriter]:
    config = PolicyConfig(
        version="1",
        defaults=DefaultsConfig(confirm_timeout_s=30, voice_confirm_window_s=10, max_intents_per_turn=3),
        rate_limits={},
        preauthorise=PreauthoriseConfig(allowed=[]),
        disabled=DisabledConfig(capabilities=[]),
        url_policy=UrlPolicyConfig(
            schemes=["https"],
            blocked_tlds=["zip", "mov"],
            blocked_hosts_file="",
            max_length=2048,
            blocked_hosts=["evil.example.com"],
        ),
        egress={
            "hosts": {
                allowed_host: EgressHostConfig(modes=["local_plus_web", "cloud_assisted"], purpose="downloads")
            }
        },
    )
    audit = AuditLogWriter(tmp_path / "audit.jsonl")
    return EgressGate(config, mode, audit=audit), audit


def test_files_download_requires_egress_gate() -> None:
    set_egress_gate(None)
    with pytest.raises(ValueError, match="EgressGate not initialized"):
        files_download_handler(
            DownloadFileArgs.model_validate({"url": "https://files.example.com/a.txt", "name": "a.txt"})
        )


def test_files_download_blocked_in_local_only_and_unallowlisted_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    gate_local, _ = _make_gate(tmp_path, mode=PrivacyMode.LOCAL_ONLY)
    set_egress_gate(gate_local)
    try:
        with pytest.raises(EgressBlockedError, match="LOCAL_ONLY"):
            files_download_handler(
                DownloadFileArgs.model_validate({"url": "https://files.example.com/a.txt", "name": "a.txt"})
            )

        gate_web, _ = _make_gate(tmp_path, mode=PrivacyMode.LOCAL_PLUS_WEB)
        set_egress_gate(gate_web)
        with pytest.raises(EgressBlockedError, match="allowlist"):
            files_download_handler(
                DownloadFileArgs.model_validate({"url": "https://other.example.org/a.txt", "name": "a.txt"})
            )
    finally:
        set_egress_gate(None)


def test_files_download_streams_through_egress_with_socket_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    gate, audit = _make_gate(tmp_path, mode=PrivacyMode.LOCAL_PLUS_WEB)
    set_egress_gate(gate)

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://files.example.com/hello.txt"
        return httpx.Response(200, content=b"hello world")

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def client_factory(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    orig_socket = socket.socket
    install_socket_guard()
    try:
        with patch("httpx.Client", side_effect=client_factory):
            res = files_download_handler(
                DownloadFileArgs.model_validate({"url": "https://files.example.com/hello.txt", "name": "hello.txt"})
            )
    finally:
        socket.socket = orig_socket  # type: ignore
        set_egress_gate(None)

    target = tmp_path / "Downloads" / "hello.txt"
    assert res["status"] == "success"
    assert Path(res["file"]) == target.resolve()
    assert target.read_bytes() == b"hello world"
    records = audit.read_recent(10)
    assert len(records) == 1
    assert records[0]["event"] == "egress_download"
    assert records[0]["destination"] == "files.example.com"
    assert records[0]["bytes"] == 11


def test_files_download_blocks_unsafe_redirect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    gate, _ = _make_gate(tmp_path, mode=PrivacyMode.LOCAL_PLUS_WEB)
    set_egress_gate(gate)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://untrusted.example.org/payload"})

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def client_factory(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    try:
        with patch("httpx.Client", side_effect=client_factory):
            with pytest.raises(EgressBlockedError, match="allowlist"):
                files_download_handler(
                    DownloadFileArgs.model_validate({"url": "https://files.example.com/redir.txt", "name": "redir.txt"})
                )
    finally:
        set_egress_gate(None)


def test_files_capability_does_not_import_httpx() -> None:
    import ast

    source = Path("src/rei/capabilities/builtin/files.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imports = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert "httpx" not in imports
