"""Tests for Python-side Windows Hello authentication and display_name resolution."""

from __future__ import annotations

import pytest

from rei.system.auth import (
    DEFAULT_DISPLAY_NAME,
    AuthResult,
    AuthStatus,
    WindowsHelloAuth,
    _map_unavailable,
    _map_verification_result,
    get_display_name,
)


def test_windows_hello_verified_succeeds() -> None:
    auth = WindowsHelloAuth(
        backend=lambda msg: AuthResult(
            status=AuthStatus.VERIFIED,
            authenticated=True,
            reason=None,
            user_message=f"Verified: {msg}",
        )
    )
    res = auth.verify_sync("Unlock Rei")
    assert res.authenticated is True
    assert res.status == AuthStatus.VERIFIED


@pytest.mark.parametrize(
    "bad_result",
    [
        AuthResult(status=AuthStatus.UNAVAILABLE, authenticated=False, reason="NOT_CONFIGURED", user_message="No PIN"),
        AuthResult(status=AuthStatus.CANCELED, authenticated=False, reason="CANCELED", user_message="Canceled"),
        AuthResult(status=AuthStatus.FAILED, authenticated=False, reason="RETRIES_EXHAUSTED", user_message="Failed"),
        # Even if a buggy backend sets authenticated=True on non-VERIFIED status, fail closed!
        AuthResult(status=AuthStatus.UNAVAILABLE, authenticated=True, reason="BUG", user_message="Bug"),
    ],
)
def test_windows_hello_never_silently_bypasses(bad_result: AuthResult) -> None:
    auth = WindowsHelloAuth(backend=lambda _msg: bad_result)
    res = auth.verify_sync()
    assert res.authenticated is False
    assert res.reason is not None
    assert res.user_message


def test_windows_hello_exception_fails_closed() -> None:
    def boom(_msg: str) -> AuthResult:
        raise RuntimeError("WinRT crashed")

    auth = WindowsHelloAuth(backend=boom)
    res = auth.verify_sync()
    assert res.authenticated is False
    assert res.status == AuthStatus.UNAVAILABLE
    assert res.reason == "AUTH_BACKEND_ERROR"
    assert "WinRT crashed" in res.user_message


@pytest.mark.asyncio
async def test_windows_hello_async_verify() -> None:
    auth = WindowsHelloAuth(
        backend=lambda _msg: AuthResult(
            status=AuthStatus.VERIFIED,
            authenticated=True,
            user_message="Unlocked.",
        )
    )
    res = await auth.verify("Unlock Rei")
    assert res.authenticated is True


def test_winrt_code_mappings() -> None:
    assert _map_unavailable(2).status == AuthStatus.UNAVAILABLE
    assert _map_unavailable(2).authenticated is False
    assert _map_verification_result(0).authenticated is True
    assert _map_verification_result(6).status == AuthStatus.CANCELED
    assert _map_verification_result(5).authenticated is False


def test_get_display_name_resolution_and_default() -> None:
    assert get_display_name() == DEFAULT_DISPLAY_NAME == "Prosun"
    assert get_display_name(settings={"display_name": "Alice"}) == "Alice"
    assert get_display_name(settings={"display_name": "   "}) == "Prosun"

    class _FakeStore:
        def __init__(self, data: dict[str, object]) -> None:
            self.data = data

        def read(self, key: str) -> object:
            return self.data.get(key)

    assert get_display_name(store=_FakeStore({"display_name": {"value": "Bob"}})) == "Bob"
    assert get_display_name(store=_FakeStore({"user_profile": {"name": "Clara"}})) == "Clara"
