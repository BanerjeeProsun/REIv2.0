"""Headless lifecycle management for rei-core (mutex, job object, parent PID watchdog)."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import sys
from typing import Any, Callable

from rei.app.job_object import ProcessJobObject
from rei.app.single_instance import enforce_single_instance

logger = logging.getLogger(__name__)

_SYNCHRONIZE = 0x00100000
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_WAIT_OBJECT_0 = 0x00000000
_STILL_ACTIVE = 259


def is_process_alive(pid: int) -> bool:
    """Check whether a process ID is currently alive without spawning subprocesses."""
    if pid <= 0:
        return False

    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_SYNCHRONIZE | _PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            wait_res = int(kernel32.WaitForSingleObject(handle, 0))
            if wait_res == _WAIT_OBJECT_0:
                return False
            exit_code = ctypes.c_ulong(0)
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return int(exit_code.value) == _STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


class ParentWatchdog:
    """Monitors parent PID and triggers shutdown when the parent process exits."""

    def __init__(
        self,
        parent_pid: int | None = None,
        *,
        poll_interval_s: float = 0.5,
        on_parent_exit: Callable[[], None] | None = None,
    ) -> None:
        self.parent_pid = parent_pid if parent_pid is not None else os.getppid()
        self.poll_interval_s = poll_interval_s
        self.on_parent_exit = on_parent_exit
        self._task: asyncio.Task[None] | None = None
        self._stopped = False

    def parent_is_alive(self) -> bool:
        # On POSIX, reparenting to PID 1 (or subreaper) changes os.getppid().
        if sys.platform != "win32" and os.getppid() != self.parent_pid:
            return False
        return is_process_alive(self.parent_pid)

    def start(self) -> asyncio.Task[None]:
        if self._task is not None and not self._task.done():
            return self._task
        self._stopped = False
        self._task = asyncio.create_task(self._watch_loop())
        return self._task

    async def stop(self) -> None:
        self._stopped = True
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _watch_loop(self) -> None:
        while not self._stopped:
            if not self.parent_is_alive():
                logger.info("Parent process %d exited; triggering core shutdown", self.parent_pid)
                if self.on_parent_exit is not None:
                    self.on_parent_exit()
                return
            await asyncio.sleep(self.poll_interval_s)


class CoreLifecycle:
    """Owns single-instance mutex and ProcessJobObject for headless rei-core."""

    def __init__(
        self,
        *,
        session_id: str = "core",
        enforce_mutex: bool = True,
        create_job_object: bool = True,
    ) -> None:
        self.session_id = session_id
        self.mutex: Any = None
        self.job_object: ProcessJobObject | None = None

        if enforce_mutex:
            self.mutex = enforce_single_instance(session_id)
        if create_job_object:
            self.job_object = ProcessJobObject()

    def close(self) -> None:
        if self.mutex and sys.platform == "win32":
            try:
                ctypes.windll.kernel32.CloseHandle(self.mutex)
            except Exception:
                logger.debug("Failed to close single-instance mutex handle", exc_info=True)
            self.mutex = None
