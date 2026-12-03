import 'dart:async';
import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';
import 'package:flutter/foundation.dart' show VoidCallback;
import 'package:win32/win32.dart';

typedef _CreateMutexNative = Pointer Function(
  Pointer lpMutexAttributes,
  Int32 bInitialOwner,
  Pointer<Utf16> lpName,
);
typedef _CreateMutexDart = Pointer Function(
  Pointer lpMutexAttributes,
  int bInitialOwner,
  Pointer<Utf16> lpName,
);

typedef _CreateEventNative = Pointer Function(
  Pointer lpEventAttributes,
  Int32 bManualReset,
  Int32 bInitialState,
  Pointer<Utf16> lpName,
);
typedef _CreateEventDart = Pointer Function(
  Pointer lpEventAttributes,
  int bManualReset,
  int bInitialState,
  Pointer<Utf16> lpName,
);

typedef _OpenEventNative = Pointer Function(
  Uint32 dwDesiredAccess,
  Int32 bInheritHandle,
  Pointer<Utf16> lpName,
);
typedef _OpenEventDart = Pointer Function(
  int dwDesiredAccess,
  int bInheritHandle,
  Pointer<Utf16> lpName,
);

typedef _SetEventNative = Int32 Function(Pointer hEvent);
typedef _SetEventDart = int Function(Pointer hEvent);

typedef _WaitForSingleObjectNative = Uint32 Function(
  Pointer hHandle,
  Uint32 dwMilliseconds,
);
typedef _WaitForSingleObjectDart = int Function(
  Pointer hHandle,
  int dwMilliseconds,
);

typedef _GetLastErrorNative = Uint32 Function();
typedef _GetLastErrorDart = int Function();

/// Windows single-instance mutex + focus-existing-window signaling.
class WindowsSingleInstance {
  WindowsSingleInstance({
    this.mutexName = r'Local\Rei-UI-SingleInstance-Mutex',
    this.focusEventName = r'Local\Rei-UI-Focus-Event',
    this.windowClassName = 'FLUTTER_RUNNER_WIN32_WINDOW',
    this.windowTitle = 'Rei',
  });

  static const int _errorAlreadyExists = 183;
  static const int _eventModifyState = 0x0002;
  static const int _waitObject0 = 0x00000000;

  final String mutexName;
  final String focusEventName;
  final String windowClassName;
  final String windowTitle;

  Pointer _mutexHandle = nullptr;
  Pointer _focusEventHandle = nullptr;
  Timer? _focusPollTimer;

  late final DynamicLibrary _kernel32 = DynamicLibrary.open('kernel32.dll');
  late final _CreateMutexDart _createMutex = _kernel32
      .lookupFunction<_CreateMutexNative, _CreateMutexDart>('CreateMutexW');
  late final _CreateEventDart _createEvent = _kernel32
      .lookupFunction<_CreateEventNative, _CreateEventDart>('CreateEventW');
  late final _OpenEventDart _openEvent = _kernel32
      .lookupFunction<_OpenEventNative, _OpenEventDart>('OpenEventW');
  late final _SetEventDart _setEvent =
      _kernel32.lookupFunction<_SetEventNative, _SetEventDart>('SetEvent');
  late final _WaitForSingleObjectDart _waitForSingleObject = _kernel32
      .lookupFunction<_WaitForSingleObjectNative, _WaitForSingleObjectDart>(
    'WaitForSingleObject',
  );
  late final _GetLastErrorDart _getLastError = _kernel32
      .lookupFunction<_GetLastErrorNative, _GetLastErrorDart>('GetLastError');

  /// Returns `true` if this is the primary instance, `false` if another
  /// instance is already running (after signaling and focusing it).
  bool acquire({VoidCallback? onSecondInstanceFocus}) {
    if (!Platform.isWindows) return true;

    final mutexPtr = mutexName.toNativeUtf16();
    try {
      final handle = _createMutex(nullptr, 0, mutexPtr);
      final err = _getLastError();
      if (handle == nullptr) {
        return true;
      }
      if (err == _errorAlreadyExists) {
        CloseHandle(HANDLE(handle));
        _signalAndFocusExisting();
        return false;
      }
      _mutexHandle = handle;
    } finally {
      calloc.free(mutexPtr);
    }

    final eventPtr = focusEventName.toNativeUtf16();
    try {
      _focusEventHandle = _createEvent(nullptr, 0, 0, eventPtr);
    } finally {
      calloc.free(eventPtr);
    }

    if (_focusEventHandle != nullptr && onSecondInstanceFocus != null) {
      _focusPollTimer?.cancel();
      _focusPollTimer = Timer.periodic(
        const Duration(milliseconds: 200),
        (_) {
          if (_focusEventHandle == nullptr) return;
          if (_waitForSingleObject(_focusEventHandle, 0) == _waitObject0) {
            onSecondInstanceFocus();
          }
        },
      );
    }
    return true;
  }

  void _signalAndFocusExisting() {
    final eventPtr = focusEventName.toNativeUtf16();
    try {
      final evt = _openEvent(_eventModifyState, 0, eventPtr);
      if (evt != nullptr) {
        _setEvent(evt);
        CloseHandle(HANDLE(evt));
      }
    } finally {
      calloc.free(eventPtr);
    }

    final clsPtr = windowClassName.toNativeUtf16();
    final titlePtr = windowTitle.toNativeUtf16();
    try {
      var found = FindWindow(PCWSTR(clsPtr), PCWSTR(titlePtr));
      if (found.value == nullptr) {
        found = FindWindow(null, PCWSTR(titlePtr));
      }
      if (found.value != nullptr) {
        ShowWindow(found.value, SW_SHOW);
        ShowWindow(found.value, SW_RESTORE);
        SetForegroundWindow(found.value);
      }
    } finally {
      calloc.free(titlePtr);
      calloc.free(clsPtr);
    }
  }

  void dispose() {
    _focusPollTimer?.cancel();
    _focusPollTimer = null;
    if (_focusEventHandle != nullptr) {
      CloseHandle(HANDLE(_focusEventHandle));
      _focusEventHandle = nullptr;
    }
    if (_mutexHandle != nullptr) {
      CloseHandle(HANDLE(_mutexHandle));
      _mutexHandle = nullptr;
    }
  }
}
