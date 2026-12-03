"""Python-side Windows Hello authentication via WinRT UserConsentVerifier."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)

DEFAULT_DISPLAY_NAME = "Prosun"

# WinRT Windows.Security.Credentials.UI.UserConsentVerifierAvailability
_AVAIL_AVAILABLE = 0
_AVAIL_DEVICE_NOT_PRESENT = 1
_AVAIL_NOT_CONFIGURED = 2
_AVAIL_DISABLED_BY_POLICY = 3
_AVAIL_DEVICE_BUSY = 4

# WinRT Windows.Security.Credentials.UI.UserConsentVerificationResult
_VERIFY_VERIFIED = 0
_VERIFY_DEVICE_NOT_PRESENT = 1
_VERIFY_NOT_CONFIGURED = 2
_VERIFY_DISABLED_BY_POLICY = 3
_VERIFY_DEVICE_BUSY = 4
_VERIFY_RETRIES_EXHAUSTED = 5
_VERIFY_CANCELED = 6

# WinRT AsyncStatus
_ASYNC_STARTED = 0
_ASYNC_COMPLETED = 1
_ASYNC_CANCELED = 2
_ASYNC_ERROR = 3

# COM HRESULT codes
_S_OK = 0x00000000
_S_FALSE = 0x00000001
_RPC_E_CHANGED_MODE = 0x80010106
_RO_INIT_MULTITHREADED = 1


class AuthStatus(str, Enum):
    """Outcome of a Windows Hello verification check or prompt."""

    VERIFIED = "verified"
    UNAVAILABLE = "unavailable"
    CANCELED = "canceled"
    FAILED = "failed"


@dataclass(frozen=True)
class AuthResult:
    """Structured result from Python-side Windows Hello authentication."""

    status: AuthStatus
    authenticated: bool
    reason: str | None = None
    user_message: str = ""


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


_IID_USER_CONSENT_VERIFIER_STATICS = _GUID(
    0xAF4F3F91,
    0x564C,
    0x4DDC,
    (ctypes.c_ubyte * 8)(0xB8, 0xB5, 0x97, 0x34, 0x47, 0x62, 0x7C, 0x65),
)
_IID_ASYNC_INFO = _GUID(
    0x00000036,
    0x0000,
    0x0000,
    (ctypes.c_ubyte * 8)(0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46),
)


def _vtable(com_ptr: ctypes.c_void_p) -> Any:
    return ctypes.cast(
        ctypes.cast(com_ptr, ctypes.POINTER(ctypes.c_void_p))[0],
        ctypes.POINTER(ctypes.c_void_p),
    )


def _release_com(com_ptr: ctypes.c_void_p | None) -> None:
    if com_ptr is None or not com_ptr.value:
        return
    try:
        vt = _vtable(com_ptr)
        release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vt[2])
        release_fn(com_ptr)
    except Exception:
        logger.debug("COM Release failed", exc_info=True)


def _await_async_int_op(op_ptr: ctypes.c_void_p, timeout_s: float = 120.0) -> tuple[int, int]:
    """Poll a WinRT IAsyncOperation<enum> until completion and return (async_status, result_value)."""
    op_vt = _vtable(op_ptr)
    qi_fn = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    )(op_vt[0])

    info_ptr = ctypes.c_void_p()
    hr = qi_fn(op_ptr, ctypes.byref(_IID_ASYNC_INFO), ctypes.byref(info_ptr))
    if hr < 0 or not info_ptr.value:
        raise OSError(f"QueryInterface(IAsyncInfo) failed: 0x{hr & 0xFFFFFFFF:08x}")

    try:
        info_vt = _vtable(info_ptr)
        get_status_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
        )(info_vt[7])
        get_error_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_long),
        )(info_vt[8])
        cancel_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(info_vt[9])

        deadline = time.monotonic() + timeout_s
        status = ctypes.c_int(_ASYNC_STARTED)
        while time.monotonic() < deadline:
            hr_s = get_status_fn(info_ptr, ctypes.byref(status))
            if hr_s < 0:
                raise OSError(f"IAsyncInfo.get_Status failed: 0x{hr_s & 0xFFFFFFFF:08x}")
            if status.value != _ASYNC_STARTED:
                break
            time.sleep(0.02)

        if status.value == _ASYNC_STARTED:
            cancel_fn(info_ptr)
            return _ASYNC_CANCELED, _VERIFY_CANCELED
        if status.value == _ASYNC_CANCELED:
            return _ASYNC_CANCELED, _VERIFY_CANCELED
        if status.value == _ASYNC_ERROR:
            err_hr = ctypes.c_long(0)
            get_error_fn(info_ptr, ctypes.byref(err_hr))
            raise OSError(f"WinRT async operation failed: 0x{err_hr.value & 0xFFFFFFFF:08x}")

        get_results_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
        )(op_vt[8])
        res = ctypes.c_int(-1)
        hr_r = get_results_fn(op_ptr, ctypes.byref(res))
        if hr_r < 0:
            raise OSError(f"IAsyncOperation.GetResults failed: 0x{hr_r & 0xFFFFFFFF:08x}")
        return _ASYNC_COMPLETED, int(res.value)
    finally:
        _release_com(info_ptr)


def _winrt_user_consent_verify(message: str, timeout_s: float = 120.0) -> AuthResult:
    """Invoke Windows.Security.Credentials.UI.UserConsentVerifier via WinRT COM ABI."""
    if sys.platform != "win32":
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="PLATFORM_UNSUPPORTED",
            user_message="Windows Hello authentication is only available on Windows.",
        )

    try:
        combase = ctypes.WinDLL("combase", use_last_error=True)
    except OSError as exc:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="WINRT_UNAVAILABLE",
            user_message=f"Windows Hello runtime is unavailable: {exc}",
        )

    combase.RoInitialize.argtypes = [ctypes.c_int]
    combase.RoInitialize.restype = ctypes.c_long
    combase.RoUninitialize.argtypes = []
    combase.RoUninitialize.restype = None
    combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
    combase.WindowsCreateString.restype = ctypes.c_long
    combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
    combase.WindowsDeleteString.restype = ctypes.c_long
    combase.RoGetActivationFactory.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    combase.RoGetActivationFactory.restype = ctypes.c_long

    hr_init = combase.RoInitialize(_RO_INIT_MULTITHREADED) & 0xFFFFFFFF
    should_uninit = hr_init in (_S_OK, _S_FALSE)
    if not should_uninit and hr_init != _RPC_E_CHANGED_MODE:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="WINRT_INIT_FAILED",
            user_message=f"Windows Hello could not initialize (0x{hr_init:08x}).",
        )

    class_hstr = ctypes.c_void_p()
    msg_hstr = ctypes.c_void_p()
    factory = ctypes.c_void_p()
    avail_op = ctypes.c_void_p()
    verify_op = ctypes.c_void_p()

    try:
        cls_name = "Windows.Security.Credentials.UI.UserConsentVerifier"
        hr = combase.WindowsCreateString(cls_name, len(cls_name), ctypes.byref(class_hstr))
        if hr < 0:
            raise OSError(f"WindowsCreateString failed: 0x{hr & 0xFFFFFFFF:08x}")

        hr = combase.RoGetActivationFactory(
            class_hstr,
            ctypes.byref(_IID_USER_CONSENT_VERIFIER_STATICS),
            ctypes.byref(factory),
        )
        if hr < 0 or not factory.value:
            return AuthResult(
                status=AuthStatus.UNAVAILABLE,
                authenticated=False,
                reason="WINRT_FACTORY_UNAVAILABLE",
                user_message="Windows Hello UserConsentVerifier is unavailable on this system.",
            )

        vt = _vtable(factory)

        # 1. CheckAvailabilityAsync
        check_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(vt[6])
        hr = check_fn(factory, ctypes.byref(avail_op))
        if hr < 0 or not avail_op.value:
            raise OSError(f"CheckAvailabilityAsync failed: 0x{hr & 0xFFFFFFFF:08x}")

        _, availability = _await_async_int_op(avail_op, timeout_s=10.0)
        if availability != _AVAIL_AVAILABLE:
            return _map_unavailable(availability)

        # 2. RequestVerificationAsync
        hr = combase.WindowsCreateString(message, len(message), ctypes.byref(msg_hstr))
        if hr < 0:
            raise OSError(f"WindowsCreateString(message) failed: 0x{hr & 0xFFFFFFFF:08x}")

        request_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(vt[7])
        hr = request_fn(factory, msg_hstr, ctypes.byref(verify_op))
        if hr < 0 or not verify_op.value:
            raise OSError(f"RequestVerificationAsync failed: 0x{hr & 0xFFFFFFFF:08x}")

        async_status, verification = _await_async_int_op(verify_op, timeout_s=timeout_s)
        if async_status == _ASYNC_CANCELED:
            return AuthResult(
                status=AuthStatus.CANCELED,
                authenticated=False,
                reason="CANCELED",
                user_message="Windows Hello verification was canceled or timed out.",
            )
        return _map_verification_result(verification)
    except Exception as exc:
        logger.warning("Windows Hello verification failed: %s", exc)
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="WINRT_ERROR",
            user_message=f"Windows Hello verification failed: {exc}",
        )
    finally:
        _release_com(verify_op)
        _release_com(avail_op)
        _release_com(factory)
        if msg_hstr.value:
            combase.WindowsDeleteString(msg_hstr)
        if class_hstr.value:
            combase.WindowsDeleteString(class_hstr)
        if should_uninit:
            combase.RoUninitialize()


def _map_unavailable(code: int) -> AuthResult:
    if code == _AVAIL_DEVICE_NOT_PRESENT:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="DEVICE_NOT_PRESENT",
            user_message="No Windows Hello biometric or PIN device is present.",
        )
    if code == _AVAIL_NOT_CONFIGURED:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="NOT_CONFIGURED",
            user_message="Windows Hello or PIN is not configured for your account. Set up a PIN in Windows Settings.",
        )
    if code == _AVAIL_DISABLED_BY_POLICY:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="DISABLED_BY_POLICY",
            user_message="Windows Hello is disabled by system policy.",
        )
    if code == _AVAIL_DEVICE_BUSY:
        return AuthResult(
            status=AuthStatus.UNAVAILABLE,
            authenticated=False,
            reason="DEVICE_BUSY",
            user_message="Windows Hello device is currently busy. Please try again.",
        )
    return AuthResult(
        status=AuthStatus.UNAVAILABLE,
        authenticated=False,
        reason=f"UNAVAILABLE_{code}",
        user_message="Windows Hello is currently unavailable.",
    )


def _map_verification_result(code: int) -> AuthResult:
    if code == _VERIFY_VERIFIED:
        return AuthResult(
            status=AuthStatus.VERIFIED,
            authenticated=True,
            reason=None,
            user_message="Unlocked.",
        )
    if code == _VERIFY_CANCELED:
        return AuthResult(
            status=AuthStatus.CANCELED,
            authenticated=False,
            reason="CANCELED",
            user_message="Windows Hello prompt was canceled.",
        )
    if code == _VERIFY_RETRIES_EXHAUSTED:
        return AuthResult(
            status=AuthStatus.FAILED,
            authenticated=False,
            reason="RETRIES_EXHAUSTED",
            user_message="Too many failed Windows Hello attempts.",
        )
    if code in (_VERIFY_DEVICE_NOT_PRESENT, _VERIFY_NOT_CONFIGURED, _VERIFY_DISABLED_BY_POLICY, _VERIFY_DEVICE_BUSY):
        return _map_unavailable(code)
    return AuthResult(
        status=AuthStatus.FAILED,
        authenticated=False,
        reason=f"VERIFICATION_FAILED_{code}",
        user_message="Windows Hello verification failed.",
    )


class WindowsHelloAuth:
    """Backend-enforced Windows Hello verifier with fail-closed behavior (never bypasses)."""

    def __init__(
        self,
        *,
        backend: Callable[[str], AuthResult] | None = None,
        prompt_message: str = "Unlock Rei",
        timeout_s: float = 120.0,
    ) -> None:
        self._backend = backend
        self.prompt_message = prompt_message
        self.timeout_s = timeout_s

    def verify_sync(self, message: str | None = None) -> AuthResult:
        prompt = (message or self.prompt_message).strip() or "Unlock Rei"
        try:
            if self._backend is not None:
                result = self._backend(prompt)
            else:
                result = _winrt_user_consent_verify(prompt, timeout_s=self.timeout_s)
        except Exception as exc:
            logger.warning("WindowsHelloAuth backend raised: %s", exc)
            return AuthResult(
                status=AuthStatus.UNAVAILABLE,
                authenticated=False,
                reason="AUTH_BACKEND_ERROR",
                user_message=f"Authentication is unavailable: {exc}",
            )

        # Fail-closed invariant: only VERIFIED may authenticate
        if result.status != AuthStatus.VERIFIED or not result.authenticated:
            return AuthResult(
                status=result.status if result.status != AuthStatus.VERIFIED else AuthStatus.FAILED,
                authenticated=False,
                reason=result.reason or "AUTH_FAILED",
                user_message=result.user_message or "Authentication failed. Rei remains locked.",
            )
        return result

    async def verify(self, message: str | None = None) -> AuthResult:
        return await asyncio.to_thread(self.verify_sync, message)


def get_display_name(
    *,
    settings: dict[str, Any] | None = None,
    store: Any = None,
    default: str = DEFAULT_DISPLAY_NAME,
) -> str:
    """Resolve user display_name for post-unlock greeting, defaulting to 'Prosun'."""
    if isinstance(settings, dict):
        val = settings.get("display_name")
        if isinstance(val, str) and val.strip():
            return val.strip()

    if store is not None and hasattr(store, "read"):
        try:
            stored_display = store.read("display_name")
            if isinstance(stored_display, dict):
                val = stored_display.get("value") or stored_display.get("display_name")
                if isinstance(val, str) and val.strip():
                    return val.strip()
            elif isinstance(stored_display, str) and stored_display.strip():
                return stored_display.strip()

            profile = store.read("user_profile")
            if isinstance(profile, dict):
                name = profile.get("display_name") or profile.get("name")
                if isinstance(name, str) and name.strip():
                    return name.strip()
        except Exception:
            logger.debug("Failed reading display_name from store", exc_info=True)

    return default
